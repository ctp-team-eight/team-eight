"""Health trend calculations. Reads a patient's readings and calls the C++ engine."""

import logging
import sqlite3
from datetime import date

import medaid_engine as engine

from ..core import config
from ..core.errors import ApiError

log = logging.getLogger("medaid")

DAYS_PER_YEAR = 365.25


def _series(db: sqlite3.Connection, patient_id: str, code: str):
    rows = db.execute(
        """SELECT display_name, unit, value, effective_date FROM observations
           WHERE patient_id = ? AND code = ? ORDER BY effective_date""",
        (patient_id, code),
    ).fetchall()
    if not rows:
        raise ApiError(404, "not_found", "No readings of this type.")
    origin = date.fromisoformat(rows[0]["effective_date"])
    # Whole days, then fractional years, as engine/README.md asks.
    t = [(date.fromisoformat(r["effective_date"]) - origin).days / DAYS_PER_YEAR for r in rows]
    y = [r["value"] for r in rows]
    dates = [r["effective_date"] for r in rows]
    return rows[0]["display_name"], rows[0]["unit"], t, y, dates


def exposure(db: sqlite3.Connection, patient_id: str, code: str) -> dict:
    name, unit, t, y, dates = _series(db, patient_id, code)
    base = {
        "code": code, "display_name": name, "unit": unit, "method": "trapezoid",
        "cumulative_unit": f"{unit}·years",
    }
    try:
        s = engine.summarize_exposure(t, y, config.MIN_POINTS)
    except engine.InsufficientDataError:
        return {**base, "status": "insufficient_data", "from_date": None, "to_date": None,
                "n_points": len(set(dates)), "duration_years": None, "cumulative": None,
                "time_weighted_average": None, "simple_average": None}
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError for code %s", code)  # no values or ids in logs
        raise ApiError(500, "internal_error", "Something went wrong on our side.")
    return {
        **base, "status": "ok", "from_date": dates[0], "to_date": dates[-1],
        "n_points": s.n_points, "duration_years": round(s.duration, 2),
        "cumulative": round(s.cumulative, 2),
        "time_weighted_average": round(s.time_weighted_average, 2),
        "simple_average": round(sum(y) / len(y), 2),
    }


def yearly_averages(db: sqlite3.Connection, patient_id: str, code: str) -> dict:
    name, unit, t, y, dates = _series(db, patient_id, code)
    base = {"code": code, "display_name": name, "unit": unit}
    try:
        ct, cy = engine.clean_series(t, y)
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError for code %s", code)
        raise ApiError(500, "internal_error", "Something went wrong on our side.")
    if len(ct) < config.MIN_POINTS:
        return {**base, "status": "insufficient_data", "years": []}

    origin = date.fromisoformat(dates[0])

    def to_t(d: date) -> float:
        return (d - origin).days / DAYS_PER_YEAR

    first_t, last_t = float(ct[0]), float(ct[-1])
    years = []
    for year in range(origin.year, date.fromisoformat(dates[-1]).year + 1):
        # Keep each calendar year inside the first and last readings.
        start = max(to_t(date(year, 1, 1)), first_t)
        end = min(to_t(date(year + 1, 1, 1)), last_t)
        n_real = sum(1 for d in dates if d.startswith(str(year)))
        if start >= end or n_real == 0:
            continue  # no real readings: the result would only be a guess
        avg = engine.average_between(ct, cy, start, end)
        years.append({"year": year, "time_weighted_average": round(avg, 2), "n_readings": n_real})
    return {**base, "status": "ok", "years": years}
