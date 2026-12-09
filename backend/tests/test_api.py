"""API tests against a freshly seeded copy of the demo database."""

import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.core import config

SEED = Path(__file__).resolve().parents[2] / "database" / "seeds" / "seed_demo.py"
PASSWORD = "demo1234"


@pytest.fixture(scope="module")
def seed():
    spec = importlib.util.spec_from_file_location("seed_demo", SEED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def postgres_url():
    base_url = os.getenv("MEDAID_TEST_DATABASE_URL")
    if not base_url:
        yield None
        return
    schema = f"medaid_test_{uuid4().hex}"
    with psycopg.connect(base_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield make_conninfo(base_url, options=f"-c search_path={schema}")
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture(scope="module")
def app(tmp_path_factory, seed, postgres_url):
    # A tiny stand-in for the built website, so the route that serves it is tested.
    dist = tmp_path_factory.mktemp("dist")
    (dist / "index.html").write_text("<html>MedAid app</html>")
    (dist / "assets").mkdir()
    (dist / "assets" / "app.js").write_text("console.log('app')")
    with pytest.MonkeyPatch.context() as settings:
        settings.setattr(config, "DATABASE_URL", postgres_url)
        settings.setattr(config, "FRONTEND_DIST", dist)
        if postgres_url:
            seed.seed_postgres(postgres_url)
        else:
            db = tmp_path_factory.mktemp("db") / "medaid.db"
            seed.build(db)
            settings.setattr(config, "DB_PATH", db)
        from app.main import app as fastapi_app
        yield fastapi_app


def login(app, email):
    client = TestClient(app)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return client


def test_health(app):
    assert TestClient(app).get("/api/v1/health").json() == {"status": "ok"}


def test_website_is_served_and_api_404s_stay_json(app):
    c = TestClient(app)
    for page in ("/", "/dashboard", "/live"):
        r = c.get(page)
        assert r.status_code == 200 and "MedAid app" in r.text
    assert c.get("/assets/app.js").text == "console.log('app')"
    assert "MedAid app" in c.get("/assets/../../etc/passwd").text  # never leaves the folder
    r = c.get("/api/v1/no-such-route")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert c.get("/openapi.json").json()["info"]["title"] == "MedAid API"


def test_me_requires_login(app):
    r = TestClient(app).get("/api/v1/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "not_authenticated"


def test_login_failure_message_is_the_same(app):
    c = TestClient(app)
    wrong_pw = c.post("/api/v1/auth/login", json={"email": "maria@medaid.test", "password": "nopenope"})
    no_user = c.post("/api/v1/auth/login", json={"email": "ghost@medaid.test", "password": "nopenope"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


def test_session_cookie_flags(app):
    r = TestClient(app).post("/api/v1/auth/login",
                             json={"email": "james@medaid.test", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_patients_only_see_their_own_data(app):
    maria, james = login(app, "maria@medaid.test"), login(app, "james@medaid.test")
    assert maria.get("/api/v1/me").json()["first_name"] == "Maria"
    assert james.get("/api/v1/me").json()["first_name"] == "James"
    m = maria.get("/api/v1/me/observations", params={"code": "4548-4", "limit": 100}).json()
    j = james.get("/api/v1/me/observations", params={"code": "4548-4", "limit": 100}).json()
    assert m["items"] and j["items"] and m["items"] != j["items"]
    # A patient id in the query is ignored: there's no way to ask for someone else.
    sneaky = james.get("/api/v1/me/observations", params={"code": "4548-4", "patient_id": "x", "limit": 100})
    assert sneaky.json() == j


def test_observation_types_include_seeded_a1c(app):
    response = login(app, "maria@medaid.test").get("/api/v1/me/observation-types")
    assert response.status_code == 200
    a1c = [row for row in response.json() if row["code"] == "4548-4"]
    assert len(a1c) == 1
    assert a1c[0]["n_readings"] == 29
    assert a1c[0]["latest_date"] == "2026-09-10"


def test_exposure_ok_uses_engine(app):
    r = login(app, "maria@medaid.test").get("/api/v1/me/analytics/exposure", params={"code": "4548-4"})
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ok"
    assert body["cumulative_unit"] == "%·years"
    assert 6 < body["time_weighted_average"] < 8.5
    assert body["cumulative"] == pytest.approx(body["time_weighted_average"] * body["duration_years"], rel=0.01)


def test_exposure_insufficient_data_is_200(app):
    r = login(app, "maria@medaid.test").get("/api/v1/me/analytics/exposure", params={"code": "2085-9"})
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "insufficient_data"
    assert body["cumulative"] is None and body["time_weighted_average"] is None


def test_yearly_averages(app):
    body = login(app, "maria@medaid.test").get("/api/v1/me/analytics/yearly", params={"code": "4548-4"}).json()
    assert body["status"] == "ok" and len(body["years"]) >= 5


def test_access_log_records_reads(app):
    c = login(app, "maria@medaid.test")
    c.get("/api/v1/me/encounters")
    items = c.get("/api/v1/me/access-log").json()["items"]
    assert items[0]["resource"] == "encounters"


def test_validation_error_shape(app):
    r = TestClient(app).get("/api/v1/providers", params={"zip": "12"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_failed" and err["details"][0]["field"] == "zip"


def test_provider_search_radius(app):
    c = TestClient(app)
    body = c.get("/api/v1/providers", params={"zip": "10027", "radius_miles": 3}).json()
    assert all(p["distance_miles"] <= 3 for p in body["items"])
    assert all(i["source"] == "demo" for p in body["items"] for i in p["insurance"])
    npi = body["items"][0]["npi"]
    assert c.get(f"/api/v1/providers/{npi}").json()["npi"] == npi
    assert c.get("/api/v1/providers/0000000000").status_code == 404


def test_register_claims_a_patient_and_duplicate_is_409(app):
    c = TestClient(app)
    creds = {"email": "new.user@medaid.test", "password": "longenough"}
    r = c.post("/api/v1/auth/register", json=creds)
    assert r.status_code == 201
    assert c.get("/api/v1/me").status_code == 200
    assert c.post("/api/v1/auth/register", json=creds).status_code == 409


def test_live_summary_uses_engine(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "james@medaid.test")
    c.delete("/api/v1/me/live/readings")
    # Readings 0, 1 and 3 minutes in: 60 -> 80 -> 80 bpm. A plain mean says 73.3, but
    # 80 bpm lasted twice as long, so the trapezoid rule gives (70*1 + 80*2) / 3 = 76.7.
    start = datetime.now(timezone.utc) - timedelta(minutes=5)
    for minute, bpm in [(0, 60), (1, 80), (3, 80)]:
        monkeypatch.setattr(live, "_now", lambda m=minute: start + timedelta(minutes=m))
        assert c.post("/api/v1/me/live/readings", json={"bpm": bpm, "source": "simulated"}).status_code == 201
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(minutes=5))

    body = c.get("/api/v1/me/live").json()
    assert body["status"] == "ok" and body["n_points"] == 3
    assert body["time_weighted_average"] == pytest.approx(76.7, abs=0.05)
    assert body["simple_average"] == pytest.approx(73.3, abs=0.05)
    assert body["duration_minutes"] == 3 and body["latest"]["bpm"] == 80

    assert c.post("/api/v1/me/live/readings", json={"bpm": 300}).status_code == 422
    assert c.delete("/api/v1/me/live/readings").status_code == 204
    assert c.get("/api/v1/me/live").json()["readings"] == []


def test_live_readings_are_private(app):
    maria, james = login(app, "maria@medaid.test"), login(app, "james@medaid.test")
    james.delete("/api/v1/me/live/readings")
    for bpm in (70, 72):
        james.post("/api/v1/me/live/readings", json={"bpm": bpm, "source": "simulated"})
    assert [r["bpm"] for r in james.get("/api/v1/me/live").json()["readings"]] == [70, 72]
    assert maria.get("/api/v1/me/live").json()["readings"] == []
    # Two readings are too few for a trend, so no average is shown.
    assert james.get("/api/v1/me/live").json()["status"] == "insufficient_data"
    assert TestClient(app).get("/api/v1/me/live").status_code == 401
    # The data export includes them, and polling logs one access-log line, not one per poll.
    assert len(james.get("/api/v1/me/export").json()["live_readings"]) == 2
    log = james.get("/api/v1/me/access-log", params={"limit": 100}).json()["items"]
    assert sum(e["resource"] == "live heart rate" for e in log) == 1


def test_postgres_startup_preserves_account(app, seed, postgres_url):
    if not postgres_url:
        pytest.skip("Set MEDAID_TEST_DATABASE_URL to exercise PostgreSQL startup.")
    client = TestClient(app)
    credentials = {"email": "restart.user@medaid.test", "password": "longenough"}
    assert client.post("/api/v1/auth/register", json=credentials).status_code == 201
    assert seed.seed_postgres(postgres_url) is False
    assert client.get("/api/v1/me").json()["email"] == credentials["email"]


def test_live_chart_is_thinned_but_averages_use_every_reading(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "james@medaid.test")
    c.delete("/api/v1/me/live/readings")
    start = datetime.now(timezone.utc) - timedelta(minutes=30)
    for second in range(1500):  # 25 minutes, one reading a second, alternating 60 and 80
        monkeypatch.setattr(live, "_now", lambda s=second: start + timedelta(seconds=s))
        c.post("/api/v1/me/live/readings", json={"bpm": 60 + 20 * (second % 2), "source": "simulated"})
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(minutes=30))

    body = c.get("/api/v1/me/live", params={"minutes": 60}).json()
    assert body["n_points"] == 1500 and body["duration_minutes"] == pytest.approx(24.98, abs=0.01)
    assert len(body["readings"]) <= live.MAX_CHART_POINTS
    assert body["simple_average"] == 70 and body["latest"]["bpm"] == 80
    c.delete("/api/v1/me/live/readings")
