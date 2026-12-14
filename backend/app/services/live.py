"""Live heart rate from a wearable. Each reading is stamped with the server's clock. The C++
engine cleans the signal (spikes, gaps), computes the time-weighted average with the same
trapezoid rule as the lab trends, and measures heart-rate recovery after exercise by
fitting an exponential curve."""

import logging
import math
import uuid
from datetime import datetime, timedelta, timezone

import medaid_engine as engine

from ..core.db import Database
from ..core import config
from ..core.errors import ApiError
from . import fitness

log = logging.getLogger("medaid")


def _now() -> datetime:
    return datetime.now(timezone.utc)  # replaced in tests, to control the timing


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _num(x: float | None, digits: int = 1) -> float | None:
    """Round for the response, and turn NaN or infinity (a parameter the data can't pin down
    yet) into null, which JSON can carry."""
    return round(x, digits) if x is not None and math.isfinite(x) else None


def add(db: Database, patient_id: str, bpm: int, source: str) -> dict:
    # The server's clock, not the browser's: a laptop with a wrong clock can't reorder readings.
    reading = {"recorded_at": _iso(_now()), "bpm": bpm, "source": source}
    db.execute("INSERT INTO live_readings VALUES (?,?,?,?,?)",
               (str(uuid.uuid4()), patient_id, reading["recorded_at"], bpm, source))
    return reading


def clear(db: Database, patient_id: str) -> None:
    db.execute("DELETE FROM live_readings WHERE patient_id = ?", (patient_id,))


# A silence longer than this means the strap lost contact. The engine doesn't integrate
# across it, and the chart doesn't draw a line across it.
GAP_SECONDS = 10.0
# Sensor glitches: a reading further than this from its neighbours' median is a spike.
SPIKE_MIN_BPM = 10.0
# The chart doesn't need more points than a screen is wide. The engine always uses every reading.
MAX_CHART_POINTS = 600
# A fit is only shown as a result if tau is plausible and pinned down: tau at most 10
# minutes, with a standard error under half of tau. Early in a slow recovery the readings
# still look like a straight line, so tau can't be pinned down yet.
MAX_TAU_SECONDS = 600.0
MAX_TAU_RELATIVE_SE = 0.5


def _chart_points(t: list[float], rows: list[dict], cleaned: list[float]) -> list[dict]:
    """The readings for the chart, numbered by segment (stretch between gaps), with the
    cleaned values the engine uses and the raw value of any spike it removed. Long sessions
    are thinned by averaging consecutive readings in equal groups, never across a gap, so an
    hour of one-per-second readings stays small to send every 2 seconds."""
    starts = engine.split_at_gaps(t, GAP_SECONDS) if t else []
    bounds = list(zip(starts, starts[1:] + [len(rows)]))
    size = max(1, -(-len(rows) // MAX_CHART_POINTS))  # ceiling division
    points = []
    for segment, (first, end) in enumerate(bounds):
        for i in range(first, end, size):
            idx = range(i, min(i + size, end))
            spikes = [rows[k]["bpm"] for k in idx if rows[k]["bpm"] != cleaned[k]]
            points.append({
                "recorded_at": rows[idx[len(idx) // 2]]["recorded_at"], "segment": segment,
                "bpm": round(sum(cleaned[k] for k in idx) / len(idx)),
                "spike_bpm": spikes[0] if spikes else None,
            })
    return points


def _recovery(t: list[float], y: list[int], origin: datetime) -> dict:
    """Heart-rate recovery after the most recent exercise peak (times in seconds)."""
    needed = engine.RecoveryOptions().min_duration
    base = {"status": "no_exercise", "needed_seconds": needed}
    if len(t) < 5:
        return base
    try:
        window = engine.find_recovery(t, y)
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError in find_recovery")  # no values or ids in logs
        return base
    if window is None:
        return base
    # The recording starts at the peak (the strap was connected after exercising): the climb
    # wasn't seen, so the real peak may have been earlier and higher, and any HRR60 or tau from
    # here would be off. Treat it as no exercise yet: nothing is shown or saved.
    if window.at_start:
        return base

    base.update(
        status="in_progress",
        peak_at=_iso(origin + timedelta(seconds=window.peak_time)),
        peak_bpm=_num(window.peak_value),
        seconds_since_peak=_num(window.duration),
        peak_at_start=window.at_start,
    )
    if window.duration < needed:
        return base

    # Still recording if the latest reading is part of the window and it hasn't reached its
    # full length. Then an unclear curve can still become clear, so keep waiting.
    options = engine.RecoveryOptions()
    still_recording = (window.peak_time + window.duration >= t[-1]
                       and window.duration < options.max_duration)
    not_yet = {**base, "status": "in_progress" if still_recording else "unclear"}
    try:
        result = engine.analyze_recovery(t, y)
    except engine.SensorArtifactError:
        # The readings fell faster than a heart can slow down: the band moved, so any
        # number from this recording would be wrong.
        return {**base, "status": "band_moved"}
    except engine.InsufficientDataError:
        return not_yet  # the readings don't fall (yet)
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError in analyze_recovery")
        return {**base, "status": "unclear"}
    fit = result.fit
    pinned_down = (fit.converged and 0 < fit.tau <= MAX_TAU_SECONDS
                   and math.isfinite(fit.tau_se) and fit.tau_se <= MAX_TAU_RELATIVE_SE * fit.tau)
    if not pinned_down:
        return not_yet

    # The fitted curve over the window it was fitted to: never beyond the data.
    peak = origin + timedelta(seconds=window.peak_time)
    steps = int(window.duration // 2) + 1
    curve = [{"recorded_at": _iso(peak + timedelta(seconds=2 * k)), "bpm": round(fit.at(2 * k), 1)}
             for k in range(steps)]
    return {
        **base,
        "status": "ok",
        "resting_bpm": _num(fit.rest),
        "resting_bpm_se": _num(fit.rest_se),
        "amplitude_bpm": _num(fit.amplitude),
        "tau_seconds": _num(fit.tau),
        "tau_seconds_se": _num(fit.tau_se),
        "hrr60": _num(result.hrr),
        "hrr60_measured": _num(result.hrr_observed),
        "r_squared": _num(fit.r_squared, 3),
        "rmse": _num(fit.rmse),
        "n_points": fit.n_points,
        "iterations": fit.iterations,
        "curve": curve,
    }


def summary(db: Database, patient_id: str, minutes: int) -> dict:
    since = _iso(_now() - timedelta(minutes=minutes))
    rows = [dict(r) for r in db.execute(
        """SELECT recorded_at, bpm, source FROM live_readings
           WHERE patient_id = ? AND recorded_at >= ? ORDER BY recorded_at""",
        (patient_id, since),
    )]
    origin = _parse(rows[0]["recorded_at"]) if rows else _now()
    t = [(_parse(r["recorded_at"]) - origin).total_seconds() for r in rows]  # seconds
    y = [r["bpm"] for r in rows]

    try:
        despiked, spikes = engine.hampel_filter(y, 5, 3.0, SPIKE_MIN_BPM)
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError in hampel_filter")
        raise ApiError(500, "internal_error", "Something went wrong on our side.")
    despiked = despiked.tolist()

    recovery = _recovery(t, y, origin)
    if recovery["status"] == "ok":
        # Every result the page shows goes into the recovery history, once per recovery.
        fitness.save_session(db, patient_id, recovery, rows[-1]["source"])
        recovery["session_saved"] = True
    base = {
        "window_minutes": minutes, "latest": rows[-1] if rows else None,
        "gap_seconds": GAP_SECONDS, "gaps": 0, "spikes_removed": spikes,
        "readings": _chart_points(t, rows, despiked), "recovery": recovery,
    }
    empty = {**base, "status": "insufficient_data", "n_points": len(set(t)),
             "duration_minutes": None, "time_weighted_average": None, "simple_average": None}
    if not rows:
        return empty

    try:
        s = engine.summarize_exposure_with_gaps(t, despiked, GAP_SECONDS, config.MIN_POINTS)
    except engine.InsufficientDataError:
        return empty
    except engine.InvalidSeriesError:
        log.error("InvalidSeriesError for live readings")  # no values or ids in logs
        raise ApiError(500, "internal_error", "Something went wrong on our side.")
    return {
        **base, "status": "ok", "n_points": s.n_points,
        "gaps": s.n_segments - 1,
        "duration_minutes": round(s.duration / 60, 2),
        "time_weighted_average": round(s.time_weighted_average, 1),
        "simple_average": round(sum(y) / len(y), 1),
    }
