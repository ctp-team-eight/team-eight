"""API tests against a freshly seeded copy of the demo database."""

import importlib.util
import math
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
    # Readings 0, 1 and 3 seconds in: 60 -> 80 -> 80 bpm. A plain mean says 73.3, but
    # 80 bpm lasted twice as long, so the trapezoid rule gives (70*1 + 80*2) / 3 = 76.7.
    start = datetime.now(timezone.utc) - timedelta(minutes=5)
    for second, bpm in [(0, 60), (1, 80), (3, 80)]:
        monkeypatch.setattr(live, "_now", lambda s=second: start + timedelta(seconds=s))
        assert c.post("/api/v1/me/live/readings", json={"bpm": bpm, "source": "simulated"}).status_code == 201
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(minutes=5))

    body = c.get("/api/v1/me/live").json()
    assert body["status"] == "ok" and body["n_points"] == 3
    assert body["time_weighted_average"] == pytest.approx(76.7, abs=0.05)
    assert body["simple_average"] == pytest.approx(73.3, abs=0.05)
    assert body["duration_minutes"] == 0.05 and body["latest"]["bpm"] == 80
    assert body["gaps"] == 0 and body["recovery"]["status"] == "no_exercise"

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


def _post_session(c, live, monkeypatch, start, values):
    """Post one reading a second, with the server clock pinned to each reading's time."""
    from datetime import timedelta

    for second, bpm in values:
        monkeypatch.setattr(live, "_now", lambda s=second: start + timedelta(seconds=s))
        assert c.post("/api/v1/me/live/readings",
                      json={"bpm": round(bpm), "source": "simulated"}).status_code == 201


def _exercise(rest_s=60, exercise_s=40, recovery_s=120, tau=35.0):
    """Rest at 70, climb to 130, then recover with time constant tau, with a small wobble."""
    values, s = [], 0
    for _ in range(rest_s):
        values.append((s, 70 + (s % 3) - 1)); s += 1
    for k in range(1, exercise_s + 1):
        values.append((s, 70 + 60 * k / exercise_s)); s += 1
    for k in range(1, recovery_s + 1):
        values.append((s, 70 + 60 * math.exp(-k / tau) + (k % 3) - 1)); s += 1
    return values


def test_live_recovery_is_measured_after_exercise(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "maria@medaid.test")
    c.delete("/api/v1/me/live/readings")
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    _post_session(c, live, monkeypatch, start, _exercise())
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(seconds=230))

    body = c.get("/api/v1/me/live").json()
    r = body["recovery"]
    assert r["status"] == "ok"
    assert r["tau_seconds"] == pytest.approx(35, rel=0.15)
    assert r["hrr60"] == pytest.approx(60 * (1 - math.exp(-60 / 35)), abs=5)
    assert r["hrr60_measured"] == pytest.approx(r["hrr60"], abs=5)
    assert r["resting_bpm"] == pytest.approx(70, abs=4) and r["r_squared"] > 0.9
    assert r["peak_bpm"] == pytest.approx(130, abs=5)
    # The curve starts at the peak and stays within the readings it was fitted to.
    assert r["curve"][0]["recorded_at"] == r["peak_at"]
    assert r["curve"][-1]["recorded_at"] <= body["latest"]["recorded_at"]
    assert body["gaps"] == 0 and {p["segment"] for p in body["readings"]} == {0}
    c.delete("/api/v1/me/live/readings")


def test_live_spikes_are_removed_and_marked(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "maria@medaid.test")
    c.delete("/api/v1/me/live/readings")
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    _post_session(c, live, monkeypatch, start,
                  [(s, 160 if s == 15 else 70 + s % 2) for s in range(30)])  # one sensor spike
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(seconds=40))

    body = c.get("/api/v1/me/live").json()
    assert body["spikes_removed"] == 1
    marked = [p for p in body["readings"] if p["spike_bpm"] is not None]
    assert [p["spike_bpm"] for p in marked] == [160] and marked[0]["bpm"] in (70, 71)
    assert body["time_weighted_average"] == pytest.approx(70.5, abs=0.2)  # the spike is ignored
    assert body["simple_average"] > 73  # a plain mean is pulled up by it
    c.delete("/api/v1/me/live/readings")


def test_live_recovery_waits_for_enough_data(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "maria@medaid.test")
    c.delete("/api/v1/me/live/readings")
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    _post_session(c, live, monkeypatch, start, _exercise(recovery_s=10))
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(seconds=120))

    r = c.get("/api/v1/me/live").json()["recovery"]
    assert r["status"] == "in_progress" and r["seconds_since_peak"] < r["needed_seconds"]
    assert r["tau_seconds"] is None and r["curve"] == []
    c.delete("/api/v1/me/live/readings")


def test_live_average_skips_gaps(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "maria@medaid.test")
    c.delete("/api/v1/me/live/readings")
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    # 20 s at 60 bpm, then the strap is off for 2 minutes, then 20 s at 90 bpm.
    _post_session(c, live, monkeypatch, start,
                  [(s, 60) for s in range(20)] + [(s, 90) for s in range(140, 160)])
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(seconds=170))

    body = c.get("/api/v1/me/live").json()
    assert body["gaps"] == 1
    assert body["time_weighted_average"] == pytest.approx(75, abs=0.1)
    assert body["duration_minutes"] == pytest.approx(38 / 60, abs=0.01)  # the gap isn't counted
    assert {p["segment"] for p in body["readings"]} == {0, 1}
    c.delete("/api/v1/me/live/readings")


def test_live_recovery_refuses_a_push_up_artifact(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.services import live

    c = login(app, "maria@medaid.test")
    c.delete("/api/v1/me/live/readings")
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    # The band reads 30 bpm too high during the push-ups and for 8 s after, then drops back
    # at once: exercise runs from 60 to 100 s in _exercise().
    session = [(s, bpm + (30 if 60 <= s < 108 else 0)) for s, bpm in _exercise()]
    _post_session(c, live, monkeypatch, start, session)
    monkeypatch.setattr(live, "_now", lambda: start + timedelta(seconds=230))

    r = c.get("/api/v1/me/live").json()["recovery"]
    assert r["status"] == "band_moved"
    assert r["tau_seconds"] is None and r["curve"] == []
    c.delete("/api/v1/me/live/readings")
