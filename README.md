# MedAid

A healthcare portal where patients can view their health history and long-term trends, and find providers and insurance information. Built by Team Eight.

## Live demo

**https://medaid-dgxq.onrender.com**

Log in with `maria@medaid.test` / `demo1234` (a diabetic patient whose A1c improves over 7 years) or `james@medaid.test` / `demo1234`.

The demo runs on a free server that sleeps when nobody uses it, so **the first load can take up to a minute**. The demo data resets every time the server restarts.

![Dashboard with Maria's A1c trend and the time-weighted average](docs/screenshots/dashboard.png)

![Live heart rate from a Bluetooth strap](docs/screenshots/live.gif)

## Features

- **Long-term trends.** Lab results and vital signs over years, on a chart that uses the real time between readings.
- **Time-weighted averages.** A C++ engine weights each reading by how long it lasted. For Maria, the plain average of her A1c readings is 7.77%, but the time-weighted average is 7.39%: she was tested every month while her numbers were bad, which pulls the plain average up.
- **Honest about missing data.** With fewer than 3 readings, the site says "Not enough history yet" instead of showing a misleading number.
- **Live heart rate.** Connect a Bluetooth heart-rate strap in Chrome or Edge, or press Simulate. Readings are saved on the server, and every 2 seconds the engine cleans the signal and recalculates the average.
- **Heart-rate recovery.** Do about 30 seconds of exercise and stand still. The engine finds the peak by itself and fits a recovery curve to the fall, reporting the drop in the first minute (HRR₆₀) and the recovery time constant τ with error bars. A slow drop after exercise is a known cardiovascular risk marker (Cole et al., *NEJM*, 1999).
- **Find providers.** Search by specialty, zip code and distance, and filter by Medicare.
- **Privacy.** Every read of your records appears in an access log, and you can download all your data as JSON. Patient IDs never appear in URLs: the server works out the patient from the session cookie.

| | |
|---|---|
| ![HDL cholesterol with not enough history](docs/screenshots/not-enough-history.png) | ![Find providers with the Medicare filter](docs/screenshots/providers.png) |
| ![My data with the access log](docs/screenshots/access-log.png) | ![Interactive API docs](docs/screenshots/api-docs.png) |

**The default demo data is synthetic.** It includes 8 generated patients, 753 lab results, 128 visits and 36 simulated providers, built with a fixed random seed so everyone gets the same data. Provider insurance is labeled "Demo data". For a local database, you can [import public CMS provider listings](database/README.md#import-public-cms-providers).

## Tech stack

| Part | Built with |
|---|---|
| Website | React, TypeScript, Vite, Web Bluetooth |
| Server | Python, FastAPI |
| Engine | C++20, CMake, nanobind, NumPy |
| Database | SQL ([SQLite or PostgreSQL](database/README.md#run-the-demo-on-postgresql)) |
| Hosting | Docker, Render |

## How the parts connect

```text
Website (frontend) -> Server (backend) -> Database
                                       -> Engine
Heart-rate strap -> Website (Bluetooth)
```

The website asks the backend for data. The backend gets it from the database, calls the engine for any calculations, and sends back the result. In the hosted version, one container serves both the website and the API from the same address.

## How the engine works

- **Trapezoid rule.** Readings come at uneven times, so the engine integrates them over real time to get the cumulative exposure, then divides by the time span for the time-weighted average.
- **Linear interpolation.** For the average of each calendar year, the engine estimates the value on January 1st with a straight line between the readings around it.
- **No guessing beyond the data.** It never extends a trend past the first or last reading, and it refuses to calculate with fewer than 3 readings at different times.
- **Signal cleaning for wearables.** A Hampel filter replaces sensor spikes with the local median, and the average skips any gap where the strap lost contact instead of drawing a line across it.
- **Curve fitting.** For heart-rate recovery the engine fits HR(t) = rest + A·e^(−t/τ) with the Levenberg–Marquardt method (nonlinear least squares), written from scratch, with standard errors from the covariance matrix.

The engine is tested in C++ (Catch2, also under AddressSanitizer and UndefinedBehaviorSanitizer) and in Python, against SciPy. The curve fit lands on the same minimum as SciPy's `curve_fit`, and its error bars contain the true value about 95% of the time. See [engine/README.md](engine/README.md#heart-rate-recovery).

## Run it yourself

```bash
./run-demo.sh --setup     # first time only; afterwards just ./run-demo.sh
```

Then open http://localhost:5173. Or run it the way the hosted demo does, as one Docker container:

```bash
docker build -t medaid .
docker run -p 8000:8000 -e MEDAID_COOKIE_SECURE=false medaid    # open http://localhost:8000
```

See [DEMO.md](DEMO.md) for the full demo script and how to run the tests.

## Where everything goes

| Folder | What it is | Proposed lead |
|---|---|---|
| [`frontend/`](frontend/) | The website patients see | Jin |
| [`backend/`](backend/) | The server: logins, URLs and connecting the parts | Sergei (to confirm), with Mark |
| [`database/`](database/) | Tables and data imports | Mubasshir |
| [`engine/`](engine/) | C++ health calculations | Mark |
| [`analysis/`](analysis/) | Data exploration and method testing | Jin and Mubasshir |
| [`docs/`](docs/) | Shared team documents | Everyone |

The leads are proposals until the team agrees on them. A lead looks after an area, but anyone can contribute to any folder.

## How we work

1. Get the latest code: `git switch main`, then `git pull`.
2. Make a branch for your task: `git switch -c your-branch-name`.
3. Commit your work and push the branch: `git push -u origin your-branch-name`.
4. Open a pull request into `main` on GitHub.
5. Have a teammate review it, then merge it.
