"""Tests for the fitness estimate, the recovery history and profile editing.

The model and norms here are small test files (tests/data/) with simple numbers, so every
expected value can be worked out by hand, and the tests don't change when the real model
replaces the placeholder. A separate test checks that the shipped files follow the format.
"""

import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.services import fitness, fitness_model

from .conftest import login

DATA = Path(__file__).parent / "data"
TEST_MODEL = DATA / "fitness_model.json"
TEST_NORMS = DATA / "fitness_norms.json"
# Claims a recommendation must never make: this is education, not diagnosis.
FORBIDDEN = ("you have", "you are at risk", "you're at risk", "you are diagnosed", "your risk is")


@pytest.fixture(scope="module", autouse=True)
def test_model_files():
    with pytest.MonkeyPatch.context() as m:
        m.setattr(fitness_model, "MODEL_PATH", TEST_MODEL)
        m.setattr(fitness_model, "NORMS_PATH", TEST_NORMS)
        yield


@pytest.fixture
def new_user(app):
    """Makes fresh accounts, each linked to an unclaimed synthetic patient, so tests that change
    data can't disturb each other or the demo patients. The accounts are deleted afterwards,
    which frees their patients for the next test (there are only 6)."""
    clients = []

    def make() -> TestClient:
        c = TestClient(app)
        r = c.post("/api/v1/auth/register",
                   json={"email": f"fit.{uuid4().hex[:8]}@medaid.test", "password": "longenough"})
        assert r.status_code == 201, r.text
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.delete("/api/v1/me")  # already deleted by the test: 401, which is fine


def today_age(birth_date: str) -> float:
    return fitness.age_on(birth_date, datetime.now(timezone.utc).date())


# ---- live sessions, posted with the server clock pinned to each reading


def _session(rest=70.0, rise=60.0, tau=35.0, rest_s=60, exercise_s=40, recovery_s=150):
    values, s = [], 0
    for _ in range(rest_s):
        values.append((s, rest + (s % 3) - 1)); s += 1
    for k in range(1, exercise_s + 1):
        values.append((s, rest + rise * k / exercise_s)); s += 1
    for k in range(1, recovery_s + 1):
        values.append((s, rest + rise * math.exp(-k / tau) + (k % 3) - 1)); s += 1
    return values


def post_readings(c, monkeypatch, start, values, source="simulated"):
    from app.services import live

    for second, bpm in values:
        monkeypatch.setattr(live, "_now", lambda s=second: start + timedelta(seconds=s))
        assert c.post("/api/v1/me/live/readings", json={"bpm": round(bpm), "source": source}).status_code == 201


def poll(c, monkeypatch, start, second):
    from app.services import live

    monkeypatch.setattr(live, "_now", lambda: start + timedelta(seconds=second))
    return c.get("/api/v1/me/live").json()


def sessions(c):
    return c.get("/api/v1/me/recovery-sessions", params={"limit": 100}).json()


# ---- the model file and the math


def test_shipped_model_files_follow_the_format():
    # The real files in backend/app/data, whatever is in them (placeholder or trained model).
    model = fitness_model.load_model(fitness_model.DATA / "fitness_model.json")
    norms = fitness_model.load_norms(fitness_model.DATA / "fitness_norms.json")
    assert model["dataset"]["doi"] == norms["dataset"]["doi"] == "https://doi.org/10.13026/7ezk-j442"
    assert "CC BY-NC-SA 4.0" in model["dataset"]["license_note"]


def test_bad_model_files_are_refused():
    model = json.loads(TEST_MODEL.read_text())
    broken = json.loads(TEST_MODEL.read_text())
    broken["models"]["with_recovery"]["coefficients"].pop("tau")
    with pytest.raises(fitness_model.ModelFileError, match="one entry per feature"):
        fitness_model.check_model(broken)
    broken = json.loads(TEST_MODEL.read_text())
    broken["models"]["with_recovery"]["kind"] = "gradient_boosting"
    with pytest.raises(fitness_model.ModelFileError, match="linear"):
        fitness_model.check_model(broken)
    broken = json.loads(TEST_MODEL.read_text())
    broken["models"]["non_exercise"]["interval"]["lower"] = 2.0
    with pytest.raises(fitness_model.ModelFileError, match="lower <= 0 <= upper"):
        fitness_model.check_model(broken)
    norms = json.loads(TEST_NORMS.read_text())
    norms["metrics"]["vo2max"]["groups"][3]["values"] = [1, 2, 3, 4, 5, 6, 7]  # only 10 people
    with pytest.raises(fitness_model.ModelFileError, match="fewer than min_people"):
        fitness_model.check_norms(norms)
    assert fitness_model.check_model(model) is model


def test_estimate_is_the_linear_formula_with_clamping_and_per_sex_range():
    model = fitness_model.load_model(TEST_MODEL)
    values = {"age": 30, "sex_female": 0.0, "bmi": 25, "hrr60": 30, "tau": 50}
    e = fitness_model.estimate(model, "with_recovery", values, "male")
    expected = 40 - 0.1 * 30 - 0.5 * 25 + 0.3 * 30 - 0.02 * 50  # 32.5
    assert e["estimate"] == pytest.approx(expected) and (e["low"], e["high"]) == (27.5, 38.5)
    assert e["level"] == 0.8 and e["outside_training_range"] == []
    # Women have their own (wider) range in this file.
    f = fitness_model.estimate(model, "with_recovery", {**values, "sex_female": 1.0}, "female")
    assert f["estimate"] == pytest.approx(expected - 5) and f["high"] - f["low"] == pytest.approx(15)
    # tau of 10 s is under the training range [20, 300]: used as 20 and reported.
    c = fitness_model.estimate(model, "with_recovery", {**values, "tau": 10}, "male")
    assert c["estimate"] == pytest.approx(expected + 0.02 * 50 - 0.02 * 20)
    assert c["outside_training_range"] == ["tau"]


def test_percentiles_interpolate_and_hide_small_groups():
    norms = fitness_model.load_norms(TEST_NORMS)
    p = fitness_model.percentile(norms, "vo2max", "male", 45, 37.5)  # halfway between 35 (50th) and 40 (75th)
    assert (p["status"], p["percentile"], p["bound"], p["age_band"], p["n_people"]) == ("ok", 62, None, "40+", 100)
    assert fitness_model.percentile(norms, "vo2max", "male", 30, 12)["bound"] == "below"
    high = fitness_model.percentile(norms, "vo2max", "male", 30, 60)
    assert (high["percentile"], high["bound"]) == (95, "above")
    few = fitness_model.percentile(norms, "vo2max", "female", 50, 30)
    assert (few["status"], few["percentile"], few["n_people"]) == ("too_few_people", None, 10)
    assert fitness_model.percentile(norms, "vo2max", "male", 12, 30)["status"] == "no_age_band"


def test_linear_trend_and_its_confidence_interval():
    line = fitness_model.linear_trend([0, 7, 14, 21], [20, 22, 24, 26])
    assert line["slope"] == pytest.approx(2 / 7) and line["slope_low"] == pytest.approx(line["slope_high"])
    assert fitness_model.linear_trend([0, 7], [20, 22]) is None
    noisy = [{"peak_at": f"2026-10-{d:02d}T18:00:00.000Z", "hrr60": v} for d, v in [(1, 20), (8, 26), (15, 19), (22, 25)]]
    t = fitness.trend(noisy)
    assert t["status"] == "ok" and t["direction"] == "no_clear_change"  # the interval includes zero
    assert fitness.trend(noisy[:2])["status"] == "not_enough_sessions"


# ---- GET /me/fitness for the two demo patients


def test_james_has_a_demo_history_and_an_estimate(app):
    body = login(app, "james@medaid.test").get("/api/v1/me/fitness").json()
    assert body["status"] == "ok" and body["missing_fields"] == []
    p = body["profile"]
    assert (p["sex"], p["height_cm"], p["weight_source"]) == ("male", 178.0, "profile")
    latest = body["latest_session"]
    assert latest["source"] == "demo" and latest["hrr60_kind"] == "measured"
    # The estimate uses today's profile and the latest session, with the test model's formula.
    age, bmi = today_age("1975-09-30"), p["weight_kg"] / 1.78 ** 2
    expected = 40 - 0.1 * age - 0.5 * bmi + 0.3 * latest["hrr60"] - 0.02 * latest["tau_seconds"]
    e = body["estimate"]
    assert e["vo2max"] == pytest.approx(expected, abs=0.15) and e["model"] == "with_recovery"
    assert e["high"] - e["low"] == pytest.approx(11, abs=0.15)
    assert body["estimate_without_session"]["model"] == "non_exercise"
    assert body["percentiles"]["vo2max"]["age_band"] == "40+" and body["percentiles"]["vo2max"]["status"] == "ok"
    assert body["percentiles"]["hrr60"]["caveat"] == "hrr60 caveat"
    t = body["trend"]
    assert t["status"] == "ok" and t["n_sessions"] == 8 and t["direction"] == "improving" and t["change_bpm"] > 0
    codes = [r["code"] for r in body["recommendations"]]
    assert "improving" in codes and "how_to_test" not in codes
    assert body["about"]["model_is_placeholder"] is False and "CC BY-NC-SA 4.0" in body["about"]["license_note"]


def test_maria_is_missing_her_height_and_her_weight_comes_from_her_labs(app):
    c = login(app, "maria@medaid.test")
    body = c.get("/api/v1/me/fitness").json()
    assert body["status"] == "missing_profile" and body["missing_fields"] == ["height_cm"]
    assert body["profile"]["weight_source"] == "lab_record" and body["profile"]["weight_kg"] is not None
    assert body["estimate"] is None and body["estimate_without_session"] is None
    assert body["trend"]["status"] == "not_enough_sessions"
    rec = body["recommendations"][0]
    assert rec["code"] == "complete_profile" and rec["link"]["href"] == "/profile"
    me = c.get("/api/v1/me").json()
    assert me["height_cm"] is None and me["weight_source"] == "lab_record" and me["weight_date"]


# ---- PATCH /me


def test_profile_can_be_entered_corrected_and_cleared(app, new_user):
    c = new_user()
    record = c.get("/api/v1/me").json()
    r = c.patch("/api/v1/me", json={"height_cm": 170, "weight_kg": 65.5, "sex": "female", "birth_date": "1990-05-01"})
    assert r.status_code == 200
    body = r.json()
    assert (body["height_cm"], body["weight_kg"], body["weight_source"]) == (170, 65.5, "profile")
    assert (body["sex"], body["birth_date"]) == ("female", "1990-05-01")
    # Sending only one field keeps the others.
    assert c.patch("/api/v1/me", json={"height_cm": 171}).json()["weight_kg"] == 65.5
    # null clears an entry: birth date and sex go back to the record, weight to the labs.
    cleared = c.patch("/api/v1/me", json={"birth_date": None, "sex": None, "weight_kg": None}).json()
    assert (cleared["birth_date"], cleared["sex"]) == (record["birth_date"], record["sex"])
    assert cleared["weight_source"] in ("lab_record", None) and cleared["height_cm"] == 171


def test_profile_update_is_validated(app, new_user):
    c = new_user()
    future = (date.today() + timedelta(days=2)).isoformat()
    for body, field in [({"height_cm": 50}, "height_cm"), ({"weight_kg": 900}, "weight_kg"),
                        ({"sex": "other"}, "sex"), ({"birth_date": future}, "birth_date"),
                        ({"birth_date": "not a date"}, "birth_date")]:
        r = c.patch("/api/v1/me", json=body)
        assert r.status_code == 422, body
        err = r.json()["error"]
        assert err["code"] == "validation_failed" and err["details"][0]["field"] == field
    assert TestClient(app).patch("/api/v1/me", json={"height_cm": 170}).status_code == 401


def test_estimate_without_a_session_and_how_to_test(app, new_user):
    c = new_user()
    c.patch("/api/v1/me", json={"height_cm": 180, "weight_kg": 81, "birth_date": "1996-01-01", "sex": "male"})
    body = c.get("/api/v1/me/fitness").json()
    assert body["status"] == "no_session" and body["estimate"] is None and body["latest_session"] is None
    age = today_age("1996-01-01")
    expected = 40 - 0.1 * age - 0.5 * 81 / 1.8 ** 2
    assert body["estimate_without_session"]["vo2max"] == pytest.approx(expected, abs=0.05)
    assert body["percentiles"] == {"vo2max": None, "hrr60": None}
    assert [r["code"] for r in body["recommendations"]] == ["how_to_test"]
    # The fixed protocol, so sessions can be compared.
    assert "30 squats in 45 seconds" in body["recommendations"][0]["text"]


def test_about_gives_the_accuracy_with_and_without_the_session(app, new_user):
    body = new_user().get("/api/v1/me/fitness").json()
    model = fitness_model.load_model(TEST_MODEL)
    about = body["about"]
    assert about["cv_mae"] == model["models"]["with_recovery"]["cv"]["mae"]["mean"]
    assert about["cv_mae_without_session"] == model["models"]["non_exercise"]["cv"]["mae"]["mean"]
    assert about["cv_r2_without_session"] == model["models"]["non_exercise"]["cv"]["r2"]["mean"]


# ---- saving results from the live page


def test_a_recovery_is_saved_once_and_updated_while_the_page_polls(app, monkeypatch, new_user):
    c = new_user()
    c.patch("/api/v1/me", json={"height_cm": 175, "weight_kg": 70, "birth_date": "1990-01-01", "sex": "male"})
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    values = _session(recovery_s=150)  # the peak is at 100 s

    # 35 s into the recovery, before 60 s: the result uses the curve's HRR60.
    post_readings(c, monkeypatch, start, [v for v in values if v[0] <= 135])
    early = poll(c, monkeypatch, start, 135)["recovery"]
    assert early["status"] == "ok" and early["session_saved"] is True and early["hrr60_measured"] is None
    first = sessions(c)
    assert first["total"] == 1 and first["items"][0]["hrr60_kind"] == "curve"
    # The rest comes in while the page keeps polling: the same row is updated.
    post_readings(c, monkeypatch, start, [v for v in values if v[0] > 135])
    for second in (150, 170, 200, 240, 250):
        poll(c, monkeypatch, start, second)
    later = sessions(c)
    assert later["total"] == 1  # still one row for one recovery
    s = later["items"][0]
    assert s["hrr60_kind"] == "measured" and s["source"] == "simulated"
    assert s["hrr60"] == pytest.approx(60 * (1 - math.exp(-60 / 35)), abs=5)
    assert s["tau_seconds"] == pytest.approx(35, rel=0.2)
    # The estimate at the time was saved with it.
    assert s["vo2max_estimate"] is not None and s["vo2max_low"] < s["vo2max_estimate"] < s["vo2max_high"]
    assert s["model_version"] == "2026-12-01"

    # A second bout of exercise is a second recovery: a second row.
    second_start = start + timedelta(seconds=300)
    post_readings(c, monkeypatch, second_start, _session(rest_s=20, recovery_s=120, tau=30))
    poll(c, monkeypatch, second_start, 190)
    assert sessions(c)["total"] == 2
    body = c.get("/api/v1/me/fitness").json()
    assert body["status"] == "ok" and body["trend"]["status"] == "not_enough_sessions"
    assert body["trend"]["n_sessions"] == 2 and "how_to_test" in [r["code"] for r in body["recommendations"]]


def test_results_that_are_not_shown_are_not_saved(app, monkeypatch, new_user):
    c = new_user()
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    # The band reads 30 bpm too high during the exercise and for 8 s after (see test_api.py).
    values = [(s, bpm + (30 if 60 <= s < 108 else 0)) for s, bpm in _session(recovery_s=120)]
    post_readings(c, monkeypatch, start, values)
    r = poll(c, monkeypatch, start, 230)["recovery"]
    assert r["status"] == "band_moved" and r["session_saved"] is False
    c.delete("/api/v1/me/live/readings")
    post_readings(c, monkeypatch, start, _session(recovery_s=10))  # still in progress
    assert poll(c, monkeypatch, start, 112)["recovery"]["status"] == "in_progress"
    assert sessions(c)["total"] == 0


def test_a_small_drop_suggests_talking_to_a_doctor_without_claiming_a_diagnosis(app, monkeypatch, new_user):
    c = new_user()
    c.patch("/api/v1/me", json={"height_cm": 175, "weight_kg": 70, "birth_date": "1970-01-01", "sex": "male"})
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    # A small, slow recovery: 20 bpm above rest, tau 90 s, so the first minute drops about 10 bpm.
    post_readings(c, monkeypatch, start, _session(rise=20, tau=90, recovery_s=170))
    r = poll(c, monkeypatch, start, 275)["recovery"]
    assert r["status"] == "ok" and r["hrr60_measured"] <= 12
    body = c.get("/api/v1/me/fitness").json()
    rec = next(x for x in body["recommendations"] if x["code"] == "slow_recovery")
    assert rec["link"] == {"label": "Find a cardiologist", "href": "/providers?specialty=cardiology"}
    assert "Cole" in rec["source"]["label"] and "consider discussing" in rec["text"]
    # The link's specialty exists in the provider search.
    assert "cardiology" in [s["id"] for s in TestClient(app).get("/api/v1/specialties").json()]
    for x in body["recommendations"]:
        words = f"{x['title']} {x['text']} {x['reason']}".lower()
        assert not any(f in words for f in FORBIDDEN), x


def test_low_fitness_percentile_gives_activity_advice_with_its_source(app, monkeypatch, new_user):
    c = new_user()
    # A high BMI pulls the test model's estimate down into the lowest quarter.
    c.patch("/api/v1/me", json={"height_cm": 160, "weight_kg": 110, "birth_date": "1990-01-01", "sex": "male"})
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    post_readings(c, monkeypatch, start, _session(recovery_s=150))
    poll(c, monkeypatch, start, 250)
    body = c.get("/api/v1/me/fitness").json()
    assert body["percentiles"]["vo2max"]["percentile"] < 25
    rec = next(x for x in body["recommendations"] if x["code"] == "build_fitness")
    assert "150 to 300 minutes" in rec["text"] and "WHO" in rec["source"]["label"]


# ---- privacy


def test_one_patient_never_sees_another_patients_sessions(app):
    maria, james = login(app, "maria@medaid.test"), login(app, "james@medaid.test")
    j = james.get("/api/v1/me/recovery-sessions", params={"limit": 100}).json()
    m = maria.get("/api/v1/me/recovery-sessions", params={"limit": 100}).json()
    assert j["total"] == 8 and m["total"] == 0 and m["items"] == []
    # A patient id in the query is ignored: there's no way to ask for someone else.
    assert maria.get("/api/v1/me/recovery-sessions", params={"patient_id": "x", "limit": 100}).json() == m
    assert maria.get("/api/v1/me/fitness").json()["latest_session"] is None
    anonymous = TestClient(app)
    for path in ("/api/v1/me/fitness", "/api/v1/me/recovery-sessions"):
        assert anonymous.get(path).status_code == 401


def test_history_is_paginated_newest_first(app):
    c = login(app, "james@medaid.test")
    page = c.get("/api/v1/me/recovery-sessions", params={"limit": 3, "offset": 2}).json()
    everything = c.get("/api/v1/me/recovery-sessions", params={"limit": 100}).json()["items"]
    assert (page["total"], page["limit"], page["offset"]) == (8, 3, 2)
    assert page["items"] == everything[2:5]
    assert [s["peak_at"] for s in everything] == sorted((s["peak_at"] for s in everything), reverse=True)
    assert c.get("/api/v1/me/recovery-sessions", params={"limit": 500}).status_code == 422


def test_reads_are_logged_once_a_minute(app):
    c = login(app, "james@medaid.test")
    for _ in range(3):
        c.get("/api/v1/me/fitness")
        c.get("/api/v1/me/recovery-sessions")
    log = [e["resource"] for e in c.get("/api/v1/me/access-log", params={"limit": 100}).json()["items"]]
    assert log.count("fitness estimate") == 1 and log.count("recovery sessions") == 1


def test_export_includes_body_measurements_and_sessions(app):
    data = login(app, "james@medaid.test").get("/api/v1/me/export").json()
    assert data["profile"]["height_cm"] == 178.0 and data["profile"]["weight_source"] == "profile"
    assert len(data["recovery_sessions"]) == 8
    assert {s["source"] for s in data["recovery_sessions"]} == {"demo"}


def test_deleting_an_account_removes_what_the_next_person_could_see(app, monkeypatch, new_user):
    c = new_user()
    original = c.get("/api/v1/me").json()
    c.patch("/api/v1/me", json={"height_cm": 190, "birth_date": "2001-02-03"})
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    post_readings(c, monkeypatch, start, _session(recovery_s=150))
    poll(c, monkeypatch, start, 250)
    assert sessions(c)["total"] == 1
    assert c.delete("/api/v1/me").status_code == 204

    # Signing up again claims the same synthetic patient (the first unclaimed one by name).
    nxt = new_user()
    me = nxt.get("/api/v1/me").json()
    assert (me["first_name"], me["last_name"]) == (original["first_name"], original["last_name"])
    assert me["birth_date"] == original["birth_date"] and me["height_cm"] is None
    assert sessions(nxt)["total"] == 0
