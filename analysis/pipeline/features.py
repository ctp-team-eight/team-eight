"""Builds the features table: one row per treadmill test, with the person's details, VO2 max,
how the test was built and everything the C++ engine measured in the recovery.

    python analysis/pipeline/features.py      # writes analysis/data/processed/features.csv

The table has a row per test of real people, so it stays out of git like the raw data.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import engine_features  # noqa: E402
import treadmill  # noqa: E402

FEATURES_CSV = treadmill.PROCESSED / "features.csv"


def build_features() -> pd.DataFrame:
    subjects = treadmill.load_subjects().set_index("test")
    measures = treadmill.load_measures()
    rows = []
    for test_id, test in measures.groupby("test", sort=True):
        weight = subjects.loc[test_id, "weight"]
        end = treadmill.effort_end(test)
        row = {"test": test_id, **treadmill.phases(test)}
        row["vo2max"] = treadmill.vo2_max(test, weight)
        row["vo2max_15s"] = treadmill.vo2_max(test, weight, window_s=15)
        if end is not None:
            row.update(engine_features.test_features(test, end))
        rows.append(row)
    features = pd.DataFrame(rows).set_index("test")
    columns = ["participant", "age", "sex", "weight", "height", "bmi", "temperature", "humidity"]
    return subjects[columns].join(features)


def usable_for_model(features: pd.DataFrame) -> pd.Series:
    """Tests whose recovery features can be trusted: the engine gave a result the live page
    would show, measured from the real end of the effort, and VO2 was recorded."""
    return ((features["status"] == "ok") & features["peak_matches_end"].fillna(False).astype(bool)
            & features["vo2max"].notna())


def main() -> None:
    features = build_features()
    treadmill.PROCESSED.mkdir(parents=True, exist_ok=True)
    features.to_csv(FEATURES_CSV)
    print(f"Wrote {FEATURES_CSV}: {len(features)} tests, "
          f"{int(usable_for_model(features).sum())} usable for the model")


if __name__ == "__main__":
    main()
