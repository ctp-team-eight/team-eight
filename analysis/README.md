# Analysis

Data exploration, method testing and model training. This is where we show that our numbers can be trusted. The website doesn't run this code: it only reads the two small files the pipeline produces (see [Model files](#model-files)).

| Folder | What goes here |
|---|---|
| `notebooks/` | Jupyter notebooks for exploring data and comparing methods |
| `pipeline/` | Scripts the notebooks share: download, cleaning, running the engine, building the model |
| `results/` | Final charts and tables to use in docs and the demo |
| `data/raw/`, `data/processed/` | Downloaded data and per-test tables. **Not in git** |

**Connects to:** the database for data, and the engine for the calculations being tested. Findings can shape which methods the website uses.

## Fitness from heart-rate recovery

**The question:** can the heart-rate recovery that our C++ engine measures, with age, sex and body size, estimate someone's fitness (VO2 max)? The model is trained on real maximal treadmill tests and then used on the live page.

```text
PhysioNet treadmill tests ─► download.py ─► data/raw/
                               │
            treadmill.py: end of effort, VO2 max (30 s average)
            engine_features.py: the C++ engine on each recovery (HRR60, tau, ...)
                               │
                  features.py ─► data/processed/features.csv  (one row per test, not in git)
                               │
          build_model.py ─► backend/app/data/fitness_model.json   (the model, see the model card below)
                         ─► backend/app/data/fitness_norms.json   (percentile tables)
                         ─► results/treadmill/  (charts and model_metrics.json, via notebooks/02_model.ipynb)
```

| File | What it does |
|---|---|
| `pipeline/download.py` | Downloads the dataset into `data/raw/` and checks PhysioNet's checksums. Skips files already there |
| `pipeline/treadmill.py` | Loads the files, finds the end of the effort (the treadmill's biggest one-step speed drop), splits a test into its parts, computes VO2 max |
| `pipeline/engine_features.py` | Runs `medaid_engine.analyze_recovery` on each recovery exactly as the live page does (default settings, API input rule 25–240 bpm) |
| `pipeline/features.py` | Builds the features table, one row per test |
| `pipeline/build_model.py` | Part 3: trains and evaluates the models (grouped CV, seed 8) and writes both model files, the metrics and the notebook's charts |
| `pipeline/run_notebooks.py` | Runs the notebooks and removes the output of cells that plot one person |
| `notebooks/01_explore.ipynb` | Part 1: what's in the data, how a test is built, recovery length, resting HR, VO2 max definition |
| `notebooks/01b_engine_real_data.ipynb` | Part 2: the engine on 992 real recoveries, the "band moved" rule, curve vs measured HRR60 |
| `notebooks/02_model.ipynb` | Part 3: model comparison, does the recovery help, errors by group, feature importance, prediction ranges, domain shift |
| `tests/test_build_model.py` | Tests for the pipeline on synthetic data (no download needed), checked against the backend's own loader |

### Run it

From the repository root (Python 3.10+, CMake and a C++20 compiler, for the engine):

```bash
cd analysis
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # pandas, scikit-learn, Jupyter and the engine from ../engine
cd ..
analysis/.venv/bin/python analysis/pipeline/download.py       # about 23 MB
analysis/.venv/bin/python analysis/pipeline/features.py       # writes data/processed/features.csv (a few seconds)
analysis/.venv/bin/python analysis/pipeline/run_notebooks.py  # reruns the notebooks and their charts
analysis/.venv/bin/python analysis/pipeline/build_model.py    # the model: both JSON files, metrics, 02_model and its charts (~3 min)
analysis/.venv/bin/python -m pytest analysis/tests -q         # the pipeline's tests
```

`build_model.py --skip-notebook` writes the files only (about 80 s). Running it twice gives byte-identical files.

After changing any C++ file in `engine/`, run `analysis/.venv/bin/pip install -r analysis/requirements.txt` again so Python uses the new build.

### The data and its terms of use

**Dataset:** Mongin D, García Romero J, Alvero Cruz JR. *Treadmill Maximal Exercise Tests from the Exercise Physiology and Human Performance Lab of the University of Malaga* (version 1.0.1). PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442

**Original paper:** Mongin D, Chabert C, Courvoisier DS, García-Romero J, Alvero-Cruz JR. Heart rate recovery to assess fitness: comparison of different calculation methods in a large cross-sectional study. *Research in Sports Medicine*, 2021. https://doi.org/10.1080/15438627.2021.1954513

**PhysioNet:** Pollard T, Moody BE, Lehman L, et al. PhysioNet as a global platform for biomedical research. *Nature Health*, 2026. https://doi.org/10.1038/s44360-026-00096-z

The terms are not fully clear. The `LICENSE.txt` that comes with the files is **CC BY-NC-SA 4.0**. The PhysioNet project page lists the **PhysioNet Contributor Review Health Data License 1.5.0** with a Data Use Agreement (research use only, don't share access to the data, don't try to identify anyone, keep training in Good Clinical Practice and HIPAA up to date). The team is asking for guidance. Until then we follow the stricter reading:

| | In git? |
|---|---|
| Raw files (`data/raw/`) | **Never.** Everyone downloads them from PhysioNet and accepts its terms |
| Any table with a row per person or per test (`data/processed/`) | **Never** |
| Code, summary charts, model coefficients, percentile tables (groups of at least `min_people`) | Yes, marked **"Derived data, CC BY-NC-SA 4.0"** with the citation above |
| Plots of a single person's recording | Output removed before committing (cells tagged `person-level`, see `run_notebooks.py`) |

CC BY-NC-SA means anything we share that's derived from the data must be **non-commercial**, credit the authors, and use the same license. The rest of MedAid is MIT licensed, but `backend/app/data/fitness_*.json` and `results/treadmill/` are under CC BY-NC-SA 4.0.

## Model card: VO2 max estimate

Everything here is from `notebooks/02_model.ipynb` and `results/treadmill/model_metrics.json`, both made by `pipeline/build_model.py` (seed 8). The charts are in `results/treadmill/` (`model_*.png`).

### What it is

| | |
|---|---|
| **Output** | An **estimate** of VO2 max (mL/kg/min) with an 80% range, for education. **Not a diagnosis**, and not a measurement |
| **Target** | VO2 max measured in the lab: the highest 30-second average of VO2 during the effort, per kg |
| **Model shipped** | Ridge regression (standardized features, clamped to the training range, α chosen by grouped CV): `with_recovery` on age, sex, BMI, HRR60 and τ; `non_exercise` on age, sex and BMI, shown next to it for comparison |
| **Data** | 847 maximal treadmill tests from 746 people (15% of tests by women, ages 14–55 for the middle 98%); the tests where the engine gave a result measured from the real end of the effort. Mongin et al., PhysioNet 2021, https://doi.org/10.13026/7ezk-j442 (citation and terms above) |
| **Files** | `backend/app/data/fitness_model.json` and `fitness_norms.json`: **derived data, CC BY-NC-SA 4.0**, non-commercial, with the citation |

### How well it works (5-fold GroupKFold by participant, mean ± SD across folds)

| Model | MAE (mL/kg/min) | RMSE | R² |
|---|---|---|---|
| Predict the mean | 6.98 ± 0.27 | 8.71 ± 0.36 | −0.01 ± 0.02 |
| Age, sex, BMI (ridge) | 5.58 ± 0.23 | 7.12 ± 0.37 | 0.32 ± 0.03 |
| + HRR60 (linear) | 5.45 ± 0.25 | 6.98 ± 0.36 | 0.35 ± 0.02 |
| **+ HRR60 and τ (ridge, shipped)** | **5.42 ± 0.24** | **6.94 ± 0.36** | **0.36 ± 0.02** |
| + HRR60 and τ (random forest, tuned) | 5.62 ± 0.20 | 7.11 ± 0.28 | 0.32 ± 0.03 |

**Do the engine's recovery features help?** Yes, **a little**. The error falls by 0.16 mL/kg/min (3%), and R² rises from 0.32 to 0.36. The gain is consistent: it shows up in all 5 folds, in 94% of 100 folds over 20 reshuffled splits, and its 95% bootstrap interval over people is −0.27 to −0.05. Almost all of it comes from HRR60 (+10 bpm ≈ +2.5 mL/kg/min). The random forest is worse than the linear model, so a linear model (all the backend can run) loses nothing.

**What matters most** (shuffling each feature on held-out people): sex ≈ BMI > HRR60 > τ > age. Age barely matters **in this dataset**, because the older people in it are still athletes. τ has a small positive coefficient that only corrects HRR60 (for the same HRR60, a longer τ means a bigger drop from a higher peak). It doesn't mean "slow recovery is good".

**80% range:** offsets from cross-validated residual quantiles, about **−8.7 to +9.0 for men and −7.3 to +6.9 for women**. One shared range would have held women's values 85% of the time, which is too wide, hence one per sex. **Checked on held-out people** (nested: each fold's range comes from its training part only), the range held the true value **80.3%** of the time (SD 2.9 points across folds): women 80.6%, men 80.2%.

**By group:** MAE 4.5 for women and 5.6 for men (women's VO2 max is less spread out here). It stays between 4 and 6 in every sex and age group, with a bias within ±1.2. Women aged 40+ have only 14 tests, so their numbers are uncertain.

**Percentiles** (`fitness_norms.json`): one test per person, by sex and age band (under 18, 18–29, 30–39, 40+). A group needs **30 people**: with 30, the 10th percentile still moves by about ±2.3 mL/kg/min between samples (±3.7 with 10 people). Only women 18–29 have enough women. Other women's groups (12–27 people) get "too few people". The comparison group is people tested at a sports lab, mostly athletes, not the general population.

### Limits: read before showing a number

- **Domain shift.** The model learned from an 11-minute **maximal** run (peak about 187 bpm) with a **walking** recovery. The app measures **30 squats in 45 s** and standing still. τ in the data has a median of **106 s** (5–95%: 59–274 s). After squats it's about 35–60 s (the simulator uses 38 s), so a squat τ is usually below the training range: it's clamped to 44 s and flagged (`outside_training_range`). In the data, τ grows with the size of the drop (Spearman ρ ≈ 0.56), and the slower part of recovery depends on exercise intensity (Imai et al., *J Am Coll Cardiol* 1994, https://pubmed.ncbi.nlm.nih.gov/7930286/).
- **Effort changes HRR60.** For the same person, a gentle (+30 bpm) vs hard (+60 bpm) set of squats changes the estimate from 42.7 to 48.2 mL/kg/min. That's as big as the model's typical error. Hence the **fixed protocol** on the Live page (stand still 1 min, 30 squats in 45 s to a pacer, stand still 2 min) and the advice to compare sessions only when done the same way.
- **Recording length.** With only 60 s of recovery the engine refuses most recordings. τ changes by 25–35% with the recording length, while measured HRR60 doesn't change.
- **No validation at home.** Nobody in the dataset did the squat test, so the error at home is unknown and probably larger than 5.4. Fixing that needs people who do both the squat test and a lab VO2 max test.
- **Who it doesn't cover:** sedentary adults, people over 63 (ages over 55 are flagged), people on heart-rate-altering medication, and anyone sex other than female or male as recorded in the dataset.

### What it must not be used for

The dataset has **no health outcomes**. So: no disease, mortality or cardiovascular risk prediction, no diagnosis, no medical decisions, and no comparison with the general population. The app says "estimate" and "not a diagnosis" everywhere it shows a number. Its only medical-sounding message (the HRR60 ≤ 12 bpm note, from Cole et al., NEJM 1999) suggests talking to a doctor without claiming anything.

## Model files

The backend reads two JSON files with plain Python (no NumPy or scikit-learn in the container): `backend/app/data/fitness_model.json` and `backend/app/data/fitness_norms.json`. The files in git are the **trained model** (`"placeholder": false`), written by `pipeline/build_model.py`. Before it existed they were placeholders with invented numbers (`"placeholder": true`); the API reports which one is loaded (`about.model_is_placeholder`), and the website shows a banner only for a placeholder.

The backend checks both files when it loads them (`backend/app/services/fitness_model.py`), and the backend test `test_shipped_model_files_follow_the_format` fails if a file breaks this format.

### `fitness_model.json`

```jsonc
{
  "format_version": 1,
  "placeholder": false,                 // true only for the placeholder
  "target": {"name": "vo2max", "unit": "mL/kg/min",
             "definition": "Highest 30-second average of VO2 during the effort, divided by body weight"},
  "dataset": {
    "title": "...", "version": "1.0.1", "doi": "https://doi.org/10.13026/7ezk-j442",
    "citation": "Mongin D, ... https://doi.org/10.13026/7ezk-j442",
    "license": "CC BY-NC-SA 4.0",
    "license_note": "Derived data, CC BY-NC-SA 4.0 (...): computed from the dataset above. ...",
    "n_tests": 847, "n_people": 745   // what the model was trained on
  },
  "trained_on": "2026-12-20",          // YYYY-MM-DD; the backend saves it with each session
  "random_seed": 8,
  "features": {                         // every feature any model uses, with its unit
    "age":        {"unit": "years", "description": "..."},
    "sex_female": {"unit": null,    "description": "1 for female, 0 for male"},
    "bmi":        {"unit": "kg/m²", "description": "..."},
    "hrr60":      {"unit": "bpm",   "description": "Measured HRR60 (engine hrr_observed); the curve value (hrr) when missing"},
    "tau":        {"unit": "s",     "description": "Recovery time constant from the engine's fit"}
  },
  "models": {
    "with_recovery": {                  // used when the patient has a saved recovery
      "kind": "linear",                 // the only kind the backend runs (ask before anything else)
      "description": "Ridge regression on age, sex, BMI, HRR60 and tau",
      "features": ["age", "sex_female", "bmi", "hrr60", "tau"],
      "center": {"age": 29.1, ...},     // one entry per feature
      "scale":  {"age": 10.2, ...},     // > 0
      "intercept": 47.0,
      "coefficients": {"age": -0.8, ...},
      "training_range": {"age": [10.8, 63.0], ...},   // [low, high]; values outside are clamped
      "interval": {"level": 0.8, "lower": -7.9, "upper": 8.3,
                   "method": "Cross-validated residual quantiles (10th and 90th)"},
      "interval_by_sex": {"female": {"lower": -8.5, "upper": 9.1}, "male": {...}},  // optional
      "cv": {"folds": 5, "grouped_by": "participant", "n_tests": 847,
             "mae":  {"mean": 6.1, "sd": 0.3},   // across folds
             "rmse": {"mean": 7.7, "sd": 0.4},
             "r2":   {"mean": 0.27, "sd": 0.05},
             "interval_coverage": {"mean": 0.80, "sd": 0.03}}
    },
    "non_exercise": { ...same keys, features ["age", "sex_female", "bmi"] }   // no session needed
  }
}
```

How the backend uses it:

```text
x_f      = clamp(value_f, training_range_f)
estimate = intercept + Σ coefficients_f · (x_f − center_f) / scale_f
range    = [estimate + lower, estimate + upper]      (interval_by_sex[sex] when present)
```

- Coefficients are **per scaled unit**: what one standard deviation (`scale`) of the feature adds. Exporting a scikit-learn `StandardScaler` + `Ridge` pipeline: `center = scaler.mean_`, `scale = scaler.scale_`, `coefficients = ridge.coef_`, `intercept = ridge.intercept_`. A plain linear regression on unscaled features works too, with `center` 0 and `scale` 1.
- `lower` and `upper` are **offsets from the estimate** (lower ≤ 0 ≤ upper), so the range can be uneven.
- A feature value outside `training_range` is clamped, and the API lists it in `outside_training_range`, so the website can say "your τ is outside what the model saw".

### `fitness_norms.json`

```jsonc
{
  "format_version": 1,
  "placeholder": false,
  "dataset": { ...same as in the model file },
  "built_on": "2026-12-20",
  "counting": "One test per person (their first), so nobody counts twice",
  "min_people": 30,
  "min_people_reason": "Why this cutoff (for example, how much the 10th percentile moves with 30 people)",
  "percentiles": [5, 10, 25, 50, 75, 90, 95],            // strictly increasing
  "age_bands": [                                          // min ≤ age < max; max null = no limit
    {"label": "under 18", "min": 10, "max": 18},
    {"label": "18-29", "min": 18, "max": 30},
    {"label": "30-39", "min": 30, "max": 40},
    {"label": "40+", "min": 40, "max": null}
  ],
  "metrics": {
    "vo2max": {
      "unit": "mL/kg/min", "description": "...",
      "caveat": "Compared with people who did a maximal treadmill test at a sports lab, mostly athletes. ...",
      "groups": [
        {"sex": "male", "age_band": "18-29", "n_people": 312, "values": [36.1, 39.0, ...]},  // one per percentile
        {"sex": "female", "age_band": "40+", "n_people": 12, "values": null}                  // under min_people
      ]
    },
    "hrr60": { ...same shape, "unit": "bpm" }
  }
}
```

- `values` are the metric at each percentile, never decreasing. A group with fewer than `min_people` people **must** have `values: null`: the backend then says "too few people of your age and sex in the dataset" instead of a percentile.
- The backend interpolates linearly between the stored percentiles. Below the first value it says "5th percentile or below", above the last "95th or above".
- Every sex and age band combination should have a group, even if its `values` are null.
