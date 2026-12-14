# Handoff: Part 3, the fitness model

> **Status: done.** The model, its evaluation and both JSON files are in place. See the model card in `analysis/README.md`, `notebooks/02_model.ipynb` and `pipeline/build_model.py`. This page is kept as the record of what was asked.

For Mubasshir. Parts 1 (exploring the data) and 2 (running our C++ engine on real recoveries) are done. Part 3 is yours: train and evaluate the model that estimates VO2 max, and export it as two small JSON files the backend already knows how to read. The backend, database and demo data were built against placeholder files, so once your files replace them, the app uses your model with no code changes.

**Please check in with Mark before your files go into the app** (metrics, chosen model, intervals: "CHECK-IN 3").

## 1. Set up (once)

From the repository root. You need Python 3.10+, CMake and a C++20 compiler (the engine is built from `engine/`).

```bash
cd analysis
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # pandas, scikit-learn, Jupyter, and our engine
cd ..
analysis/.venv/bin/python analysis/pipeline/download.py    # the dataset, 23 MB, into analysis/data/raw/
analysis/.venv/bin/python analysis/pipeline/features.py    # analysis/data/processed/features.csv, a few seconds
```

Read `analysis/README.md` → "The data and its terms of use" first. In short:
- Never commit anything under `analysis/data/` (git ignores it).
- Never commit a table with one row per person or test, or a plot of one person's recording. Tag such notebook cells `person-level`, and save notebooks with `analysis/.venv/bin/python analysis/pipeline/run_notebooks.py 02_model`, which runs them and strips those outputs.
- Mark derived files (charts, the two JSON files) "Derived data, CC BY-NC-SA 4.0" with the dataset citation.

## 2. What each file does

| File | What it does |
|---|---|
| `pipeline/download.py` | Downloads the dataset and checks its checksums |
| `pipeline/treadmill.py` | `load_subjects()`, `load_measures()`, `effort_end(test)`, `phases(test)`, `vo2_max(test, weight)`. Shared constants: paths, `DATASET_CITATION`, `DATASET_VERSION` |
| `pipeline/engine_features.py` | Runs the engine on one test, exactly as the live page does. `test_features(test, effort_end)` gives everything; `truncated_features(test, effort_end, seconds)` gives the engine's result using only the first N seconds of recovery (for the domain-shift check) |
| `pipeline/features.py` | `build_features()` builds the table; `usable_for_model(features)` is the row filter to train on; `FEATURES_CSV` is its path |
| `pipeline/run_notebooks.py` | Runs notebooks, removes person-level outputs |
| `notebooks/01_explore.ipynb`, `01b_engine_real_data.ipynb` | Parts 1 and 2, with explanations: read them first |
| `results/treadmill/` | Summary charts. Put yours here too, and add them to its README |

## 3. The features table

`analysis/data/processed/features.csv`: **one row per test** (992 rows), indexed by `test` (such as `245_3`).

| Columns | Meaning |
|---|---|
| `participant` | Person ID. **Group your cross-validation by this.** 116 people have 2 to 5 tests |
| `age`, `sex` (`female`/`male`), `weight` (kg), `height` (cm), `bmi` | From `subject-info.csv`, at the time of the test |
| `temperature`, `humidity` | The room (missing for 30 tests). Not available at home: don't use |
| `vo2max` | **The target**: highest 30 s average of VO2 during the effort, per kg (mL/kg/min). Missing for the 11 tests without VO2 |
| `vo2max_15s` | Same with a 15 s window (median 0.4 higher), for a sensitivity check |
| `peak_hr`, `peak_speed`, `effort_s`, `recovery_s`, `recovery_speed`, ... | How the test went (see `treadmill.phases`) |
| `status` | The engine's result: `ok` (shown on the live page), `keep_still`, `insufficient_data`, `no_peak`, `band_moved` |
| `peak_matches_end` | The engine's peak is 10 s before to 15 s after the real end of effort. False means it measured from a fake peak after an ECG dropout |
| `hrr_observed` | **Measured HRR60** (bpm): smoothed peak minus smoothed reading 60 s later |
| `hrr` | HRR60 from the fitted curve, about 3 bpm higher than measured on average |
| `tau`, `tau_se` | Recovery time constant (s) and its standard error |
| `rest`, `amplitude`, `r_squared`, `rmse`, `fit_points` | The rest of the fit. `rest` is the **walking** heart rate here, not a resting one: don't use it as a feature |
| `fastest_fall_5s` | The fastest 5 s fall as the band-moved rule measures it |
| `hrr60_reference` | Textbook HRR60 without the engine (fooled by ECG dropouts: don't use it as a feature) |
| `lead_*` | The same engine run, but given 3 minutes before the end, so it finds the peak by itself (Part 2 check only) |

**Rows to train on:** `features.usable_for_model(f)`, which keeps `status == "ok"` and `peak_matches_end` and a known `vo2max`. That's **847 tests from 746 people** (129 tests by women).

**The features we agreed on (Mark decided these), with the names the backend expects:**

| JSON name | From the table | On the live page |
|---|---|---|
| `age` | `age` | from the patient's birth date |
| `sex_female` | `sex == "female"` as 1/0 | the patient's sex |
| `bmi` | `bmi` | weight / height² from the profile |
| `hrr60` | `hrr_observed`, or `hrr` when `hrr_observed` is missing (1 usable test) | `hrr60_measured`, or `hrr60` before 60 s have passed |
| `tau` | `tau` | `tau_seconds` |

Not used, on purpose:
- **Resting heart rate.** The dataset has none (see 01_explore §4).
- **Peak heart rate.** It's near maximal in the dataset but nowhere near it after 25 squats.
- **`rest`.** It's the walking heart rate in this data.
- **Temperature and humidity.** Not measured at home.

## 4. What Parts 1 and 2 found (what matters for the model)

- **992 tests, 857 people**, 15% of tests by women. **Only 12 women aged 40+** once each person is counted once.
- **The people are athletes.** VO2 max median 47 mL/kg/min (women 40, men 49). It **barely falls with age** here (about −1 per decade for men, none for adult women), because the older people who came for a maximal test stayed fit. Say so when you explain the age coefficient.
- **No resting heart rate**, so the "non-exercise" model is age, sex and BMI only.
- **The engine on real data:** a result for 884 of 992 recoveries; 856 measured from the right peak. The band-moved rule fired twice (both real ECG artifacts) and never on a genuine recovery.
- **HRR60 correlates only r = 0.32 with VO2 max** (Pearson, the 847 usable tests; τ: r = −0.16; BMI: r = −0.36; age: r = −0.10). Expect the recovery features to add something, but modestly. Measuring how much is the key question of Part 3.
- **The domain shift is big.** τ in the dataset has a median of **106 s** (5–95%: 59–274 s), after an 11-minute maximal run with a **walking** recovery. After about 25 squats and **standing** still, recoveries are far faster: the live page's simulator uses **τ = 38 s**. The amplitude differs too: about 85 bpm here, much less after squats, and HRR60 grows with the amplitude. So HRR60 from squats will look "low" to a model trained on maximal tests. τ depends less on the amplitude, which is one reason to keep it.

## 5. What Part 3 must produce

### The analysis (`notebooks/02_model.ipynb`, charts in `results/treadmill/`)

1. **Models, from simple to complex:** (1) predict the mean; (2) non-exercise: age, sex, BMI; (3) the same plus HRR60 and τ; (4) a regularized linear model (ridge) and one nonlinear model (random forest or gradient boosting).
2. **Evaluation:** `GroupKFold` by `participant` (the same person never in both training and test folds), with a fixed seed. Report MAE, RMSE and R² for every model with the spread across folds. Answer: **do the engine's recovery features improve on the non-exercise model, and by how much?**
3. **Errors by sex and by age group**, honestly (women are 15%).
4. **Coefficients or feature importance**, explained in plain English.
5. **Prediction intervals** (for example 80%), from cross-validated residual quantiles or split conformal prediction. **Check their coverage** on held-out folds, overall and by sex. If women need a wider range, use `interval_by_sex`.
6. **Domain shift:**
   - How do the features and the prediction change when only the first 60 or 90 s of recovery are used (`engine_features.truncated_features`)?
   - Compare the feature distributions with Mark's real squat sessions. He'll export 3–5 from the `live_readings` table; run them through `medaid_engine.analyze_recovery` the same way.
   - Recommend how to present the estimate given the shift.
7. **Charts:** predicted vs actual, error by model, interval coverage, errors by sex and age, feature importance.

### `analysis/pipeline/build_model.py`

One command, fixed random seed, from raw data to the two JSON files:

```bash
analysis/.venv/bin/python analysis/pipeline/build_model.py
```

It can call `features.build_features()` (or read `FEATURES_CSV`), fit the chosen models, run the cross-validation, and write both files.

### The two JSON files

`backend/app/data/fitness_model.json` and `backend/app/data/fitness_norms.json`, **in the format in `analysis/README.md` → "Model files"**. Replace the placeholders and set `"placeholder": false`. Notes:

- Both `models.with_recovery` and `models.non_exercise` are required. The app shows the second for comparison ("what age, sex and BMI alone say").
- `kind` must be `"linear"`: that's all the backend runs without scikit-learn. If a nonlinear model is clearly better, show Mark the numbers first; it would need a library in the container (his rule).
- `training_range` decides clamping: values outside it are treated as the nearest edge, and the API flags them. Pick it deliberately (min–max, or the 1st–99th percentiles) and say why. Squat τ around 40 s will be near the bottom of the dataset's range.
- Norms: count **one test per person**. Choose and justify `min_people`.
  - **Suggestion:** make the top age band **40+**. Counting people once: men 50+ = 24, women 40+ = 12, women 30–39 = 24.
  - With 50+ as its own band, both demo patients (James 51, Maria 58) would get no percentile at all.
  - With 40+, James (male) gets one and Maria shows the honest "too few people" state.
- Keep the `dataset` block (citation, DOI, `license_note` with "Derived data, CC BY-NC-SA 4.0").

### Check your files

```bash
backend/.venv/bin/python -m pytest backend/tests -q
```

`test_shipped_model_files_follow_the_format` loads both files and fails with a message saying what's wrong. The other fitness tests use their own small test files, so they don't depend on your numbers.

### Finally, the model card

Add a model card to `analysis/README.md` covering:
- The data, its citation and license.
- The target and features.
- The model and its cross-validated metrics.
- Interval coverage and errors by group.
- The domain shift.
- What the model must **not** be used for. The dataset has no health outcomes, so: no disease or mortality risk, and no diagnosis.
