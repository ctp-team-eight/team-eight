"""The fitness model and percentile tables, read from two small JSON files with plain Python.

The model is trained offline (analysis/pipeline/build_model.py) on the treadmill exercise tests
from PhysioNet (Mongin et al., 2021, https://doi.org/10.13026/7ezk-j442). The backend only
needs the numbers it produced: no NumPy or scikit-learn at runtime. The format of both files is
in analysis/README.md ("Model files").

Nothing here touches the database, so the seed script and the tests can use it directly.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
MODEL_PATH = DATA / "fitness_model.json"
NORMS_PATH = DATA / "fitness_norms.json"
FORMAT_VERSION = 1
MODEL_NAMES = ("with_recovery", "non_exercise")
SEXES = ("female", "male")


class ModelFileError(ValueError):
    """A model or norms file doesn't follow the format in analysis/README.md."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ModelFileError(message)


# ---- checking the files


def check_model(model: dict) -> dict:
    """Raise ModelFileError if the model file breaks the format, so a bad file fails loudly at
    startup instead of giving wrong estimates."""
    _require(model.get("format_version") == FORMAT_VERSION, "fitness model: format_version must be 1")
    for key in ("target", "dataset", "trained_on", "features", "models"):
        _require(key in model, f"fitness model: missing '{key}'")
    for name in MODEL_NAMES:
        _require(name in model["models"], f"fitness model: missing models.{name}")
        m = model["models"][name]
        where = f"fitness model: models.{name}"
        _require(m.get("kind") == "linear", f"{where}.kind must be 'linear' (the only kind the backend can run)")
        features = m.get("features")
        _require(isinstance(features, list) and features, f"{where}.features must be a non-empty list")
        for f in features:
            _require(f in model["features"], f"{where}: feature '{f}' isn't described in 'features'")
        for part in ("center", "scale", "coefficients", "training_range"):
            _require(set(m.get(part, {})) == set(features), f"{where}.{part} must have one entry per feature")
        _require(all(m["scale"][f] > 0 for f in features), f"{where}.scale must be positive")
        _require(all(len(m["training_range"][f]) == 2 and m["training_range"][f][0] <= m["training_range"][f][1]
                     for f in features), f"{where}.training_range must be [low, high] pairs")
        _require(isinstance(m.get("intercept"), (int, float)), f"{where}.intercept must be a number")
        _check_interval(m.get("interval", {}), f"{where}.interval", needs_level=True)
        for sex, interval in m.get("interval_by_sex", {}).items():
            _require(sex in SEXES, f"{where}.interval_by_sex: unknown sex '{sex}'")
            _check_interval(interval, f"{where}.interval_by_sex.{sex}", needs_level=False)
        for metric in ("mae", "rmse", "r2"):
            _require(metric in m.get("cv", {}), f"{where}.cv.{metric} is missing")
    return model


def _check_interval(interval: dict, where: str, needs_level: bool) -> None:
    _require(isinstance(interval.get("lower"), (int, float)) and isinstance(interval.get("upper"), (int, float))
             and interval["lower"] <= 0 <= interval["upper"],
             f"{where} needs lower <= 0 <= upper (offsets from the estimate)")
    if needs_level:
        _require(0 < interval.get("level", 0) < 1, f"{where}.level must be between 0 and 1, such as 0.8")


def check_norms(norms: dict) -> dict:
    _require(norms.get("format_version") == FORMAT_VERSION, "fitness norms: format_version must be 1")
    for key in ("dataset", "min_people", "percentiles", "age_bands", "metrics"):
        _require(key in norms, f"fitness norms: missing '{key}'")
    p = norms["percentiles"]
    _require(len(p) >= 2 and all(0 < a < b < 100 for a, b in zip(p, p[1:])),
             "fitness norms: percentiles must increase, strictly between 0 and 100")
    labels = [b["label"] for b in norms["age_bands"]]
    _require(len(set(labels)) == len(labels), "fitness norms: age band labels must be unique")
    for metric in ("vo2max", "hrr60"):
        _require(metric in norms["metrics"], f"fitness norms: missing metrics.{metric}")
        for g in norms["metrics"][metric]["groups"]:
            where = f"fitness norms: {metric} {g.get('sex')} {g.get('age_band')}"
            _require(g.get("sex") in SEXES and g.get("age_band") in labels, f"{where}: unknown sex or age band")
            _require(isinstance(g.get("n_people"), int), f"{where}: n_people must be a whole number")
            values = g.get("values")
            if g["n_people"] < norms["min_people"]:
                _require(values is None, f"{where}: fewer than min_people, so values must be null")
            if values is not None:
                _require(len(values) == len(p) and all(a <= b for a, b in zip(values, values[1:])),
                         f"{where}: values must be one per percentile, never decreasing")
    return norms


@lru_cache(maxsize=None)
def load_model(path: Path = MODEL_PATH) -> dict:
    """Read and check the model file once (it doesn't change while the server runs)."""
    return check_model(json.loads(Path(path).read_text(encoding="utf-8")))


@lru_cache(maxsize=None)
def load_norms(path: Path = NORMS_PATH) -> dict:
    return check_norms(json.loads(Path(path).read_text(encoding="utf-8")))


# ---- estimating VO2 max


def estimate(model: dict, name: str, values: dict, sex: str) -> dict:
    """VO2 max from one of the linear models, with its range.

    Each feature is clamped to the range seen in training first: a linear model extended past
    its data can give absurd numbers, so a value outside it is treated as the nearest value the
    model knows, and the response lists it in outside_training_range.

    estimate = intercept + sum(coefficient * (value - center) / scale)
    range    = estimate + lower ... estimate + upper (cross-validated, per sex if available)
    """
    m = model["models"][name]
    total, outside = m["intercept"], []
    for f in m["features"]:
        low, high = m["training_range"][f]
        x = values[f]
        if x < low or x > high:
            outside.append(f)
            x = min(max(x, low), high)
        total += m["coefficients"][f] * (x - m["center"][f]) / m["scale"][f]
    interval = {**m["interval"], **m.get("interval_by_sex", {}).get(sex, {})}
    return {
        "estimate": round(total, 1),
        "low": round(total + interval["lower"], 1),
        "high": round(total + interval["upper"], 1),
        "level": m["interval"]["level"],
        "outside_training_range": outside,
    }


# ---- percentiles


def age_band(norms: dict, age: float) -> dict | None:
    """The band [min, max) the age falls in; max null means no upper limit."""
    for band in norms["age_bands"]:
        if age >= band["min"] and (band["max"] is None or age < band["max"]):
            return band
    return None


def percentile(norms: dict, metric: str, sex: str, age: float, value: float) -> dict:
    """Where `value` stands among people of the same sex and age band in the dataset.

    Interpolates linearly between the stored percentiles. Below the lowest one the answer is
    "below the 5th" (bound "below"), above the highest "above the 95th": the table says
    nothing finer out there."""
    band = age_band(norms, age)
    base = {"metric": metric, "value": round(value, 1), "unit": norms["metrics"][metric]["unit"],
            "sex": sex, "age_band": band["label"] if band else None,
            "n_people": None, "percentile": None, "bound": None}
    if band is None:
        return {**base, "status": "no_age_band"}
    group = next((g for g in norms["metrics"][metric]["groups"]
                  if g["sex"] == sex and g["age_band"] == band["label"]), None)
    if group is None:
        return {**base, "status": "no_age_band"}
    base["n_people"] = group["n_people"]
    if group["values"] is None:
        return {**base, "status": "too_few_people"}
    ps, qs = norms["percentiles"], group["values"]
    if value < qs[0]:
        return {**base, "status": "ok", "percentile": ps[0], "bound": "below"}
    if value > qs[-1]:
        return {**base, "status": "ok", "percentile": ps[-1], "bound": "above"}
    for (p0, q0), (p1, q1) in zip(zip(ps, qs), zip(ps[1:], qs[1:])):
        if q0 <= value <= q1:
            share = 0.5 if q1 == q0 else (value - q0) / (q1 - q0)
            return {**base, "status": "ok", "percentile": round(p0 + share * (p1 - p0))}
    return {**base, "status": "ok", "percentile": ps[-1]}  # not reached: kept for safety


# ---- the trend over sessions

# Two-sided 95% critical values of Student's t, by degrees of freedom (n - 2 for a line). From
# any t table; beyond 30 the normal value is close enough.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
        10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110,
        18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
        26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def t95(df: int) -> float:
    return _T95.get(df, 1.96)


def linear_trend(days: list[float], values: list[float]) -> dict | None:
    """Least-squares line through (day, value), with a 95% confidence interval for the slope.
    None with fewer than 3 points or all on the same day."""
    n = len(days)
    if n < 3:
        return None
    mx, my = sum(days) / n, sum(values) / n
    sxx = sum((x - mx) ** 2 for x in days)
    if sxx == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(days, values)) / sxx
    intercept = my - slope * mx
    residuals = [y - (intercept + slope * x) for x, y in zip(days, values)]
    se = math.sqrt(sum(r * r for r in residuals) / (n - 2) / sxx) if n > 2 else math.inf
    half = t95(n - 2) * se
    return {"slope": slope, "intercept": intercept, "slope_low": slope - half, "slope_high": slope + half}
