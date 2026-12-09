"""Live heart rate from a wearable. Each reading is stamped with the server's clock, and
the C++ engine computes the time-weighted average, the same trapezoid rule as the lab
trends, but with time in minutes instead of years."""

import logging
import uuid
from datetime import datetime, timedelta, timezone

import medaid_engine as engine

from ..core.db import Database
from ..core import config
from ..core.errors import ApiError

log = logging.getLogger("medaid")


def _now() -> datetime:
    return datetime.now(timezone.utc)  # replaced in tests, to control the timing


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def add(db: Database, patient_id: str, bpm: int, source: str) -> dict:
    # The server's clock, not the browser's: a laptop with a wrong clock can't reorder readings.
    reading = {"recorded_at": _iso(_now()), "bpm": bpm, "source": source}
    db.execute("INSERT INTO live_readings VALUES (?,?,?,?,?)",
               (str(uuid.uuid4()), patient_id, reading["recorded_at"], bpm, source))
    return reading


def clear(db: Database, patient_id: str) -> None:
    db.execute("DELETE FROM live_readings WHERE patient_id = ?", (patient_id,))


# The chart doesn't need more points than a screen is wide. The averages always use every reading.
MAX_CHART_POINTS = 600


def _thin(rows: list[dict]) -> list[dict]:
    """Average consecutive readings in equal groups, so an hour of one-per-second readings
    stays small to send every 2 seconds."""
    if len(rows) <= MAX_CHART_POINTS:
        return rows
    size = -(-len(rows) // MAX_CHART_POINTS)  # ceiling division
    thinned = []
    for i in range(0, len(rows), size):
        group = rows[i:i + size]
        middle = group[len(group) // 2]
        thinned.append({**middle, "bpm": round(sum(r["bpm"] for r in group) / len(group))})
    return thinned


def summary(db: Database, patient_id: str, minutes: int) -> dict:
    since = _iso(_now() - timedelta(minutes=minutes))
    rows = [dict(r) for r in db.execute(
        """SELECT recorded_at, bpm, source FROM live_readings
           WHERE patient_id = ? AND recorded_at >= ? ORDER BY recorded_at""",
        (patient_id, since),
    )]
    base = {"window_minutes": minutes, "readings": _thin(rows), "latest": rows[-1] if rows else None}
    empty = {**base, "status": "insufficient_data", "n_points": len({r["recorded_at"] for r in rows}),
             "duration_minutes": None, "time_weighted_average": None, "simple_average": None}
    if not rows:
        return empty

    origin = _parse(rows[0]["recorded_at"])
    t = [(_parse(r["recorded_at"]) - origin).total_seconds() / 60 for r in rows]
    y = [r["bpm"] for r in rows]
    try:
        s = engine.summarize_exposure(t, y, config.MIN_POINTS)
    except engine.InsufficientDataError:
        return empty
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError for live readings")  # no values or ids in logs
        raise ApiError(500, "internal_error", "Something went wrong on our side.")
    return {
        **base, "status": "ok", "n_points": s.n_points,
        "duration_minutes": round(s.duration, 2),
        "time_weighted_average": round(s.time_weighted_average, 1),
        "simple_average": round(sum(y) / len(y), 1),
    }
