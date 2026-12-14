"""Loading and splitting the treadmill tests, shared by the notebooks and build_model.py.

Dataset: Mongin D, García Romero J, Alvero Cruz JR. Treadmill Maximal Exercise Tests from the
Exercise Physiology and Human Performance Lab of the University of Malaga (version 1.0.1).
PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442

Each test is a warm-up walk (5 km/h, sometimes standing first), a run with the speed going up
until the person can't go on, then a walk at 5 km/h again: the recovery. Readings are one
per breath, so they come every 2 to 3 seconds, not on a fixed clock.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ANALYSIS = Path(__file__).resolve().parents[1]
RAW = ANALYSIS / "data" / "raw"
PROCESSED = ANALYSIS / "data" / "processed"
RESULTS = ANALYSIS / "results"

DATASET_VERSION = "1.0.1"
DATASET_CITATION = (
    "Mongin D, García Romero J, Alvero Cruz JR. Treadmill Maximal Exercise Tests from the "
    "Exercise Physiology and Human Performance Lab of the University of Malaga (version 1.0.1). "
    "PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442"
)

RECOVERY_SPEED = 5.0  # km/h: the walk after the effort (and usually the warm-up)
VO2MAX_WINDOW_S = 30  # s: VO2 max is the highest 30-second average of VO2 (see 01_explore)


def load_subjects() -> pd.DataFrame:
    """One row per test: age, weight, height, sex, and the room's temperature and humidity."""
    s = pd.read_csv(RAW / "subject-info.csv")
    s = s.rename(columns=str.lower).rename(columns={"id": "participant", "id_test": "test"})
    s["sex"] = s["sex"].map({0: "male", 1: "female"})  # the dataset codes women as 1
    s["bmi"] = s["weight"] / (s["height"] / 100) ** 2
    return s


def load_measures() -> pd.DataFrame:
    """One row per breath: time since the test started (s), speed (km/h), HR (bpm), VO2 and
    VCO2 (mL/min), respiration rate, ventilation (L/min)."""
    m = pd.read_csv(RAW / "test_measure.csv")
    m = m.rename(columns=str.lower).rename(columns={"id": "participant", "id_test": "test"})
    return m.sort_values(["test", "time"], kind="stable").reset_index(drop=True)


def effort_end(test: pd.DataFrame) -> float | None:
    """When the effort stopped: the last reading before the treadmill's biggest one-step drop
    in speed. At the end of the effort the speed goes from the top speed back to the walk in
    one step (every test has such a drop of at least 2 km/h). "Last reading above 5 km/h"
    isn't enough: 3 tests recover at 5.3 to 7 km/h, and some stop the treadmill (5 to 0 km/h)
    at the end of the recovery, which is a smaller drop. None if there is no drop of 2 km/h."""
    speed = test["speed"].to_numpy(dtype=float)
    if len(speed) < 2:
        return None
    drops = speed[:-1] - speed[1:]
    biggest = drops.max()
    if biggest < 2.0:
        return None
    last_effort = np.flatnonzero(drops == biggest)[-1]
    return float(test["time"].iloc[last_effort])


def phases(test: pd.DataFrame) -> dict:
    """How one test is built: warm-up, effort, end of effort and recovery, with timings."""
    t = test["time"].to_numpy(dtype=float)
    speed = test["speed"].to_numpy(dtype=float)
    hr = test["hr"].to_numpy(dtype=float)
    end = effort_end(test)
    out = {
        "n_breaths": len(test),
        "duration_s": t[-1] - t[0],
        "median_step_s": float(np.median(np.diff(t))) if len(t) > 1 else np.nan,
        "starts_standing": bool(speed[0] < 0.5),
        "standing_s": float(t[np.argmax(speed >= 0.5)] - t[0]) if (speed >= 0.5).any() else np.nan,
        "first_hr": hr[0],
        "min_hr_first_60s": float(np.nanmin(hr[t <= t[0] + 60])),
        "peak_speed": float(speed.max()),
        "effort_end_s": end,
    }
    if end is None:
        return out
    # The effort starts when the speed first goes above the warm-up walk.
    effort_start = float(t[np.argmax(speed > RECOVERY_SPEED + 0.05)])
    after = t > end
    before = t <= end
    peak_i = int(np.nanargmax(np.where(before, hr, -np.inf)))
    out.update(
        effort_start_s=effort_start,
        warmup_s=effort_start - t[0],
        effort_s=end - effort_start,
        recovery_s=float(t[after][-1] - end) if after.any() else 0.0,
        recovery_speed=float(np.median(speed[after])) if after.any() else np.nan,
        recovery_speed_changes=int((np.abs(np.diff(speed[after])) > 0.05).sum()) if after.sum() > 1 else 0,
        peak_hr=float(hr[peak_i]),
        peak_hr_before_end_s=float(end - t[peak_i]),
        max_hr_overall=float(np.nanmax(hr)),
        max_hr_overall_after_end_s=float(t[int(np.nanargmax(hr))] - end),
    )
    return out


def vo2_rolling(test: pd.DataFrame, window_s: float) -> pd.Series:
    """VO2 averaged over the last `window_s` seconds at each breath (time-based, because
    breaths aren't evenly spaced). Only full windows count, so the first readings can't
    give a high value from one or two breaths."""
    v = test.set_index(pd.to_timedelta(test["time"], unit="s"))["vo2"]
    avg = v.rolling(f"{window_s}s").mean()
    full = test["time"].to_numpy() - test["time"].iloc[0] >= window_s
    return avg.where(full).set_axis(test.index)


def vo2_max(test: pd.DataFrame, weight_kg: float, window_s: float = VO2MAX_WINDOW_S) -> float | None:
    """VO2 max in mL/kg/min: the highest `window_s`-second average of VO2 up to the end of the
    effort, divided by body weight. None if VO2 wasn't recorded."""
    end = effort_end(test)
    if end is None or test["vo2"].isna().all():
        return None
    effort = test[test["time"] <= end]
    best = vo2_rolling(effort, window_s).max()
    return float(best / weight_kg) if np.isfinite(best) else None
