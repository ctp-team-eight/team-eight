"""API tests against a freshly seeded copy of the demo database."""

import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config

SEED = Path(__file__).resolve().parents[2] / "database" / "seeds" / "seed_demo.py"
PASSWORD = "demo1234"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    db = tmp_path_factory.mktemp("db") / "medaid.db"
    spec = importlib.util.spec_from_file_location("seed_demo", SEED)
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    seed.build(db)
    config.DB_PATH = db
    # A tiny stand-in for the built website, so the route that serves it is tested.
    dist = tmp_path_factory.mktemp("dist")
    (dist / "index.html").write_text("<html>MedAid app</html>")
    (dist / "assets").mkdir()
    (dist / "assets" / "app.js").write_text("console.log('app')")
    config.FRONTEND_DIST = dist
    from app.main import app as fastapi_app
    return fastapi_app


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
