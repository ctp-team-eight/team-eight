"""Tests for pipeline/build_model.py.

They run on small synthetic tables, so they don't need the PhysioNet download, and they check
the export against the backend's own loader and formula (backend/app/services/fitness_model.py).

    analysis/.venv/bin/python -m pytest analysis/tests -q
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "analysis" / "pipeline"))

import build_model as bm  # noqa: E402


def _backend_fitness_model():
    """The backend's model loader, imported from its file (it only needs the standard library)."""
    path = ROOT / "backend" / "app" / "services" / "fitness_model.py"
    spec = importlib.util.spec_from_file_location("backend_fitness_model", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fm = _backend_fitness_model()


def synthetic_features(n_people: int = 220, seed: int = 0) -> pd.DataFrame:
    """A features table shaped like features.csv: some people have 2 tests, VO2 max depends on
    sex, BMI and HRR60, and a few rows must be filtered out by usable_for_model."""
    rng = np.random.default_rng(seed)
    rows = []
    for p in range(n_people):
        sex = "female" if rng.random() < 0.3 else "male"
        age0 = rng.uniform(12, 60)
        bmi = rng.normal(24, 3)
        for k in range(1, 3 if rng.random() < 0.2 else 2):
            hrr = rng.normal(33, 8)
            tau = float(np.exp(rng.normal(np.log(110), 0.4)))
            vo2 = 46 - 9 * (sex == "female") - 1.2 * (bmi - 24) + 0.3 * (hrr - 33) + rng.normal(0, 5)
            rows.append({"test": f"{p}_{k}", "participant": p, "sex": sex, "age": age0 + k - 1, "bmi": bmi,
                         "hrr_observed": hrr, "hrr": hrr + 3, "tau": tau, "vo2max": vo2,
                         "status": "ok", "peak_matches_end": True})
    f = pd.DataFrame(rows).set_index("test")
    f.iloc[0, f.columns.get_loc("status")] = "keep_still"  # not shown on the live page
    f.iloc[1, f.columns.get_loc("peak_matches_end")] = False  # measured from a fake peak
    f.iloc[2, f.columns.get_loc("vo2max")] = np.nan  # no VO2 recorded
    f.iloc[3, f.columns.get_loc("hrr_observed")] = np.nan  # no reading near 60 s: curve value
    return f


@pytest.fixture(scope="module")
def features():
    return synthetic_features()


@pytest.fixture(scope="module")
def table(features):
    return bm.model_table(features)


@pytest.fixture(scope="module")
def cv(table):
    return bm.cross_validate(table, names=bm.SHIPPED, importance=False)


@pytest.fixture(scope="module")
def model_file(table, cv):
    return bm.build_model_file(table, cv, "2026-12-14")


def test_model_table_keeps_usable_rows_and_fills_hrr60_with_the_curve_value(features, table):
    assert len(table) == len(features) - 3
    assert set(table.columns) == {"participant", "sex", *bm.WITH_RECOVERY, "vo2max"}
    row = features.iloc[3]
    assert table.loc[features.index[3], "hrr60"] == row["hrr"]
    assert set(table["sex_female"]) == {0.0, 1.0}


def test_folds_never_share_a_participant(table):
    groups = table["participant"].to_numpy()
    seen = []
    for tr, te in bm.splitter().split(table, groups=groups):
        assert not set(groups[tr]) & set(groups[te])
        seen.extend(te)
    assert sorted(seen) == list(range(len(table)))  # every test is held out exactly once


def test_clamp_clips_to_the_training_percentiles():
    X = np.arange(101, dtype=float).reshape(-1, 1)
    clamp = bm.Clamp().fit(X)
    assert (clamp.low_[0], clamp.high_[0]) == (1.0, 99.0)
    assert clamp.transform([[-50.0], [50.0], [500.0]]).ravel().tolist() == [1.0, 50.0, 99.0]


def test_interval_offsets_are_around_zero_and_hold_the_level():
    residuals = np.random.default_rng(1).normal(0, 5, 10_000)
    lower, upper = bm.interval_offsets(residuals)
    assert lower < 0 < upper
    assert np.mean((residuals >= lower) & (residuals <= upper)) == pytest.approx(bm.LEVEL, abs=0.01)


def test_cross_validation_reports_every_fold_and_an_honest_coverage(table, cv):
    assert set(cv["folds"]["model"]) == set(bm.SHIPPED) and len(cv["folds"]) == 2 * bm.N_FOLDS
    assert not cv["oof"][list(bm.SHIPPED)].isna().any().any()  # every test predicted once
    for name in bm.SHIPPED:
        c = bm.coverage_summary(cv["coverage"], name, by_sex=False)
        assert 0.65 < c["pooled"] < 0.95  # near 80% on held-out people
        assert set(c["by_sex"]) == set(bm.SEXES)


def test_recovery_features_help_when_vo2max_depends_on_them(table, cv):
    s = bm.summarize_folds(cv["folds"])
    assert s.loc["with_recovery", ("mae", "mean")] < s.loc["non_exercise", ("mae", "mean")]


def test_exported_model_follows_the_backend_format(model_file):
    assert fm.check_model(model_file) is model_file
    assert model_file["placeholder"] is False
    assert "CC BY-NC-SA 4.0" in model_file["dataset"]["license_note"]
    assert model_file["dataset"]["doi"] == "https://doi.org/10.13026/7ezk-j442"
    for name in bm.SHIPPED:
        m = model_file["models"][name]
        assert m["kind"] == "linear" and m["cv"]["grouped_by"] == "participant"
        assert m["interval"]["lower"] <= 0 <= m["interval"]["upper"]


def test_backend_formula_gives_the_trained_pipelines_predictions(table, model_file):
    """The JSON numbers, run through the backend's own estimate(), must reproduce what
    scikit-learn predicts, clamping included."""
    pipe = bm.final_fit(table, "with_recovery")
    probe = table[bm.WITH_RECOVERY].iloc[:20].copy()
    probe.iloc[0, probe.columns.get_loc("tau")] = 5.0  # far below the training range: clamped
    probe.iloc[1, probe.columns.get_loc("hrr60")] = 200.0  # far above it
    expected = pipe.predict(probe)
    entry = model_file["models"]["with_recovery"]
    np.testing.assert_allclose(bm.predict_with_file(entry, probe), expected, atol=1e-3)
    for (_, row), want in zip(probe.iterrows(), expected):
        sex = "female" if row["sex_female"] == 1 else "male"
        got = fm.estimate(model_file, "with_recovery", row.to_dict(), sex)
        assert got["estimate"] == pytest.approx(want, abs=0.06)  # the backend rounds to 0.1
    first = fm.estimate(model_file, "with_recovery", probe.iloc[0].to_dict(), "male")
    assert "tau" in first["outside_training_range"]


def test_first_per_person_counts_everyone_once():
    rows = pd.DataFrame({"participant": [7, 7, 9], "value": [1.0, 2.0, 3.0]}, index=["7_2", "7_10", "9_1"])
    first = bm.first_per_person(rows)
    assert first.index.tolist() == ["7_2", "9_1"]  # 7_2 comes before 7_10 (not alphabetical)


def test_norms_hide_small_groups_and_follow_the_backend_format(features):
    norms = bm.build_norms_file(features, "2026-12-14")
    assert fm.check_norms(norms) is norms
    groups = norms["metrics"]["vo2max"]["groups"]
    assert len(groups) == len(bm.SEXES) * len(bm.AGE_BANDS)  # every combination, even empty ones
    for g in groups:
        assert (g["values"] is None) == (g["n_people"] < bm.MIN_PEOPLE)
    n_people = features.loc[features["vo2max"].notna(), "participant"].nunique()
    assert sum(g["n_people"] for g in groups) == n_people  # nobody counted twice


def test_hrr60_from_curve():
    assert bm.hrr60_from_curve(60.0, 60.0) == pytest.approx(60 * (1 - np.exp(-1)))


# ---- the shipped files (no raw data needed: they're in git)


def test_shipped_files_are_the_trained_model_not_the_placeholder():
    model = fm.load_model(bm.MODEL_JSON)
    norms = fm.load_norms(bm.NORMS_JSON)
    assert model["placeholder"] is False and norms["placeholder"] is False
    assert model["dataset"]["n_tests"] > 800 and model["random_seed"] == bm.SEED
    for name in bm.SHIPPED:
        cv = model["models"][name]["cv"]
        assert 0.75 <= cv["interval_coverage"]["mean"] <= 0.85
    # The recovery features must at least not make it worse, or shipping them would be wrong.
    m = model["models"]
    assert m["with_recovery"]["cv"]["mae"]["mean"] <= m["non_exercise"]["cv"]["mae"]["mean"]
    assert norms["min_people"] >= 30


def test_metrics_file_has_only_summaries():
    metrics = json.loads(bm.METRICS_JSON.read_text())
    assert "CC BY-NC-SA 4.0" in metrics["note"]
    for g in metrics["errors_by_group"]:
        assert set(g) == {"model", "sex", "age_band", "n_tests", "n_people", "mae", "bias"}
