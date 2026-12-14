"""Runs the MedAid C++ engine on the real recoveries in the treadmill dataset.

The engine gets the heart rate the same way the live page gives it: times in seconds, bpm
values, nothing smoothed or fixed beforehand. The only filter is the one the API applies to
every reading it receives (25 to 240 bpm), so a reading of 0 from a lost ECG contact is dropped
just as the API would reject it. Every engine setting is left at its default.
"""

from __future__ import annotations

import math

import medaid_engine as engine
import numpy as np
import pandas as pd

# The API refuses readings outside this range (backend/app/schemas/models.py, LiveReadingIn).
MIN_BPM, MAX_BPM = 25, 240
# The backend only shows a fit as a result if tau is at most 10 minutes and its standard error
# is under half of tau (backend/app/services/live.py). Same rule here.
MAX_TAU_SECONDS = 600.0
MAX_TAU_RELATIVE_SE = 0.5
# How much effort to give the engine before the end, so it has to find the peak by itself.
# 180 s is the engine's own lookback for the climb before a peak.
LEAD_IN_S = 180.0
# The engine fits at most 3 minutes of recovery (RecoveryOptions.max_duration).
RECOVERY_S = engine.RecoveryOptions().max_duration
# The engine's peak "matches" the end of the effort if it is at most 10 s before it (the
# heart rate plateaus at the top) or 15 s after it (the ECG reading is often disturbed in the
# last seconds of running, and becomes clean a few seconds into the walk). 97% of results fall
# in this range; the few later ones come after an ECG dropout, so the engine measured from the
# wrong place (see 01b_engine_real_data.ipynb).
PEAK_MATCH_S = (-10.0, 15.0)


def heart_rate(test: pd.DataFrame, start: float | None = None,
               end: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(t, bpm) for the engine: readings from `start` to `end`, without missing or
    out-of-range values."""
    d = test[test["hr"].between(MIN_BPM, MAX_BPM)]
    if start is not None:
        d = d[d["time"] >= start]
    if end is not None:
        d = d[d["time"] <= end]
    return d["time"].to_numpy(dtype=float), d["hr"].to_numpy(dtype=float)


def shown(fit) -> bool:
    """Would the live page show this fit as a result (not "keep still")?"""
    return bool(fit.converged and 0 < fit.tau <= MAX_TAU_SECONDS and math.isfinite(fit.tau_se)
                and fit.tau_se <= MAX_TAU_RELATIVE_SE * fit.tau)


def fastest_fall(t: np.ndarray, y: np.ndarray, hi: float = 200.0) -> float | None:
    """The fastest fall within 5 s after the peak, as the engine's band-moved rule measures it.

    The rule refuses when that fall is over `artifact_drop` (27 bpm). Asking the engine with
    different `artifact_drop` values and finding the smallest one it accepts gives the fall
    itself, measured by the engine's own code, to within 0.05 bpm. None if the engine gives
    no result for another reason."""
    try:
        engine.analyze_recovery(t, y, artifact_drop=hi)
    except (engine.InsufficientDataError, engine.SensorArtifactError):
        return None
    lo = 0.0
    while hi - lo > 0.05:
        mid = (lo + hi) / 2
        try:
            engine.analyze_recovery(t, y, artifact_drop=mid)
            hi = mid
        except engine.SensorArtifactError:
            lo = mid
        except engine.InsufficientDataError:
            return None
    return round(hi, 1)


def analyze(t: np.ndarray, y: np.ndarray, effort_end: float) -> dict:
    """One call to analyze_recovery with the default settings, as a flat row."""
    row = {"n_readings": len(t)}
    try:
        window = engine.find_recovery(t, y)
    except engine.InvalidSeriesError as e:
        return {**row, "status": "invalid_series", "error": str(e)}
    if window is None:
        return {**row, "status": "no_peak"}
    row.update(peak_time=window.peak_time, peak_bpm=window.peak_value,
               peak_minus_end_s=window.peak_time - effort_end,
               window_s=window.duration, peak_at_start=window.at_start)
    try:
        r = engine.analyze_recovery(t, y)
    except engine.SensorArtifactError:
        return {**row, "status": "band_moved"}
    except engine.InsufficientDataError as e:
        return {**row, "status": "insufficient_data", "error": str(e)}
    except engine.InvalidSeriesError as e:
        return {**row, "status": "invalid_series", "error": str(e)}
    except Exception as e:  # anything else is a bug worth seeing, not hiding
        return {**row, "status": "other_error", "error": f"{type(e).__name__}: {e}"}
    f = r.fit
    row.update(
        status="ok" if shown(f) else "keep_still",
        hrr=r.hrr, hrr_observed=r.hrr_observed,
        tau=f.tau, tau_se=f.tau_se, rest=f.rest, rest_se=f.rest_se,
        amplitude=f.amplitude, r_squared=f.r_squared, rmse=f.rmse,
        fit_points=f.n_points, converged=f.converged, iterations=f.iterations,
        spikes_removed=r.n_spikes_removed,
    )
    return row


def reference_hrr60(t: np.ndarray, y: np.ndarray, effort_end: float) -> float | None:
    """The textbook HRR60, worked out without the engine: the heart rate in the last 5 s of
    the effort minus the heart rate 57-63 s after the effort stopped. Medians of the raw
    readings in each window, so one ECG dropout can't decide it. None if either window is
    empty."""
    at_end = y[(t > effort_end - 5) & (t <= effort_end)]
    at_60 = y[(t >= effort_end + 57) & (t <= effort_end + 63)]
    if len(at_end) == 0 or len(at_60) == 0:
        return None
    return float(np.median(at_end) - np.median(at_60))


def test_features(test: pd.DataFrame, effort_end: float) -> dict:
    """Everything the engine says about one test's recovery, plus checks around it.

    The features come from the heart rate starting at the end of the effort, which the
    dataset tells us. The engine then takes the recording as starting at the peak (like a
    strap connected right after exercising) and needs a fall of at least 15 bpm after it.

    Only the first RECOVERY_S seconds after the end are given: the engine never fits more
    than that (max_duration), and a few recordings go on for minutes, one with a second run.

    A second run starts 3 minutes before the end, so the engine has to find the peak by itself.
    It checks the peak detection only: the features don't come from it."""
    stop = effort_end + RECOVERY_S
    t, y = heart_rate(test, start=effort_end, end=stop)
    row = analyze(t, y, effort_end)
    row["peak_matches_end"] = bool(PEAK_MATCH_S[0] <= row.get("peak_minus_end_s", np.nan) <= PEAK_MATCH_S[1])
    row["fastest_fall_5s"] = fastest_fall(t, y)
    t_all, y_all = heart_rate(test)
    row["hrr60_reference"] = reference_hrr60(t_all, y_all, effort_end)

    t_lead, y_lead = heart_rate(test, start=effort_end - LEAD_IN_S, end=stop)
    lead = analyze(t_lead, y_lead, effort_end)
    row["lead_status"] = lead["status"]
    row["lead_peak_minus_end_s"] = lead.get("peak_minus_end_s")
    row["lead_hrr"] = lead.get("hrr")
    row["lead_tau"] = lead.get("tau")
    row["lead_fastest_fall_5s"] = fastest_fall(t_lead, y_lead)
    return row


def truncated_features(test: pd.DataFrame, effort_end: float, seconds: float) -> dict:
    """The engine's result using only the first `seconds` of the recovery: how the features
    change when less of the recovery is recorded (used for the domain-shift check)."""
    t, y = heart_rate(test, start=effort_end, end=effort_end + seconds)
    return analyze(t, y, effort_end)
