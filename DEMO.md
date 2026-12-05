# MedAid demo

## Start it

```bash
cd ~/projects/ctp_proj/team-eight
./run-demo.sh --setup     # first time only; afterwards just ./run-demo.sh
```

Open **http://localhost:5173** in your browser. Stop with `Ctrl+C`.

| Login | Password | Who |
|---|---|---|
| `maria@medaid.test` | `demo1234` | Diabetic patient whose A1c improves over 7 years. Use this one |
| `james@medaid.test` | `demo1234` | Patient with high blood pressure, for the privacy demo |

All data is synthetic. Re-running the script resets the database.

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

## How it's built

```text
Website (React + TypeScript, Vite)  ->  Server (FastAPI)  ->  Database (SQL, SQLite for the demo)
                                                          ->  Engine (C++20, called from Python via nanobind)
```

| Part | Where | What it does |
|---|---|---|
| Engine | `engine/` | Cleans readings, trapezoid integration, linear interpolation, time-weighted averages. Tested in C++ (Catch2) and Python, checked against SciPy |
| Backend | `backend/app/` | Login with hashed passwords and `HttpOnly` session cookies, `/me` patient routes, analytics through the engine, provider search, access log, one error format |
| Database | `database/` | `migrations/001_init.sql` holds the tables. `seeds/seed_demo.py` generates the synthetic patients, labs, visits and providers |
| Frontend | `frontend/src/` | Landing, login and signup, dashboard with chart, providers, My data, About |

## Run the tests

```bash
cd ~/projects/ctp_proj/team-eight
backend/.venv/bin/python -m pytest backend/tests -q      # API: 12 tests, incl. patient isolation
cd engine && ../backend/.venv/bin/pip install -q ".[test]" && ../backend/.venv/bin/python -m pytest -q   # engine
```

## Demo shortcuts (not production-ready yet)

- SQLite instead of PostgreSQL, so the demo needs no database server.
- Providers and insurance are simulated. The real CMS import is still to do.
- Login throttling is kept in memory, which works for a single server only.
