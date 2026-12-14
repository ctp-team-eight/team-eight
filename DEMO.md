# MedAid demo

## Start it

```bash
cd ~/projects/ctp_proj/team-eight
./run-demo.sh --setup     # first time only; afterwards just ./run-demo.sh
```

Open **http://localhost:5173** in your browser. Stop with `Ctrl+C`.

The hosted version is at **https://medaid-dgxq.onrender.com** (the first load can take up to a minute while the free server wakes up).

Or run it the way Render does, as one Docker container (site, API and engine on one address):

```bash
docker build -t medaid .
docker run -p 8000:8000 -e MEDAID_COOKIE_SECURE=false medaid    # open http://localhost:8000
```

| Login | Password | Who |
|---|---|---|
| `maria@medaid.test` | `demo1234` | Diabetic patient whose A1c improves over 7 years. Use this one |
| `james@medaid.test` | `demo1234` | Patient with high blood pressure, for the privacy demo. Has 8 synthetic recovery sessions ("Demo data"), so the fitness estimate and trend show right away |

All data is synthetic. Re-running the script resets the default SQLite database. Set `DATABASE_URL` to use a persistent PostgreSQL database. See the [database setup](database/README.md#run-the-demo-on-postgresql).

## What to show (about 5 minutes)

1. **Landing page** (`/`). MedAid is a portal where patients see their health history and long-term trends, and find providers.
2. **Log in as Maria.** The login page shows the demo login.
3. **Dashboard: Hemoglobin A1c.**
   - Each dot is a lab result. The gaps between them are uneven: monthly at first, then months or a year apart.
   - The shaded area under the line is the **cumulative exposure** that our **C++ engine** integrates with the **trapezoid rule**, using the real time between readings.
   - Compare the two averages. **Plain average: 7.77%. Time-weighted: 7.39%.** The plain average is too high because Maria was tested every month while her numbers were bad. The engine weights each reading by how long it lasted.
   - **Average by year** goes down from about 8.3% to about 6.5%. The engine interpolates each year's start and end (`average_between`).
4. **Click HDL cholesterol.** It has only 2 readings, so the engine raises `InsufficientDataError` and the site shows "Not enough history yet" instead of a misleading number.
5. **Recent visits** table at the bottom.
6. **Find providers** (`/providers`). Filter by specialty, zip and distance, and by Medicare. Insurance is labeled **Demo data**, as our API conventions require.
7. **My data** (`/profile`). The **access log** lists every read of Maria's records, including the ones you just made. **Download my data** gives a JSON export.
8. **API docs:** http://localhost:8000/docs. Each endpoint can be tried live there.
9. **Privacy:** log out, then log in as James. He sees only his own data. Patient IDs never appear in URLs, because the server works out the patient from the session cookie.
10. **Live heart rate** (`/live`, as James). Click **Connect heart-rate strap** (Chrome or Edge, with Bluetooth on) or **Simulate readings**. A reading goes to the server about once a second, and every 2 seconds the page shows what the server saved, with the engine's time-weighted average over the whole session (up to an hour). Same trapezoid rule as A1c, in minutes instead of years, but gaps where the strap was off are skipped and sensor spikes are removed (red ×). **Clear for next person** stops the strap or Simulate and erases the readings.
11. **Heart-rate recovery** (same page). Follow **The test** card: stand still 1 minute, press **Start squat pacer** and do 30 squats in 45 seconds (down on one beat, up on the next), then stand still 2 minutes. The engine marks the **Peak** by itself, and after 30 s the orange recovery curve and the results appear: the drop in the first minute (HRR₆₀) and the time constant τ. Watch the ± error bars shrink as more of the recovery comes in. With Simulate, one cycle (rest, exercise, recovery) takes about 3 minutes, and the engine should find τ close to the simulator's 38 s.

12. **Fitness estimate** (same page, as James). The **Your fitness estimate** card appears once a recovery is saved (James already has a demo history, labeled **Demo data**):
    - "About **44.8** mL/kg/min, likely between 36.1 and 53.7 (80% range)". Below it, the two ranges side by side: with the recovery vs **age, sex and BMI alone (46.4)**. The recovery moved the estimate by −1.6.
    - The yellow note: **τ is outside what the model learned from**. Squat recoveries are faster than any treadmill recovery in the data, so the value is capped and flagged.
    - **Percentiles** among men 40+ in the dataset (48th for VO2 max, 40th for HRR₆₀), each with its caveat (mostly athletes).
    - **Your recovery over time**: HRR₆₀ over 8 weekly sessions with the trend line, "Getting faster, +30%". Say that **this is the most meaningful part**, because it compares James with himself, doing the same test.
    - **How this works**: the dataset, the accuracy (±5.4), "not a diagnosis".
13. **Maria's fitness card** asks for her height (**Add your details → Go to My data**). On **My data**, the new form takes height, weight, date of birth and sex. Try a height of 50 to show the field error, then 165. Her weight comes from her latest lab result unless she types one.
14. **Doctor link:** a measured drop of 12 bpm or less shows "Consider discussing your recovery with a doctor" with **Find a cardiologist**, which opens `/providers?specialty=cardiology` already filtered. (Not on James's demo data: his drops are 22–31 bpm.)

**Before presenting, reset the database** (`./run-demo.sh` does it). Pressing **Simulate** as James adds a "Simulated" session whose HRR₆₀ is about 48 bpm, against his ~30. The simulator's "squats" are harder than his, so his trend jumps to "+111%". That's a live example of why sessions are only comparable with the same protocol, worth showing on purpose but not by accident.

### Explaining the fitness model (2 minutes)

- **Question:** do our engine's recovery numbers improve a fitness estimate beyond age, sex and BMI?
- **Data:** 992 maximal treadmill tests from a sports lab (PhysioNet), with heart rate and measured VO2 max. We ran **our C++ engine** on each real recovery and kept the 847 where it measured from the real end of the effort.
- **Evaluation:** 5-fold cross-validation **grouped by person**, so the model is always tested on people it never saw. Error 5.58 → **5.42** mL/kg/min, R² 0.32 → **0.36**: real but small. A random forest did worse, so a simple linear model is enough.
- **Honest range:** the 80% range held the true value **80.3%** of the time on held-out people.
- **Domain shift:** treadmill τ ≈ 106 s, squat τ ≈ 40 s. Effort alone can move the estimate by about 5 mL/kg/min, hence the fixed protocol with a pacer, and the trend as the headline.
- **Not for:** disease or risk prediction (the data has no health outcomes). Always "estimate, not a diagnosis".

### Explaining the recovery engine

- **What it measures:** how fast the heart rate falls after exercise. A fall of 12 bpm or less in the first minute after a treadmill test was linked to higher mortality (Cole et al., *NEJM*, 1999). Our squats are a much smaller test, so it's a demonstration of the method, not a diagnosis.
- **The pipeline, all in C++:** Hampel filter for spikes → gap detection → moving average to find the peak (the latest point that stands at least 15 bpm above the valley before it) → Levenberg–Marquardt fit of HR(t) = rest + A·e^(−t/τ) → standard errors from the covariance matrix.
- **Why a fit can cross a gap but the average can't:** the trapezoid rule would draw a straight line across a gap and count data that was never measured. A least-squares fit only uses the readings that exist.
- **How we know it's right:** the fit lands on the same minimum as SciPy's `curve_fit`; on clean simulated recoveries the true τ falls inside ±2 standard errors about 95% of the time (with realistic band behaviour our simulation study measured only 63% for single-exponential and 33% for two-phase recoveries, so the ± is too narrow for now); on 200 messy sensor sessions (values held for seconds, 5 s lag, spikes, dropouts) the median error in τ is about 6%.
- **If the strap was connected after exercising:** the recording starts at the peak, with no climb before it. The engine then counts the peak if the heart rate falls at least 15 bpm after it, and the page notes that the real peak may have been earlier. For an exact result, connect first, rest about 20 seconds, then exercise.
- **When it says "The band moved":** the readings fell more than 27 bpm within 5 s, faster than a heart can slow down. That happens when the band shifts on the arm, for example during push-ups, and any number from those readings would be wrong. In our simulation study the rule refused fewer than 1% of real recoveries, even the fastest, and caught 97% of 30 bpm artifacts.
- **When it says "keep still":** early in a slow recovery the readings look like a straight line, so τ can't be pinned down yet. Instead of showing a meaningless number, the engine waits until the standard error is under half of τ.

## How it's built

```text
Website (React + TypeScript, Vite)  ->  Server (FastAPI)  ->  Database (SQLite or PostgreSQL)
                                                          ->  Engine (C++20, called from Python via nanobind)
```

| Part | Where | What it does |
|---|---|---|
| Engine | `engine/` | Cleans readings, trapezoid integration, linear interpolation, time-weighted averages, spike and gap handling, heart-rate recovery fit (Levenberg–Marquardt). Tested in C++ (Catch2) and Python, checked against SciPy |
| Backend | `backend/app/` | Login with hashed passwords and `HttpOnly` session cookies, `/me` patient routes, analytics through the engine, provider search, access log, one error format |
| Database | `database/` | `migrations/001_init.sql` holds the tables. `seeds/seed_demo.py` generates the synthetic patients, labs, visits and providers |
| Frontend | `frontend/src/` | Landing, login and signup, dashboard with chart, providers, My data (with the body measurements form), About, Live (test protocol and pacer, fitness estimate, recovery history) |
| Analysis | `analysis/` | The fitness model, trained offline on PhysioNet treadmill tests (`pipeline/build_model.py`). The backend reads only its two JSON files in `backend/app/data/` |
| Live | `frontend/src/live/heartRate.ts`, `backend/app/routers/live.py` | Reads a Bluetooth heart-rate strap in Chrome (Web Bluetooth), saves each reading, and averages them with the engine |
| Deploy | `Dockerfile` | One container builds the site and engine. FastAPI serves both. The container uses SQLite by default or PostgreSQL via `DATABASE_URL` |

## Run the tests

```bash
cd ~/projects/ctp_proj/team-eight
backend/.venv/bin/python -m pytest backend/tests -q      # API tests, incl. patient isolation
cd engine && ../backend/.venv/bin/pip install -q ".[test]" && ../backend/.venv/bin/python -m pytest -q   # engine
cd ..
analysis/.venv/bin/python -m pytest analysis/tests -q   # the fitness model pipeline (synthetic data, no download)
(cd frontend && npm run build && npm run lint)          # type-check, build and lint the website
```

To rebuild the fitness model from the raw data (setup in [analysis/README.md](analysis/README.md#run-it)):

```bash
analysis/.venv/bin/python analysis/pipeline/download.py      # once: the PhysioNet dataset
analysis/.venv/bin/python analysis/pipeline/build_model.py   # model files, metrics, notebook and charts (~3 min)
```

## Demo shortcuts (not production-ready yet)

- SQLite is the default, so a local demo can run without a database server.
- The default demo seed uses simulated providers and insurance. Local databases can also [import public CMS providers](database/README.md#import-public-cms-providers).
- Login throttling is kept in memory, which works for a single server only.
- The hosted demo (Render free plan) sleeps after 15 minutes without visitors. Its default SQLite database resets on restart.
