# Fitness API (for the frontend)

The endpoints behind the fitness estimate: what the Live and Profile pages need. Everything follows [api-conventions.md](api-conventions.md): base path `/api/v1`, `snake_case`, the patient comes from the session cookie (never from the URL), errors in the shared shape, and "not enough data yet" is a `200` with a `status`. The live spec is at http://localhost:8000/docs (tags **me** and **fitness**).

Every example below is a **real response** from the API on the demo database, with the **trained model** (`backend/app/data/fitness_model.json`, built by `analysis/pipeline/build_model.py`; see the model card in `analysis/README.md`). Rerunning the pipeline can change the numbers, never the shapes.

## What the pages do

**Live page** (`/live`):
1. Keep polling `GET /me/live` every 2 s as today. `recovery` has a new field, `session_saved`: `true` once the shown result has been saved to the history.
2. When `recovery.status` becomes `"ok"` (or `recovery.peak_at` changes while it's `"ok"`), call `GET /me/fitness`. While the result is `"ok"` the saved row keeps improving, so ask again **at most every 10 s**, not on every poll.
3. Show a **"Your fitness estimate"** card from `GET /me/fitness`:
   - **Estimate:** "about **46.2** mL/kg/min, likely between 38.2 and 54.2 (80% range)". Always show the range, never the number alone. Take the level from `estimate.level`.
   - **Percentiles:** VO2 max and HRR60, each with its `caveat`.
   - **Recommendations,** each with its `reason`, its `source` (an outside link, opens in a new tab) and its `link` (a page of our site).
   - **"How this works"** from `about`.
4. If `status` is `"missing_profile"`, show a prompt linking to `/profile` instead of the estimate. The `complete_profile` recommendation has the text and link ready.
5. **Recovery history chart:** HRR60 over sessions from `GET /me/recovery-sessions?limit=100`, which returns **newest first** (reverse it for the chart). Add the trend from `GET /me/fitness` → `trend`. Label `source: "demo"` points as demo data. The chart can go on the Live page or the Profile page.

**Profile page** (`/profile`): show height, weight, date of birth and sex from `GET /me`, and a form that sends `PATCH /me`.

**Providers page** (`/providers`): the doctor link is `/providers?specialty=cardiology`. **The page doesn't read query parameters yet**: it should start with `specialty` (and `zip`, if present) from the URL.

**Placeholder banner:** while `about.model_is_placeholder` is `true`, show a clear banner on the estimate, such as "Placeholder model: these numbers are made up for development". The shipped model is trained, so the banner doesn't show; it comes back by itself if a placeholder file is ever used again.

**The test protocol:** effort changes HRR60 as much as the model's whole error, so the Live page shows one fixed test before the session and a pacer for it: stand still 1 minute, **30 squats in 45 seconds** (one every 1.5 s, the exercise of the Ruffier test as used by Sartor et al., *PLoS One* 2016, https://doi.org/10.1371/journal.pone.0168154), then stand still 2 minutes. The `how_to_test` recommendation says the same (`frontend/src/live/protocol.ts` and `TEST_PROTOCOL` in `backend/app/services/fitness.py` must agree).

## `GET /me/fitness`

The latest estimate, percentiles, trend and recommendations. Read access is logged (once a minute at most). `401` if not logged in.

| `status` | When | What's filled in |
|---|---|---|
| `"ok"` | Profile complete and at least one saved recovery | everything |
| `"missing_profile"` | Birth date, sex, height or weight missing: see `missing_fields` | `estimate` and `estimate_without_session` are `null` |
| `"no_session"` | Profile complete, no saved recovery yet | `estimate` is `null`; `estimate_without_session` (age, sex, BMI only) is there |

`trend.status` is `"not_enough_sessions"` until there are **3** saved recoveries (`trend.needed_sessions`).

### `status: "ok"` (James, demo history of 8 sessions)

```json
{
  "status": "ok",
  "missing_fields": [],
  "profile": {
    "age_years": 51.2,
    "sex": "male",
    "height_cm": 178.0,
    "weight_kg": 79.0,
    "weight_source": "profile",
    "bmi": 24.9
  },
  "latest_session": {
    "peak_at": "2026-11-20T18:30:30.000Z",
    "source": "demo",
    "peak_bpm": 119.7,
    "hrr60": 30.7,
    "hrr60_kind": "measured",
    "tau_seconds": 42.5,
    "tau_seconds_se": 6.1,
    "resting_bpm": 80.9,
    "r_squared": 0.988,
    "n_readings": 167,
    "vo2max_estimate": 44.8,
    "vo2max_low": 36.0,
    "vo2max_high": 53.7,
    "model_version": "2026-12-14"
  },
  "estimate": {
    "vo2max": 44.8,
    "low": 36.1,
    "high": 53.7,
    "level": 0.8,
    "unit": "mL/kg/min",
    "model": "with_recovery",
    "outside_training_range": [
      "tau"
    ]
  },
  "estimate_without_session": {
    "vo2max": 46.4,
    "low": 37.5,
    "high": 55.4,
    "level": 0.8,
    "unit": "mL/kg/min",
    "model": "non_exercise",
    "outside_training_range": []
  },
  "percentiles": {
    "vo2max": {
      "metric": "vo2max",
      "status": "ok",
      "value": 44.8,
      "unit": "mL/kg/min",
      "sex": "male",
      "age_band": "40+",
      "n_people": 120,
      "percentile": 48,
      "bound": null,
      "caveat": "Compared with people who did a maximal treadmill test at a sports medicine lab, mostly athletes. Not general population norms."
    },
    "hrr60": {
      "metric": "hrr60",
      "status": "ok",
      "value": 30.7,
      "unit": "bpm",
      "sex": "male",
      "age_band": "40+",
      "n_people": 103,
      "percentile": 40,
      "bound": null,
      "caveat": "Measured after a maximal treadmill run with a walking recovery. A home session of squats is a much smaller effort, and its drop depends on how hard you went: treat this comparison as rough."
    }
  },
  "trend": {
    "status": "ok",
    "n_sessions": 8,
    "needed_sessions": 3,
    "metric": "hrr60",
    "unit": "bpm",
    "first_at": "2026-10-02T18:30:07.000Z",
    "last_at": "2026-11-20T18:30:30.000Z",
    "hrr60_start": 22.8,
    "hrr60_end": 29.7,
    "change_bpm": 6.9,
    "change_percent": 30.5,
    "per_week_bpm": 0.99,
    "per_week_low": 0.42,
    "per_week_high": 1.57,
    "direction": "improving",
    "note": "HRR60 also depends on how hard you exercised: compare sessions done the same way."
  },
  "recommendations": [
    {
      "code": "improving",
      "title": "Your recovery is getting faster",
      "text": "Your drop in the first minute went from about 23 to 30 bpm over 8 sessions (+30%). Keep it up.",
      "reason": "The trend line through your sessions rises, and its 95% confidence interval stays above zero.",
      "source": null,
      "link": null
    }
  ],
  "about": {
    "model_is_placeholder": false,
    "model_description": "Ridge regression on age, sex, BMI, HRR60 and tau, trained on maximal treadmill tests",
    "trained_on": "2026-12-14",
    "target": "Highest 30-second average of VO2 during the effort, divided by body weight",
    "cv_mae": 5.422,
    "cv_mae_sd": 0.239,
    "cv_r2": 0.357,
    "cv_mae_without_session": 5.583,
    "cv_r2_without_session": 0.322,
    "interval_level": 0.8,
    "interval_coverage": 0.803,
    "n_tests": 847,
    "n_people": 746,
    "dataset_citation": "Mongin D, García Romero J, Alvero Cruz JR. Treadmill Maximal Exercise Tests from the Exercise Physiology and Human Performance Lab of the University of Malaga (version 1.0.1). PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442",
    "dataset_doi": "https://doi.org/10.13026/7ezk-j442",
    "license_note": "Derived data, CC BY-NC-SA 4.0 (https://creativecommons.org/licenses/by-nc-sa/4.0/): computed from the dataset above. Non-commercial use only, with this citation.",
    "disclaimer": "An estimate, not a measurement: the model learned from maximal treadmill tests of mostly young athletes, and a few squats at home are a much smaller test. For education only. This is not a diagnosis or medical advice."
  }
}
```

Notes:
- `estimate` uses the latest session and **today's** profile. `estimate_without_session` is what age, sex and BMI alone say: showing both lets the user see what the recovery added.
- `estimate.outside_training_range` lists features outside what the model was trained on (they were clamped). If it isn't empty, say so: "Your τ is outside the range the model learned from, so treat this estimate with extra caution".
- `percentiles.*.status`:
  - `"ok"`: show `percentile`. When `bound` is `"below"`, say "5th percentile or below"; when it's `"above"`, "95th or above".
  - `"too_few_people"`: "Not enough people of your age and sex in the dataset to compare (n_people)".
  - `"no_age_band"`: no comparison for this age.
- `trend.direction` is `"improving"`, `"declining"` or `"no_clear_change"`. It's "improving" only if the 95% confidence interval of the slope is above zero. Suggested text: "HRR60 changed by `change_percent`% over `n_sessions` sessions (`per_week_bpm` bpm a week)". Show `trend.note` with it.

### `status: "missing_profile"` (Maria: no height; her weight comes from her latest lab result)

```json
{
  "status": "missing_profile",
  "missing_fields": [
    "height_cm"
  ],
  "profile": {
    "age_years": 58.7,
    "sex": "female",
    "height_cm": null,
    "weight_kg": 77.0,
    "weight_source": "lab_record",
    "bmi": null
  },
  "latest_session": null,
  "estimate": null,
  "estimate_without_session": null,
  "percentiles": {
    "vo2max": null,
    "hrr60": null
  },
  "trend": {
    "status": "not_enough_sessions",
    "n_sessions": 0,
    "needed_sessions": 3,
    "metric": "hrr60",
    "unit": "bpm",
    "first_at": null,
    "last_at": null,
    "hrr60_start": null,
    "hrr60_end": null,
    "change_bpm": null,
    "change_percent": null,
    "per_week_bpm": null,
    "per_week_low": null,
    "per_week_high": null,
    "direction": null,
    "note": "HRR60 also depends on how hard you exercised: compare sessions done the same way."
  },
  "recommendations": [
    {
      "code": "complete_profile",
      "title": "Add your details",
      "text": "Add your height on the My data page to get a fitness estimate.",
      "reason": "The model needs age, sex and body size (BMI) along with your recovery.",
      "source": null,
      "link": {
        "label": "Go to My data",
        "href": "/profile"
      }
    },
    {
      "code": "how_to_test",
      "title": "How to do a good test",
      "text": "Wear the band on your upper arm and connect it. Stand still for 1 minute, do 30 squats in 45 seconds (one every 1.5 seconds), then stand still for 2 minutes. Do it the same way each time, about once a week.",
      "reason": "How hard you exercise changes the result a lot, so only sessions done the same way can be compared. With 3 or more, we can show your trend.",
      "source": null,
      "link": null
    }
  ]
}
```

(`about` is always present: same as above.)

### `status: "no_session"` (a new account with height and weight entered)

```json
{
  "status": "no_session",
  "missing_fields": [],
  "profile": {
    "age_years": 41.0,
    "sex": "male",
    "height_cm": 172.0,
    "weight_kg": 68.5,
    "weight_source": "profile",
    "bmi": 23.2
  },
  "latest_session": null,
  "estimate": null,
  "estimate_without_session": {
    "vo2max": 49.2,
    "low": 40.3,
    "high": 58.2,
    "level": 0.8,
    "unit": "mL/kg/min",
    "model": "non_exercise",
    "outside_training_range": []
  },
  "percentiles": {
    "vo2max": null,
    "hrr60": null
  }
}
```

### Recommendations

Shape: `{code, title, text, reason, source, link}`. `source` is `{label, url}` (an outside reference) or `null`; `link` is `{label, href}` (a page of this site) or `null`. Show them in the order given. All the codes:

| `code` | When |
|---|---|
| `complete_profile` | Birth date, sex, height or weight missing |
| `slow_recovery` | The latest session's **measured** HRR60 is 12 bpm or less (Cole et al., NEJM, 1999). Has the cardiology link |
| `build_fitness` | VO2 max estimate below the 25th percentile of the user's sex and age band (WHO activity guidelines) |
| `improving` | The trend is `"improving"` |
| `how_to_test` | Fewer than 3 saved sessions |

`improving`:

```json
{
  "code": "improving",
  "title": "Your recovery is getting faster",
  "text": "Your drop in the first minute went from about 23 to 30 bpm over 8 sessions (+30%). Keep it up.",
  "reason": "The trend line through your sessions rises, and its 95% confidence interval stays above zero.",
  "source": null,
  "link": null
}
```

`complete_profile`:

```json
{
  "code": "complete_profile",
  "title": "Add your details",
  "text": "Add your height on the My data page to get a fitness estimate.",
  "reason": "The model needs age, sex and body size (BMI) along with your recovery.",
  "source": null,
  "link": {
    "label": "Go to My data",
    "href": "/profile"
  }
}
```

`how_to_test`:

```json
{
  "code": "how_to_test",
  "title": "How to do a good test",
  "text": "Wear the band on your upper arm and connect it. Stand still for 1 minute, do 30 squats in 45 seconds (one every 1.5 seconds), then stand still for 2 minutes. Do it the same way each time, about once a week.",
  "reason": "How hard you exercise changes the result a lot, so only sessions done the same way can be compared. With 3 or more, we can show your trend.",
  "source": null,
  "link": null
}
```

`slow_recovery`:

```json
{
  "code": "slow_recovery",
  "title": "Consider discussing your recovery with a doctor",
  "text": "A drop of 12 bpm or less in the first minute after exercise was linked to higher risk in a large study (Cole et al., NEJM, 1999). This home test isn't a diagnosis, and a few squats are a much smaller test than the treadmill test in that study, but consider discussing it with a doctor.",
  "reason": "Your heart rate fell 10 bpm in the first minute of your latest session, measured by the engine.",
  "source": {
    "label": "Cole et al., N Engl J Med, 1999",
    "url": "https://doi.org/10.1056/NEJM199910283411804"
  },
  "link": {
    "label": "Find a cardiologist",
    "href": "/providers?specialty=cardiology"
  }
}
```

The texts are written to never say "you have" or "you are at risk". Please keep it that way in the UI.

### "How this works"

Build it from `about`:
- **Data:** `dataset_citation`, linked to `dataset_doi`.
- **Model:** `model_description`, trained on `n_tests` tests from `n_people` people.
- **Accuracy:** "typical error ± `cv_mae` mL/kg/min (cross-validated)"; "the `interval_level` range held the true value `interval_coverage` of the time".
- **What the recovery added:** `cv_mae_without_session` and `cv_r2_without_session` are the same metrics for the age, sex and BMI model, so the page can say "typical error 5.4 instead of 5.6 with age, sex and BMI alone". Show it next to `estimate_without_session`.
- **Disclaimer:** `disclaimer`.
- **License:** `license_note`, in small print.

## `GET /me/recovery-sessions?limit=20&offset=0`

The saved recovery results, **newest first**, with the usual pagination (`limit` up to 100). Read access is logged (once a minute at most). One row per recovery the live page showed as a result. `hrr60_kind` is `"curve"` if the session ended before 60 s. `vo2max_*` are the estimate **at the time**: `null` if the profile was incomplete then.

```json
{
  "items": [
    {
      "peak_at": "2026-11-20T18:30:30.000Z",
      "source": "demo",
      "peak_bpm": 119.7,
      "hrr60": 30.7,
      "hrr60_kind": "measured",
      "tau_seconds": 42.5,
      "tau_seconds_se": 6.1,
      "resting_bpm": 80.9,
      "r_squared": 0.988,
      "n_readings": 167,
      "vo2max_estimate": 44.8,
      "vo2max_low": 36.0,
      "vo2max_high": 53.7,
      "model_version": "2026-12-14"
    },
    {
      "peak_at": "2026-11-13T18:30:33.000Z",
      "source": "demo",
      "peak_bpm": 118.0,
      "hrr60": 27.6,
      "hrr60_kind": "measured",
      "tau_seconds": 49.7,
      "tau_seconds_se": 4.2,
      "resting_bpm": 75.5,
      "r_squared": 0.967,
      "n_readings": 154,
      "vo2max_estimate": 44.1,
      "vo2max_low": 35.4,
      "vo2max_high": 53.0,
      "model_version": "2026-12-14"
    }
  ],
  "total": 8,
  "limit": 2,
  "offset": 0
}
```

`source` is `"strap"`, `"simulated"` or `"demo"`.

## `GET /me/live` → `recovery`

Unchanged, plus `session_saved`:

```json
{
  "status": "ok",
  "needed_seconds": 30.0,
  "peak_at": "2026-12-12T01:19:03.013Z",
  "peak_bpm": 90.0,
  "seconds_since_peak": 170.0,
  "peak_at_start": false,
  "resting_bpm": 70.1,
  "resting_bpm_se": 0.5,
  "amplitude_bpm": 20.0,
  "tau_seconds": 89.0,
  "tau_seconds_se": 5.4,
  "hrr60": 9.8,
  "hrr60_measured": 9.8,
  "r_squared": 0.968,
  "rmse": 0.9,
  "n_points": 171,
  "iterations": 4,
  "curve": [
    {
      "recorded_at": "2026-12-12T01:19:03.013Z",
      "bpm": 90.1
    },
    {
      "recorded_at": "2026-12-12T01:19:05.013Z",
      "bpm": 89.6
    },
    "..."
  ],
  "session_saved": true
}
```

## `GET /me` and `PATCH /me`

`GET /me` (and the login and register responses) now include the body measurements:

```json
{
  "email": "maria@medaid.test",
  "first_name": "Maria",
  "last_name": "Lopez",
  "birth_date": "1968-04-12",
  "sex": "female",
  "zip": "10027",
  "height_cm": null,
  "weight_kg": 77.0,
  "weight_source": "lab_record",
  "weight_date": "2026-10-19"
}
```

`weight_source` is `"profile"` (entered by the patient), `"lab_record"` (the latest body-weight lab result, dated `weight_date`) or `null`.

`PATCH /me` changes only the fields sent; sending `null` clears the patient's entry (weight then falls back to the lab result, birth date and sex to the record). Returns the profile.

| Field | Rule |
|---|---|
| `birth_date` | `YYYY-MM-DD`, after 1900, not in the future |
| `sex` | `"female"` or `"male"` (the two the fitness dataset records) |
| `height_cm` | 100 to 250 |
| `weight_kg` | 25 to 300 |

```http
PATCH /api/v1/me
{"height_cm": 172, "weight_kg": 68.5}
```

```json
{
  "email": "example@medaid.test",
  "first_name": "Omar",
  "last_name": "Haddad",
  "birth_date": "1985-12-01",
  "sex": "male",
  "zip": "10001",
  "height_cm": 172.0,
  "weight_kg": 68.5,
  "weight_source": "profile",
  "weight_date": null
}
```

A value out of range is a `422` in the shared error shape (show `details[].message` next to the field):

```json
{
  "error": {
    "code": "validation_failed",
    "message": "Some fields are invalid.",
    "details": [
      {
        "field": "height_cm",
        "message": "Input should be greater than or equal to 100"
      }
    ]
  }
}
```

## TypeScript types

For `frontend/src/types/api.ts`. Also add `session_saved: boolean` to `LiveRecovery`, and the four new fields to `Profile`.

```ts
export interface Profile {
   email: string;
   first_name: string;
   last_name: string;
   birth_date: string;
   sex: string;
   zip: string;
   height_cm: number | null;
   weight_kg: number | null;
   weight_source: "profile" | "lab_record" | null;
   weight_date: string | null;
}

export interface ProfileUpdate {
   birth_date?: string | null;
   sex?: "female" | "male" | null;
   height_cm?: number | null;
   weight_kg?: number | null;
}

export interface RecoverySession {
   peak_at: string;
   source: "strap" | "simulated" | "demo";
   peak_bpm: number;
   hrr60: number;
   hrr60_kind: "measured" | "curve";
   tau_seconds: number;
   tau_seconds_se: number;
   resting_bpm: number;
   r_squared: number;
   n_readings: number;
   vo2max_estimate: number | null;
   vo2max_low: number | null;
   vo2max_high: number | null;
   model_version: string | null;
}

export interface VO2Estimate {
   vo2max: number;
   low: number;
   high: number;
   level: number;
   unit: string;
   model: "with_recovery" | "non_exercise";
   outside_training_range: string[];
}

export interface Percentile {
   metric: "vo2max" | "hrr60";
   status: "ok" | "too_few_people" | "no_age_band";
   value: number;
   unit: string;
   sex: string;
   age_band: string | null;
   n_people: number | null;
   percentile: number | null;
   bound: "below" | "above" | null;
   caveat: string;
}

export interface Trend {
   status: "ok" | "not_enough_sessions";
   n_sessions: number;
   needed_sessions: number;
   metric: "hrr60";
   unit: string;
   first_at: string | null;
   last_at: string | null;
   hrr60_start: number | null;
   hrr60_end: number | null;
   change_bpm: number | null;
   change_percent: number | null;
   per_week_bpm: number | null;
   per_week_low: number | null;
   per_week_high: number | null;
   direction: "improving" | "declining" | "no_clear_change" | null;
   note: string;
}

export interface Recommendation {
   code: "complete_profile" | "slow_recovery" | "build_fitness" | "improving" | "how_to_test";
   title: string;
   text: string;
   reason: string;
   source: { label: string; url: string } | null;
   link: { label: string; href: string } | null;
}

export interface FitnessAbout {
   model_is_placeholder: boolean;
   model_description: string;
   trained_on: string;
   target: string;
   cv_mae: number;
   cv_mae_sd: number;
   cv_r2: number;
   cv_mae_without_session: number; // the age, sex and BMI model, for comparison
   cv_r2_without_session: number;
   interval_level: number;
   interval_coverage: number | null;
   n_tests: number | null;
   n_people: number | null;
   dataset_citation: string;
   dataset_doi: string;
   license_note: string;
   disclaimer: string;
}

export interface Fitness {
   status: "ok" | "missing_profile" | "no_session";
   missing_fields: ("birth_date" | "sex" | "height_cm" | "weight_kg")[];
   profile: {
      age_years: number | null;
      sex: string | null;
      height_cm: number | null;
      weight_kg: number | null;
      weight_source: "profile" | "lab_record" | null;
      bmi: number | null;
   };
   latest_session: RecoverySession | null;
   estimate: VO2Estimate | null;
   estimate_without_session: VO2Estimate | null;
   percentiles: { vo2max: Percentile | null; hrr60: Percentile | null };
   trend: Trend;
   recommendations: Recommendation[];
   about: FitnessAbout;
}
```
