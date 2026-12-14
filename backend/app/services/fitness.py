"""Fitness estimate from heart-rate recovery: the patient's profile, the saved recovery results,
the VO2 max estimate, percentiles, the trend over sessions and plain-language recommendations.

The numbers come from fitness_model.py (the model trained on PhysioNet treadmill tests). This
module adds the patient's data from the database. Everything is educational: the estimate is
not a diagnosis, and no recommendation says "you have" or "you are at risk".
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from ..core.db import Database
from ..core.deps import utc_now
from . import fitness_model

# The body-weight lab (LOINC), used when the patient hasn't entered a weight.
WEIGHT_LOINC = "29463-7"
# A trend needs at least this many saved results.
MIN_SESSIONS_FOR_TREND = 3
# Two results with peaks closer than this are the same recovery seen on two polls (the peak can
# move by a reading or two as the moving average settles).
SAME_PEAK_SECONDS = 15
# Cole CR et al., NEJM 1999: a drop of 12 bpm or less in the first minute after a treadmill test
# was linked to higher mortality.
COLE_HRR60_BPM = 12
COLE = {"label": "Cole et al., N Engl J Med, 1999",
        "url": "https://doi.org/10.1056/NEJM199910283411804"}
# WHO 2020 guidelines (Bull FC et al., Br J Sports Med 2020;54:1451-1462): adults 150-300 min of
# moderate activity a week; children and adolescents an average of 60 min a day.
WHO = {"label": "WHO guidelines on physical activity (Bull et al., Br J Sports Med, 2020)",
       "url": "https://doi.org/10.1136/bjsports-2020-102955"}
CARDIOLOGY_LINK = {"label": "Find a cardiologist", "href": "/providers?specialty=cardiology"}
# The fixed home test (see the Live page): the squats of the Ruffier test, as in Sartor et al.,
# PLoS One 2016 (https://doi.org/10.1371/journal.pone.0168154), with a standing recovery. A fixed
# count and pace keep the effort the same from one session to the next.
TEST_PROTOCOL = ("Stand still for 1 minute, do 30 squats in 45 seconds (one every 1.5 seconds), "
                 "then stand still for 2 minutes.")
DISCLAIMER = ("An estimate, not a measurement: the model learned from maximal treadmill tests of "
              "mostly young athletes, and a few squats at home are a much smaller test. For "
              "education only. This is not a diagnosis or medical advice.")


def _parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _iso_ms(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def age_on(birth_date: str, when: date) -> float:
    return (when - date.fromisoformat(birth_date)).days / 365.25


# ---- the profile


def profile(db: Database, patient_id: str) -> dict:
    """Birth date, sex, height and weight, with the patient's own entries taking precedence over
    the record. Weight falls back to the latest body-weight lab result."""
    row = db.execute(
        """SELECT p.birth_date AS record_birth_date, p.sex AS record_sex,
                  f.birth_date, f.sex, f.height_cm, f.weight_kg
           FROM patients p LEFT JOIN fitness_profiles f ON f.patient_id = p.id WHERE p.id = ?""",
        (patient_id,),
    ).fetchone()
    weight, weight_source, weight_date = row["weight_kg"], None, None
    if weight is not None:
        weight_source = "profile"
    else:
        lab = db.execute(
            """SELECT value, effective_date FROM observations WHERE patient_id = ? AND code = ?
               ORDER BY effective_date DESC LIMIT 1""", (patient_id, WEIGHT_LOINC)).fetchone()
        if lab is not None:
            weight, weight_source, weight_date = lab["value"], "lab_record", lab["effective_date"]
    return {
        "birth_date": row["birth_date"] or row["record_birth_date"],
        "sex": row["sex"] or row["record_sex"],
        "height_cm": row["height_cm"],
        "weight_kg": weight,
        "weight_source": weight_source,
        "weight_date": weight_date,
    }


def update_profile(db: Database, patient_id: str, changes: dict) -> None:
    """Save the fields the patient sent. A field sent as null clears their entry (weight then
    falls back to the lab record, birth date and sex to the patient record)."""
    current = db.execute(
        "SELECT birth_date, sex, height_cm, weight_kg FROM fitness_profiles WHERE patient_id = ?",
        (patient_id,)).fetchone()
    row = {k: (current[k] if current else None) for k in ("birth_date", "sex", "height_cm", "weight_kg")}
    row.update(changes)
    db.execute(
        """INSERT INTO fitness_profiles (patient_id, birth_date, sex, height_cm, weight_kg, updated_at)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT (patient_id) DO UPDATE SET birth_date = excluded.birth_date, sex = excluded.sex,
               height_cm = excluded.height_cm, weight_kg = excluded.weight_kg, updated_at = excluded.updated_at""",
        (patient_id, row["birth_date"], row["sex"], row["height_cm"], row["weight_kg"], utc_now()),
    )


def missing_fields(p: dict) -> list[str]:
    """What the model still needs. Sex must be one the dataset records (female or male)."""
    missing = [k for k in ("birth_date", "height_cm", "weight_kg") if p[k] is None]
    if p["sex"] not in fitness_model.SEXES:
        missing.insert(1, "sex")
    return missing


def bmi(p: dict) -> float | None:
    if p["height_cm"] is None or p["weight_kg"] is None:
        return None
    return p["weight_kg"] / (p["height_cm"] / 100) ** 2


def _inputs(p: dict, when: date, session: dict | None) -> dict:
    values = {"age": age_on(p["birth_date"], when), "sex_female": 1.0 if p["sex"] == "female" else 0.0,
              "bmi": bmi(p)}
    if session is not None:
        values.update(hrr60=session["hrr60"], tau=session["tau_s"])
    return values


def _estimate(p: dict, when: date, session: dict | None) -> dict | None:
    if missing_fields(p):
        return None
    model = fitness_model.load_model(fitness_model.MODEL_PATH)
    name = "with_recovery" if session is not None else "non_exercise"
    e = fitness_model.estimate(model, name, _inputs(p, when, session), p["sex"])
    return {"vo2max": e["estimate"], "low": e["low"], "high": e["high"], "level": e["level"],
            "unit": model["target"]["unit"], "model": name,
            "outside_training_range": e["outside_training_range"]}


def model_version() -> str:
    model = fitness_model.load_model(fitness_model.MODEL_PATH)
    return "placeholder" if model.get("placeholder") else model["trained_on"]


# ---- saving recovery results from the live page


def save_session(db: Database, patient_id: str, recovery: dict, source: str) -> None:
    """Save a recovery result that the live page shows (status ok). The page asks every 2
    seconds and the result improves as the recovery goes on, so a result whose peak is within
    SAME_PEAK_SECONDS of a saved one replaces it instead of adding a row."""
    if recovery.get("status") != "ok":
        return
    measured = recovery.get("hrr60_measured")
    peak = _parse_time(recovery["peak_at"])
    session = {
        "peak_at": recovery["peak_at"], "source": source, "peak_bpm": recovery["peak_bpm"],
        "hrr60": measured if measured is not None else recovery["hrr60"],
        "hrr60_kind": "measured" if measured is not None else "curve",
        "tau_s": recovery["tau_seconds"], "tau_se_s": recovery["tau_seconds_se"],
        "rest_bpm": recovery["resting_bpm"], "r_squared": recovery["r_squared"],
        "n_readings": recovery["n_points"],
    }
    estimate = _estimate(profile(db, patient_id), peak.date(), session)
    values = (
        utc_now(), source, session["peak_bpm"], session["hrr60"], session["hrr60_kind"],
        session["tau_s"], session["tau_se_s"], session["rest_bpm"], session["r_squared"],
        session["n_readings"], "ok",
        estimate and estimate["vo2max"], estimate and estimate["low"], estimate and estimate["high"],
        model_version(),
    )
    same = db.execute(
        """SELECT id FROM recovery_sessions WHERE patient_id = ? AND peak_at BETWEEN ? AND ?
           ORDER BY peak_at LIMIT 1""",
        (patient_id, _iso_ms(peak - timedelta(seconds=SAME_PEAK_SECONDS)),
         _iso_ms(peak + timedelta(seconds=SAME_PEAK_SECONDS))),
    ).fetchone()
    if same is not None:
        db.execute(
            """UPDATE recovery_sessions SET saved_at = ?, source = ?, peak_bpm = ?, hrr60 = ?,
                   hrr60_kind = ?, tau_s = ?, tau_se_s = ?, rest_bpm = ?, r_squared = ?, n_readings = ?,
                   engine_status = ?, vo2max_estimate = ?, vo2max_low = ?, vo2max_high = ?, model_version = ?
               WHERE id = ?""", (*values, same["id"]))
        return
    db.execute(
        """INSERT INTO recovery_sessions (id, patient_id, peak_at, saved_at, source, peak_bpm, hrr60,
               hrr60_kind, tau_s, tau_se_s, rest_bpm, r_squared, n_readings, engine_status,
               vo2max_estimate, vo2max_low, vo2max_high, model_version)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT (patient_id, peak_at) DO NOTHING""",
        (str(uuid.uuid4()), patient_id, recovery["peak_at"], *values),
    )


# ---- reading the history

_COLUMNS = """peak_at, source, peak_bpm, hrr60, hrr60_kind, tau_s, tau_se_s, rest_bpm, r_squared,
              n_readings, vo2max_estimate, vo2max_low, vo2max_high, model_version"""


def session_out(r) -> dict:
    return {
        "peak_at": r["peak_at"], "source": r["source"], "peak_bpm": round(r["peak_bpm"], 1),
        "hrr60": round(r["hrr60"], 1), "hrr60_kind": r["hrr60_kind"],
        "tau_seconds": round(r["tau_s"], 1), "tau_seconds_se": round(r["tau_se_s"], 1),
        "resting_bpm": round(r["rest_bpm"], 1), "r_squared": round(r["r_squared"], 3),
        "n_readings": r["n_readings"],
        "vo2max_estimate": r["vo2max_estimate"], "vo2max_low": r["vo2max_low"],
        "vo2max_high": r["vo2max_high"], "model_version": r["model_version"],
    }


def sessions_page(db: Database, patient_id: str, limit: int, offset: int) -> dict:
    total = db.execute("SELECT COUNT(*) AS total FROM recovery_sessions WHERE patient_id = ?",
                       (patient_id,)).fetchone()["total"]
    rows = db.execute(
        f"""SELECT {_COLUMNS} FROM recovery_sessions WHERE patient_id = ?
            ORDER BY peak_at DESC LIMIT ? OFFSET ?""", (patient_id, limit, offset)).fetchall()
    return {"items": [session_out(r) for r in rows], "total": total, "limit": limit, "offset": offset}


def all_sessions(db: Database, patient_id: str) -> list[dict]:
    """Every saved result, oldest first, with the raw column names (tau_s, ...)."""
    return [dict(r) for r in db.execute(
        f"SELECT {_COLUMNS} FROM recovery_sessions WHERE patient_id = ? ORDER BY peak_at",
        (patient_id,))]


# ---- the trend


def trend(sessions: list[dict]) -> dict:
    """How HRR60 changed over the saved results: a least-squares line against time, so one
    unusually good or bad day moves it less than comparing the first and last sessions would.
    "improving" or "declining" only when the 95% confidence interval of the slope excludes zero;
    otherwise "no_clear_change". A bigger drop means a faster recovery, so up is better."""
    base = {"n_sessions": len(sessions), "needed_sessions": MIN_SESSIONS_FOR_TREND, "metric": "hrr60",
            "unit": "bpm", "first_at": None, "last_at": None, "hrr60_start": None, "hrr60_end": None,
            "change_bpm": None, "change_percent": None, "per_week_bpm": None,
            "per_week_low": None, "per_week_high": None, "direction": None,
            "note": "HRR60 also depends on how hard you exercised: compare sessions done the same way."}
    times = [_parse_time(s["peak_at"]) for s in sessions]
    days = [(t - times[0]).total_seconds() / 86400 for t in times] if times else []
    line = fitness_model.linear_trend(days, [s["hrr60"] for s in sessions]) if len(sessions) >= MIN_SESSIONS_FOR_TREND else None
    if line is None:
        return {**base, "status": "not_enough_sessions"}
    start, end = line["intercept"], line["intercept"] + line["slope"] * days[-1]
    if line["slope_low"] > 0:
        direction = "improving"
    elif line["slope_high"] < 0:
        direction = "declining"
    else:
        direction = "no_clear_change"
    return {
        **base, "status": "ok", "first_at": sessions[0]["peak_at"], "last_at": sessions[-1]["peak_at"],
        "hrr60_start": round(start, 1), "hrr60_end": round(end, 1),
        "change_bpm": round(end - start, 1),
        "change_percent": round(100 * (end - start) / start, 1) if start > 0 else None,
        "per_week_bpm": round(7 * line["slope"], 2), "per_week_low": round(7 * line["slope_low"], 2),
        "per_week_high": round(7 * line["slope_high"], 2), "direction": direction,
    }


# ---- recommendations


def _rec(code: str, title: str, text: str, reason: str, source: dict | None = None,
         link: dict | None = None) -> dict:
    return {"code": code, "title": title, "text": text, "reason": reason, "source": source, "link": link}


def recommendations(p: dict, missing: list[str], latest: dict | None, n_sessions: int,
                    vo2_percentile: dict | None, trend_: dict, age: float) -> list[dict]:
    """Simple, transparent rules. Every number comes from a cited source, or isn't used."""
    recs = []
    if missing:
        names = {"birth_date": "date of birth", "sex": "sex", "height_cm": "height", "weight_kg": "weight"}
        recs.append(_rec(
            "complete_profile", "Add your details",
            f"Add your {', '.join(names[m] for m in missing)} on the My data page to get a fitness estimate.",
            "The model needs age, sex and body size (BMI) along with your recovery.",
            link={"label": "Go to My data", "href": "/profile"}))
    if latest is not None and latest["hrr60_kind"] == "measured" and latest["hrr60"] <= COLE_HRR60_BPM:
        recs.append(_rec(
            "slow_recovery", "Consider discussing your recovery with a doctor",
            f"A drop of {COLE_HRR60_BPM} bpm or less in the first minute after exercise was linked to "
            "higher risk in a large study (Cole et al., NEJM, 1999). This home test isn't a "
            "diagnosis, and a few squats are a much smaller test than the treadmill test in that "
            "study, but consider discussing it with a doctor.",
            f"Your heart rate fell {latest['hrr60']:.0f} bpm in the first minute of your latest "
            f"session, measured by the engine.",
            source=COLE, link=CARDIOLOGY_LINK))
    if vo2_percentile and vo2_percentile["status"] == "ok" and vo2_percentile["percentile"] < 25:
        amount = ("an average of 60 minutes a day of moderate to vigorous activity" if age < 18
                  else "150 to 300 minutes of moderate activity a week")
        recs.append(_rec(
            "build_fitness", "Build up regular activity",
            f"The WHO recommends {amount}. If you're not used to exercise, consider talking to a "
            "doctor before you start. Repeat this same test once a week to see your progress.",
            "Your estimate is in the lowest quarter of people your age and sex in the dataset, who "
            "are mostly athletes, so this compares you with a fit group.",
            source=WHO))
    if trend_["status"] == "ok" and trend_["direction"] == "improving":
        change = f" ({trend_['change_percent']:+.0f}%)" if trend_["change_percent"] is not None else ""
        recs.append(_rec(
            "improving", "Your recovery is getting faster",
            f"Your drop in the first minute went from about {trend_['hrr60_start']:.0f} to "
            f"{trend_['hrr60_end']:.0f} bpm over {trend_['n_sessions']} sessions{change}. Keep it up.",
            "The trend line through your sessions rises, and its 95% confidence interval stays above zero."))
    if n_sessions < MIN_SESSIONS_FOR_TREND:
        recs.append(_rec(
            "how_to_test", "How to do a good test",
            f"Wear the band on your upper arm and connect it. {TEST_PROTOCOL} Do it the same way "
            "each time, about once a week.",
            f"How hard you exercise changes the result a lot, so only sessions done the same way can "
            f"be compared. With {MIN_SESSIONS_FOR_TREND} or more, we can show your trend."))
    return recs


# ---- the whole answer for GET /me/fitness


def about() -> dict:
    model = fitness_model.load_model(fitness_model.MODEL_PATH)
    m = model["models"]["with_recovery"]
    cv = m["cv"]
    return {
        "model_is_placeholder": bool(model.get("placeholder")),
        "model_description": m.get("description", ""),
        "trained_on": model["trained_on"],
        "target": model["target"]["definition"],
        "cv_mae": cv["mae"]["mean"], "cv_mae_sd": cv["mae"]["sd"],
        "cv_r2": cv["r2"]["mean"],
        # The age, sex and BMI model's accuracy, so the page can say what the recovery added.
        "cv_mae_without_session": model["models"]["non_exercise"]["cv"]["mae"]["mean"],
        "cv_r2_without_session": model["models"]["non_exercise"]["cv"]["r2"]["mean"],
        "interval_level": m["interval"]["level"],
        "interval_coverage": cv.get("interval_coverage", {}).get("mean"),
        "n_tests": model["dataset"].get("n_tests"), "n_people": model["dataset"].get("n_people"),
        "dataset_citation": model["dataset"]["citation"], "dataset_doi": model["dataset"]["doi"],
        "license_note": model["dataset"]["license_note"],
        "disclaimer": DISCLAIMER,
    }


def fitness(db: Database, patient_id: str, today: date | None = None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    p = profile(db, patient_id)
    missing = missing_fields(p)
    sessions = all_sessions(db, patient_id)
    latest = sessions[-1] if sessions else None
    norms = fitness_model.load_norms(fitness_model.NORMS_PATH)

    age = age_on(p["birth_date"], today) if p["birth_date"] else None
    estimate = _estimate(p, today, latest) if latest else None
    percentiles = {"vo2max": None, "hrr60": None}
    if age is not None and p["sex"] in fitness_model.SEXES:
        if estimate:
            percentiles["vo2max"] = fitness_model.percentile(norms, "vo2max", p["sex"], age, estimate["vo2max"])
        if latest:
            percentiles["hrr60"] = fitness_model.percentile(norms, "hrr60", p["sex"], age, latest["hrr60"])
    for key, metric in (("vo2max", "vo2max"), ("hrr60", "hrr60")):
        if percentiles[key] is not None:
            percentiles[key]["caveat"] = norms["metrics"][metric]["caveat"]
    trend_ = trend(sessions)

    if missing:
        status = "missing_profile"
    elif latest is None:
        status = "no_session"
    else:
        status = "ok"
    b = bmi(p)
    return {
        "status": status,
        "missing_fields": missing,
        "profile": {"age_years": round(age, 1) if age is not None else None, "sex": p["sex"],
                    "height_cm": p["height_cm"], "weight_kg": p["weight_kg"],
                    "weight_source": p["weight_source"], "bmi": round(b, 1) if b else None},
        "latest_session": session_out(latest) if latest else None,
        "estimate": estimate,
        "estimate_without_session": _estimate(p, today, None),
        "percentiles": percentiles,
        "trend": trend_,
        "recommendations": recommendations(p, missing, latest, len(sessions), percentiles["vo2max"],
                                           trend_, age if age is not None else 99),
        "about": about(),
    }
