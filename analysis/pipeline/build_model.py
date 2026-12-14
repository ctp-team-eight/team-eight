"""Trains and evaluates the VO2 max model, then writes the two files the backend reads.

    analysis/.venv/bin/python analysis/pipeline/build_model.py                 # everything
    analysis/.venv/bin/python analysis/pipeline/build_model.py --skip-notebook # files only (faster)

From the raw data to:
- backend/app/data/fitness_model.json   the two linear models (with and without the recovery)
- backend/app/data/fitness_norms.json   percentile tables of VO2 max and HRR60 by sex and age
- analysis/results/treadmill/model_metrics.json   the cross-validated numbers (summaries only)
- notebooks/02_model.ipynb rerun, with its charts in results/treadmill/

Everything is seeded (SEED), so running it twice gives the same files.

Dataset: Mongin D, García Romero J, Alvero Cruz JR. Treadmill Maximal Exercise Tests from the
Exercise Physiology and Human Performance Lab of the University of Malaga (version 1.0.1).
PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442. The files written here are derived data,
CC BY-NC-SA 4.0. None of them has a row per person or per test (see analysis/README.md).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GridSearchCV, GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))

import features as feat  # noqa: E402
import treadmill as tm  # noqa: E402

SEED = 8
N_FOLDS = 5
LEVEL = 0.8  # the prediction interval: 80% of true values should fall inside it
# Repeated cross-validation for the key comparison (with vs without the recovery): the same
# 5-fold split with 20 different shuffles, so the answer doesn't hang on one lucky split.
REPEAT_SEEDS = tuple(range(SEED, SEED + 20))
BOOTSTRAP = 2000

NON_EXERCISE = ["age", "sex_female", "bmi"]
RECOVERY = ["hrr60", "tau"]
WITH_RECOVERY = NON_EXERCISE + RECOVERY
RIDGE_ALPHAS = np.logspace(-2, 3, 11)
RF_GRID = {"model__min_samples_leaf": [5, 10, 20, 40], "model__max_features": [1.0, 0.6]}
# Values outside the 1st-99th percentiles of the training data are clamped to them: a linear
# model's slope comes from where the data is, and the outer 1% at each end is about 8 tests.
RANGE_PERCENTILES = (1.0, 99.0)

# The percentile tables.
PERCENTILES = [5, 10, 25, 50, 75, 90, 95]
AGE_BANDS = [("under 18", 10, 18), ("18-29", 18, 30), ("30-39", 30, 40), ("40+", 40, None)]
MIN_PEOPLE = 30
SEXES = ("female", "male")

ROOT = tm.ANALYSIS.parent
MODEL_JSON = ROOT / "backend" / "app" / "data" / "fitness_model.json"
NORMS_JSON = ROOT / "backend" / "app" / "data" / "fitness_norms.json"
RESULTS = tm.RESULTS / "treadmill"
METRICS_JSON = RESULTS / "model_metrics.json"

DATASET = {
    "title": ("Treadmill Maximal Exercise Tests from the Exercise Physiology and Human Performance "
              "Lab of the University of Malaga"),
    "version": tm.DATASET_VERSION,
    "doi": "https://doi.org/10.13026/7ezk-j442",
    "citation": tm.DATASET_CITATION,
    "license": "CC BY-NC-SA 4.0",
    "license_note": ("Derived data, CC BY-NC-SA 4.0 (https://creativecommons.org/licenses/by-nc-sa/4.0/): "
                     "computed from the dataset above. Non-commercial use only, with this citation."),
}
FEATURE_INFO = {
    "age": {"unit": "years", "description": "Age on the day of the test"},
    "sex_female": {"unit": None, "description": "1 for female, 0 for male, as recorded in the dataset"},
    "bmi": {"unit": "kg/m²", "description": "Weight / height², from the profile"},
    "hrr60": {"unit": "bpm", "description": ("Measured drop in the first 60 s (engine hrr_observed); the curve "
                                             "value (engine hrr) when no reading is near 60 s")},
    "tau": {"unit": "s", "description": "Recovery time constant from the engine's curve fit"},
}


# ---- the training table


def model_table(features: pd.DataFrame) -> pd.DataFrame:
    """The rows to train on (features.usable_for_model) and the columns the models use.
    HRR60 is the measured value, or the curve value when none was measured (1 test)."""
    t = features[feat.usable_for_model(features)].copy()
    t["hrr60"] = t["hrr_observed"].fillna(t["hrr"])
    t["sex_female"] = (t["sex"] == "female").astype(float)
    return t[["participant", "sex", *WITH_RECOVERY, "vo2max"]]


def age_band(age: float) -> str | None:
    for label, low, high in AGE_BANDS:
        if age >= low and (high is None or age < high):
            return label
    return None


# ---- the models


class Clamp(BaseEstimator, TransformerMixin):
    """Clips each column to its 1st-99th percentile in the training data, exactly as the
    backend clamps a value to training_range. Being part of the pipeline, the cross-validation
    measures the model the backend runs, clamping included."""

    def __init__(self, percentiles: tuple[float, float] = RANGE_PERCENTILES):
        self.percentiles = percentiles

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.low_, self.high_ = np.percentile(X, self.percentiles, axis=0)
        return self

    def transform(self, X):
        return np.clip(np.asarray(X, dtype=float), self.low_, self.high_)


def linear(alpha: float = 0.0) -> Pipeline:
    """Clamp, standardize, then linear regression (alpha 0) or ridge."""
    model = LinearRegression() if alpha == 0 else Ridge(alpha=alpha)
    return Pipeline([("clamp", Clamp()), ("scale", StandardScaler()), ("model", model)])


@dataclass(frozen=True)
class Candidate:
    label: str
    features: list[str]
    make: Callable[[], BaseEstimator]
    grid: dict | None = None  # tuned with an inner GroupKFold inside each training fold


CANDIDATES = {
    "mean": Candidate("Mean of the training data", NON_EXERCISE, DummyRegressor),
    "ols_non_exercise": Candidate("Age, sex, BMI (linear)", NON_EXERCISE, linear),
    "non_exercise": Candidate("Age, sex, BMI (ridge)", NON_EXERCISE, lambda: linear(1.0),
                              {"model__alpha": RIDGE_ALPHAS}),
    "ols_hrr60": Candidate("+ HRR60 (linear)", NON_EXERCISE + ["hrr60"], linear),
    "ols_with_recovery": Candidate("+ HRR60 and τ (linear)", WITH_RECOVERY, linear),
    "with_recovery": Candidate("+ HRR60 and τ (ridge)", WITH_RECOVERY, lambda: linear(1.0),
                               {"model__alpha": RIDGE_ALPHAS}),
    "random_forest": Candidate(
        "+ HRR60 and τ (random forest)", WITH_RECOVERY,
        lambda: Pipeline([("model", RandomForestRegressor(n_estimators=300, random_state=SEED, n_jobs=-1))]),
        RF_GRID),
}
SHIPPED = ("with_recovery", "non_exercise")


def splitter(seed: int = SEED) -> GroupKFold:
    """5 folds by participant: nobody is ever in both the training and the test part."""
    return GroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=seed)


def fit(candidate: Candidate, X: pd.DataFrame, y: np.ndarray, groups: np.ndarray, seed: int = SEED):
    """Fit one candidate. With a grid, the setting is chosen by an inner grouped CV on the
    data given (so, inside an outer fold, on that fold's training part only)."""
    if candidate.grid is None:
        return candidate.make().fit(X, y)
    search = GridSearchCV(candidate.make(), candidate.grid, cv=splitter(seed),
                          scoring="neg_mean_squared_error")
    return search.fit(X, y, groups=groups).best_estimator_


def metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    return {"mae": mean_absolute_error(y, pred), "rmse": float(np.sqrt(mean_squared_error(y, pred))),
            "r2": r2_score(y, pred)}


def interval_offsets(residuals: np.ndarray, level: float = LEVEL) -> tuple[float, float]:
    """The (lower, upper) offsets from the estimate that hold `level` of the residuals
    (true - predicted): their 10th and 90th percentiles for an 80% interval."""
    tail = (1 - level) / 2
    return float(np.quantile(residuals, tail)), float(np.quantile(residuals, 1 - tail))


def inner_residuals(candidate: Candidate, X: pd.DataFrame, y: np.ndarray, groups: np.ndarray,
                    seed: int = SEED) -> np.ndarray:
    """Cross-validated residuals within the data given: each row predicted by a model that
    never saw that person."""
    out = np.empty(len(y))
    for tr, te in splitter(seed).split(X, y, groups):
        m = fit(candidate, X.iloc[tr], y[tr], groups[tr], seed)
        out[te] = y[te] - m.predict(X.iloc[te])
    return out


def cross_validate(table: pd.DataFrame, names=tuple(CANDIDATES), seed: int = SEED,
                   intervals: bool = True, importance: bool = True) -> dict:
    """The outer 5-fold grouped CV for every candidate.

    Returns per-fold metrics, the out-of-fold predictions (kept in memory, never saved: they
    are per test), and for the shipped models the honest interval check: in each outer fold,
    the interval offsets come from residuals inside its training part only, then are tested on
    the held-out people."""
    y, groups = table["vo2max"].to_numpy(), table["participant"].to_numpy()
    folds, oof = [], pd.DataFrame(index=table.index)
    coverage, perm = [], []
    for k, (tr, te) in enumerate(splitter(seed).split(table, y, groups)):
        for name in names:
            c = CANDIDATES[name]
            X = table[c.features]
            m = fit(c, X.iloc[tr], y[tr], groups[tr], seed)
            pred = m.predict(X.iloc[te])
            oof.loc[table.index[te], name] = pred
            folds.append({"model": name, "fold": k, **metrics(y[te], pred)})
            if intervals and name in SHIPPED:
                res = inner_residuals(c, X.iloc[tr], y[tr], groups[tr], seed)
                sex_tr, sex_te = table["sex"].to_numpy()[tr], table["sex"].to_numpy()[te]
                shared = interval_offsets(res)
                by_sex = {s: interval_offsets(res[sex_tr == s]) for s in SEXES}
                for s in SEXES:
                    held = sex_te == s
                    r = y[te][held] - pred[held]
                    coverage.append({"model": name, "fold": k, "sex": s, "n": int(held.sum()),
                                     "covered_shared": int(((r >= shared[0]) & (r <= shared[1])).sum()),
                                     "covered_by_sex": int(((r >= by_sex[s][0]) & (r <= by_sex[s][1])).sum()),
                                     "width_shared": shared[1] - shared[0],
                                     "width_by_sex": by_sex[s][1] - by_sex[s][0]})
            if importance and name in ("with_recovery", "random_forest"):
                p = permutation_importance(m, X.iloc[te], y[te], scoring="neg_mean_absolute_error",
                                           n_repeats=20, random_state=seed)
                for f, v in zip(c.features, p.importances_mean):
                    perm.append({"model": name, "fold": k, "feature": f, "mae_increase": v})
    return {"folds": pd.DataFrame(folds), "oof": oof, "coverage": pd.DataFrame(coverage),
            "permutation": pd.DataFrame(perm)}


def summarize_folds(folds: pd.DataFrame) -> pd.DataFrame:
    """Mean and SD across folds of MAE, RMSE and R², per model, in CANDIDATES order."""
    s = folds.groupby("model")[["mae", "rmse", "r2"]].agg(["mean", "std"])
    return s.loc[[n for n in CANDIDATES if n in s.index]]


def coverage_summary(coverage: pd.DataFrame, model: str, by_sex: bool) -> dict:
    """Held-out coverage of the interval: across folds (mean, SD) and by sex (pooled)."""
    col = "covered_by_sex" if by_sex else "covered_shared"
    c = coverage[coverage["model"] == model]
    per_fold = c.groupby("fold")[[col, "n"]].sum()
    rate = per_fold[col] / per_fold["n"]
    sexes = c.groupby("sex")[[col, "n"]].sum()
    return {"mean": float(rate.mean()), "sd": float(rate.std()),
            "pooled": float(c[col].sum() / c["n"].sum()),
            "by_sex": {s: float(sexes.loc[s, col] / sexes.loc[s, "n"]) for s in sexes.index}}


def needs_interval_by_sex(coverage: pd.DataFrame, model: str, tolerance: float = 0.05) -> bool:
    """Use a separate range per sex if one shared range misses the target level by more than
    `tolerance` for either sex on held-out data."""
    shared = coverage_summary(coverage, model, by_sex=False)["by_sex"]
    return any(abs(v - LEVEL) > tolerance for v in shared.values())


def errors_by_group(table: pd.DataFrame, oof: pd.DataFrame, names=SHIPPED) -> pd.DataFrame:
    """MAE and mean error (bias: + means the model guesses too high) by sex and age band, from
    the out-of-fold predictions. Groups only: no row per test leaves this function."""
    d = table[["participant", "sex", "age", "vo2max"]].copy()
    d["age_band"] = d["age"].map(age_band)
    rows = []
    for name in names:
        err = oof[name] - d["vo2max"]
        for keys, idx in [(("all", "all"), d.index), *[((s, "all"), d.index[d["sex"] == s]) for s in SEXES],
                          *[((s, b), d.index[(d["sex"] == s) & (d["age_band"] == b)])
                            for s in SEXES for b, _, _ in AGE_BANDS]]:
            e = err.loc[idx]
            rows.append({"model": name, "sex": keys[0], "age_band": keys[1], "n_tests": len(e),
                         "n_people": d.loc[idx, "participant"].nunique(),
                         "mae": e.abs().mean(), "bias": e.mean()})
    return pd.DataFrame(rows)


def repeated_comparison(table: pd.DataFrame, a: str = "non_exercise", b: str = "with_recovery",
                        seeds=REPEAT_SEEDS) -> pd.DataFrame:
    """MAE and R² of two models on the same folds, over many shuffles of the 5-fold split.
    Each row is one (seed, fold): b minus a, so a negative MAE difference means b is better."""
    rows = []
    for seed in seeds:
        f = cross_validate(table, (a, b), seed=seed, intervals=False, importance=False)["folds"]
        f = f.pivot(index="fold", columns="model")
        for k in f.index:
            rows.append({"seed": seed, "fold": k, "mae_diff": f.loc[k, ("mae", b)] - f.loc[k, ("mae", a)],
                         "r2_diff": f.loc[k, ("r2", b)] - f.loc[k, ("r2", a)]})
    return pd.DataFrame(rows)


def bootstrap_difference(table: pd.DataFrame, oof: pd.DataFrame, a: str = "non_exercise",
                         b: str = "with_recovery", n: int = BOOTSTRAP, seed: int = SEED) -> dict:
    """95% interval of (MAE of b - MAE of a) on the out-of-fold predictions, resampling people
    (not tests), so repeat tests of one person stay together."""
    y = table["vo2max"]
    diff = ((oof[b] - y).abs() - (oof[a] - y).abs()).groupby(table["participant"]).agg(["sum", "count"])
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(diff), size=(n, len(diff)))
    sums, counts = diff["sum"].to_numpy()[pick].sum(1), diff["count"].to_numpy()[pick].sum(1)
    boot = sums / counts
    return {"mae_diff": float(diff["sum"].sum() / diff["count"].sum()),
            "low": float(np.quantile(boot, 0.025)), "high": float(np.quantile(boot, 0.975))}


# ---- the final models and the model file


def final_fit(table: pd.DataFrame, name: str) -> Pipeline:
    c = CANDIDATES[name]
    return fit(c, table[c.features], table["vo2max"].to_numpy(), table["participant"].to_numpy())


def export_linear(pipe: Pipeline, features: list[str]) -> dict:
    """The numbers the backend needs from a Clamp + StandardScaler + linear pipeline:
    estimate = intercept + Σ coef · (clamp(x) − center) / scale."""
    clamp, scaler, model = pipe.named_steps["clamp"], pipe.named_steps["scale"], pipe.named_steps["model"]
    return {
        "features": list(features),
        "center": {f: round(float(v), 6) for f, v in zip(features, scaler.mean_)},
        "scale": {f: round(float(v), 6) for f, v in zip(features, scaler.scale_)},
        "intercept": round(float(model.intercept_), 6),
        "coefficients": {f: round(float(v), 6) for f, v in zip(features, model.coef_)},
        "training_range": {f: [round(float(lo), 3), round(float(hi), 3)]
                           for f, lo, hi in zip(features, clamp.low_, clamp.high_)},
    }


def predict_with_file(entry: dict, values: pd.DataFrame) -> np.ndarray:
    """The estimate exactly as the backend computes it from a model entry of the JSON file
    (clamp to training_range, then the linear formula). Used to check the export and for the
    domain-shift what-ifs."""
    total = np.full(len(values), entry["intercept"], dtype=float)
    for f in entry["features"]:
        low, high = entry["training_range"][f]
        x = values[f].to_numpy(dtype=float).clip(low, high)
        total += entry["coefficients"][f] * (x - entry["center"][f]) / entry["scale"][f]
    return total


def hrr60_from_curve(amplitude: float | np.ndarray, tau: float | np.ndarray) -> float | np.ndarray:
    """The drop in the first 60 s of the engine's curve, HR(t) = rest + A·exp(−t/τ)."""
    return amplitude * (1 - np.exp(-60 / np.asarray(tau, dtype=float)))


def model_entry(table: pd.DataFrame, name: str, cv: dict, description: str) -> dict:
    c = CANDIDATES[name]
    pipe = final_fit(table, name)
    y = table["vo2max"].to_numpy()
    residuals = y - cv["oof"][name].to_numpy()
    lower, upper = interval_offsets(residuals)
    by_sex = needs_interval_by_sex(cv["coverage"], name)
    s = summarize_folds(cv["folds"]).loc[name]
    cover = coverage_summary(cv["coverage"], name, by_sex)
    entry = {
        "kind": "linear",
        "description": description,
        **export_linear(pipe, c.features),
        "alpha": float(pipe.named_steps["model"].alpha),
        "interval": {"level": LEVEL, "lower": round(lower, 2), "upper": round(upper, 2),
                     "method": ("Cross-validated residual quantiles (10th and 90th percentiles of the "
                                "out-of-fold errors, grouped 5-fold CV)")},
    }
    if by_sex:
        sex = table["sex"].to_numpy()
        entry["interval_by_sex"] = {}
        for x in SEXES:
            lo, hi = interval_offsets(residuals[sex == x])
            entry["interval_by_sex"][x] = {"lower": round(lo, 2), "upper": round(hi, 2)}
    entry["cv"] = {
        "folds": N_FOLDS, "grouped_by": "participant", "n_tests": len(table), "seed": SEED,
        **{m: {"mean": round(float(s[(m, "mean")]), 3), "sd": round(float(s[(m, "std")]), 3)}
           for m in ("mae", "rmse", "r2")},
        "interval_coverage": {"mean": round(cover["mean"], 3), "sd": round(cover["sd"], 3),
                              "by_sex": {k: round(v, 3) for k, v in cover["by_sex"].items()},
                              "how": ("Held-out people: in each fold the range comes from the "
                                      "training part only, then is checked on the test part")},
    }
    return entry


def build_model_file(table: pd.DataFrame, cv: dict, today: str) -> dict:
    return {
        "format_version": 1,
        "placeholder": False,
        "target": {"name": "vo2max", "unit": "mL/kg/min",
                   "definition": "Highest 30-second average of VO2 during the effort, divided by body weight"},
        "dataset": {**DATASET, "n_tests": int(len(table)), "n_people": int(table["participant"].nunique())},
        "trained_on": today,
        "random_seed": SEED,
        "features": FEATURE_INFO,
        "models": {
            "with_recovery": model_entry(
                table, "with_recovery", cv,
                "Ridge regression on age, sex, BMI, HRR60 and tau, trained on maximal treadmill tests"),
            "non_exercise": model_entry(
                table, "non_exercise", cv,
                "Ridge regression on age, sex and BMI only, trained on maximal treadmill tests"),
        },
        "notes": ("Values outside training_range (1st to 99th percentile of the training data) are "
                  "clamped. Trained on maximal treadmill tests with a walking recovery; a home test "
                  "of squats is a different, much smaller effort (see analysis/README.md, model card). "
                  "An estimate for education, not a diagnosis."),
    }


# ---- the norms


def nth_test(test: str) -> int:
    """'245_3' -> 3: the person's third test."""
    return int(str(test).rsplit("_", 1)[1])


def first_per_person(rows: pd.DataFrame) -> pd.DataFrame:
    """Each person's first test among the rows given, so nobody counts twice."""
    order = rows.assign(_n=[nth_test(t) for t in rows.index]).sort_values(["participant", "_n"])
    return order.groupby("participant").head(1).drop(columns="_n")


def norm_people(features: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """One value per person for each metric: VO2 max from every test that has it; HRR60 from
    the tests where the engine gave a result measured from the right peak."""
    has_hrr = (features["status"] == "ok") & features["peak_matches_end"].fillna(False).astype(bool)
    hrr = features[has_hrr].assign(value=lambda d: d["hrr_observed"].fillna(d["hrr"]))
    vo2 = features[features["vo2max"].notna()].assign(value=lambda d: d["vo2max"])
    out = {}
    for metric, rows in (("vo2max", vo2), ("hrr60", hrr)):
        p = first_per_person(rows)[["participant", "sex", "age", "value"]]
        out[metric] = p.assign(age_band=p["age"].map(age_band))
    return out


def norm_groups(people: pd.DataFrame, min_people: int = MIN_PEOPLE) -> list[dict]:
    groups = []
    for sex in SEXES:
        for label, _, _ in AGE_BANDS:
            v = people.loc[(people["sex"] == sex) & (people["age_band"] == label), "value"]
            values = None
            if len(v) >= min_people:
                values = [round(float(q), 1) for q in np.percentile(v, PERCENTILES)]
            groups.append({"sex": sex, "age_band": label, "n_people": int(len(v)), "values": values})
    return groups


def percentile_wobble(values: np.ndarray, n: int, q: float = 10, reps: int = 2000, seed: int = SEED) -> float:
    """How much the q-th percentile of `n` people drawn from `values` moves: the SD over
    bootstrap draws. Used to justify min_people."""
    rng = np.random.default_rng(seed)
    draws = rng.choice(values, size=(reps, n), replace=True)
    return float(np.percentile(draws, q, axis=1).std())


def build_norms_file(features: pd.DataFrame, today: str) -> dict:
    people = norm_people(features)
    ref = people["vo2max"]
    big = ref[(ref["sex"] == "male") & (ref["age_band"] == "18-29")]["value"].to_numpy()
    w_min, w_10, w_all = (percentile_wobble(big, MIN_PEOPLE), percentile_wobble(big, 10),
                          percentile_wobble(big, len(big)))
    reason = (f"With {MIN_PEOPLE} people the 10th percentile of VO2 max moves by about ±{w_min:.1f} mL/kg/min "
              f"(bootstrap SD, men 18-29), against ±{w_all:.1f} with all {len(big)} men 18-29 and "
              f"±{w_10:.1f} with 10 people. Below {MIN_PEOPLE}, the 5th and 95th percentiles are "
              "little more than the lowest and highest person, so the app says \"too few people\" instead.")
    caveat_hrr = ("Measured after a maximal treadmill run with a walking recovery. A home session of squats "
                  "is a much smaller effort, and its drop depends on how hard you went: treat this "
                  "comparison as rough.")
    return {
        "format_version": 1,
        "placeholder": False,
        "dataset": DATASET,
        "built_on": today,
        "counting": ("One test per person (their first test that has the metric), so nobody counts twice. "
                     "Age is the age at that test."),
        "min_people": MIN_PEOPLE,
        "min_people_reason": reason,
        "percentiles": PERCENTILES,
        "age_bands": [{"label": label, "min": low, "max": high} for label, low, high in AGE_BANDS],
        "metrics": {
            "vo2max": {
                "unit": "mL/kg/min",
                "description": "VO2 max: highest 30-second average of VO2 during the effort, per kg",
                "caveat": ("Compared with people who did a maximal treadmill test at a sports medicine lab, "
                           "mostly athletes. Not general population norms."),
                "n_people": int(len(people["vo2max"])),
                "groups": norm_groups(people["vo2max"]),
            },
            "hrr60": {
                "unit": "bpm",
                "description": ("Measured drop in heart rate in the first 60 s after the effort (the curve "
                                "value when no reading is near 60 s)"),
                "caveat": caveat_hrr,
                "n_people": int(len(people["hrr60"])),
                "groups": norm_groups(people["hrr60"]),
            },
        },
    }


# ---- everything


def evaluate(features: pd.DataFrame | None = None, repeats: bool = True) -> dict:
    """Run the whole evaluation. The notebook calls this too, so its numbers are the file's."""
    if features is None:
        features = feat.build_features()
    table = model_table(features)
    cv = cross_validate(table)
    out = {"features": features, "table": table, "cv": cv,
           "summary": summarize_folds(cv["folds"]),
           "groups": errors_by_group(table, cv["oof"]),
           "bootstrap": bootstrap_difference(table, cv["oof"])}
    if repeats:
        out["repeated"] = repeated_comparison(table)
    return out


def metrics_file(result: dict, model: dict) -> dict:
    """The numbers for the docs and the notebook, as summaries (no row per test or person)."""
    s = result["summary"]
    rep = result.get("repeated")
    perm = result["cv"]["permutation"].groupby(["model", "feature"])["mae_increase"].agg(["mean", "std"])
    out = {
        "note": "Derived data, CC BY-NC-SA 4.0. " + tm.DATASET_CITATION,
        "seed": SEED, "folds": N_FOLDS, "n_tests": model["dataset"]["n_tests"],
        "n_people": model["dataset"]["n_people"],
        "comparison": {name: {"label": CANDIDATES[name].label,
                              **{m: {"mean": round(float(s.loc[name, (m, "mean")]), 3),
                                     "sd": round(float(s.loc[name, (m, "std")]), 3)} for m in ("mae", "rmse", "r2")}}
                       for name in s.index},
        "recovery_gain": {
            "mae_diff_bootstrap_95": {k: round(v, 3) for k, v in result["bootstrap"].items()},
        },
        "errors_by_group": [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}
                            for r in result["groups"].to_dict("records")],
        "permutation_importance": {m: {f: {"mean": round(float(perm.loc[(m, f), "mean"]), 3),
                                           "sd": round(float(perm.loc[(m, f), "std"]), 3)}
                                       for f in perm.loc[m].index} for m in perm.index.levels[0]},
        "intervals": {name: model["models"][name]["cv"]["interval_coverage"] for name in SHIPPED},
    }
    if rep is not None:
        out["recovery_gain"]["repeated_cv"] = {
            "shuffles": len(REPEAT_SEEDS), "folds": len(rep),
            "mae_diff_mean": round(float(rep["mae_diff"].mean()), 3),
            "r2_diff_mean": round(float(rep["r2_diff"].mean()), 4),
            "share_of_folds_better": round(float((rep["mae_diff"] < 0).mean()), 3)}
    return out


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-notebook", action="store_true", help="don't rerun notebooks/02_model.ipynb")
    args = parser.parse_args(argv)

    today = date.today().isoformat()
    features = feat.build_features()
    tm.PROCESSED.mkdir(parents=True, exist_ok=True)
    features.to_csv(feat.FEATURES_CSV)  # stays out of git with the rest of data/
    result = evaluate(features)
    model = build_model_file(result["table"], result["cv"], today)
    norms = build_norms_file(features, today)
    write_json(MODEL_JSON, model)
    write_json(NORMS_JSON, norms)
    write_json(METRICS_JSON, metrics_file(result, model))

    s = result["summary"]
    print(f"Trained on {model['dataset']['n_tests']} tests from {model['dataset']['n_people']} people "
          f"(grouped {N_FOLDS}-fold CV, seed {SEED}):")
    for name in s.index:
        print(f"  {CANDIDATES[name].label:34s} MAE {s.loc[name, ('mae', 'mean')]:.2f} ± {s.loc[name, ('mae', 'std')]:.2f}"
              f"   R² {s.loc[name, ('r2', 'mean')]:.3f} ± {s.loc[name, ('r2', 'std')]:.3f}")
    for name in SHIPPED:
        cov = model["models"][name]["cv"]["interval_coverage"]
        print(f"  {name}: 80% range held the true value {cov['mean']:.1%} of the time on held-out people")
    print(f"Wrote {MODEL_JSON.relative_to(ROOT)}, {NORMS_JSON.relative_to(ROOT)}, {METRICS_JSON.relative_to(ROOT)}")

    if not args.skip_notebook:
        import run_notebooks
        run_notebooks.main(["02_model"])


if __name__ == "__main__":
    main()
