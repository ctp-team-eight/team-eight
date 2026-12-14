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
- **Heart-rate recovery.** Follow the fixed test on the Live page (stand still 1 minute, 30 squats in 45 seconds to an on-screen pacer, stand still 2 minutes). The engine finds the peak by itself and fits a recovery curve to the fall, reporting the drop in the first minute (HRR₆₀) and the recovery time constant τ with error bars. A slow drop after exercise is a known cardiovascular risk marker (Cole et al., *NEJM*, 1999).
- **Fitness estimate.** After a recovery, the Live page estimates VO2 max (aerobic fitness) with an 80% range, from age, sex, BMI and the engine's recovery numbers. A model trained on 847 real maximal treadmill tests (PhysioNet) does this. Next to it, the page shows what age, sex and BMI alone say, percentiles among the people in that dataset, and the trend of your recovery over sessions. It's an estimate for education, not a diagnosis. See [the model card](analysis/README.md#model-card-vo2-max-estimate).
- **Find providers.** Search by specialty, zip code and distance, and filter by Medicare. A link such as `/providers?specialty=cardiology` opens the search already filtered.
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
| Analysis | Python, pandas, scikit-learn, Jupyter (offline only: the website reads two small JSON files) |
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

The engine is tested in C++ (Catch2, also under AddressSanitizer and UndefinedBehaviorSanitizer) and in Python, against SciPy. The curve fit lands on the same minimum as SciPy's `curve_fit`. Its error bars contain the true value about 95% of the time on clean simulated data, but a simulation study with realistic band behaviour measured only 63% (single-exponential recoveries) and 33% (two-phase ones), so they are too narrow for now. The engine also refuses a result when the readings fall faster than a heart can slow down (a band that moved during push-ups). See [engine/README.md](engine/README.md#heart-rate-recovery).

## The fitness model (data science)

**Question:** do the recovery numbers our engine measures (HRR₆₀ and τ) improve an estimate of fitness (VO2 max) beyond age, sex and BMI?

**Data:** 992 maximal treadmill tests with heart rate and breath-by-breath oxygen uptake (Mongin et al., PhysioNet, 2021). We ran our C++ engine on every real recovery, exactly as the live page does, and kept the 847 tests (746 people) where it measured from the real end of the effort.

**Result** (5-fold cross-validation grouped by person, so nobody is in both training and test data):

| Model | Typical error (MAE, mL/kg/min) | R² |
|---|---|---|
| Guess the average | 6.98 | −0.01 |
| Age, sex, BMI | 5.58 | 0.32 |
| **+ HRR₆₀ and τ (shipped)** | **5.42** | **0.36** |
| Random forest, same features | 5.62 | 0.32 |

The recovery features help, **but only a little** (3% less error, consistent across 100 reshuffled folds). The 80% range held the true value 80.3% of the time on people the model never saw. The big limit: the model learned from maximal runs, and the app uses 30 squats. A squat recovery is much faster than anything in the data, and how hard you squat moves the estimate about as much as its whole error. So the app always shows the range, shows the age/sex/BMI estimate next to it, uses one fixed test protocol, and puts the trend over your own sessions first. The full model card, with its limits and what it must not be used for, is in [analysis/README.md](analysis/README.md#model-card-vo2-max-estimate).

The model files are derived from the dataset and are under **CC BY-NC-SA 4.0** (non-commercial, with citation), unlike the rest of MedAid (MIT).

## Background and references

**Why heart-rate recovery.** After exercise the heart slows down as the vagus nerve switches back on. In about 2,400 adults, a fall of 12 bpm or less in the first minute after a treadmill test predicted higher mortality (Cole et al., 1999), and a later meta-analysis confirmed the link (Qiu et al., 2017). Imai et al. (1994) measured the *time constant* of the fall instead of a single difference, and found it faster in athletes and slower in heart failure. That time constant is the τ the engine fits.

**Why the engine cleans the data first.** Optical heart-rate sensors are thrown off by movement and skin contact (Bent et al., 2020), so the engine removes spikes with a Hampel filter (Hampel, 1974) and skips gaps before fitting. The curve HR(t) = rest + A·e^(−t/τ) is fitted with the Levenberg–Marquardt method (Levenberg, 1944; Marquardt, 1963).

1. Cole CR, Blackstone EH, Pashkow FJ, Snader CE, Lauer MS. Heart-rate recovery immediately after exercise as a predictor of mortality. *N Engl J Med.* 1999;341:1351–1357. [doi:10.1056/NEJM199910283411804](https://doi.org/10.1056/NEJM199910283411804)
2. Imai K, Sato H, Hori M, et al. Vagally mediated heart rate recovery after exercise is accelerated in athletes but blunted in patients with chronic heart failure. *J Am Coll Cardiol.* 1994;24:1529–1535. [doi:10.1016/0735-1097(94)90150-3](https://doi.org/10.1016/0735-1097(94)90150-3)
3. Peçanha T, Silva-Júnior ND, Forjaz CLM. Heart rate recovery: autonomic determinants, methods of assessment and association with mortality and cardiovascular diseases. *Clin Physiol Funct Imaging.* 2014;34:327–339. [doi:10.1111/cpf.12102](https://doi.org/10.1111/cpf.12102)
4. Qiu S, Cai X, Sun Z, et al. Heart rate recovery and risk of cardiovascular events and all-cause mortality: a meta-analysis of prospective cohort studies. *J Am Heart Assoc.* 2017;6:e005505. [doi:10.1161/JAHA.117.005505](https://doi.org/10.1161/JAHA.117.005505)
5. Bent B, Goldstein BA, Kibbe WA, Dunn JP. Investigating sources of inaccuracy in wearable optical heart rate sensors. *npj Digit Med.* 2020;3:18. [doi:10.1038/s41746-020-0226-6](https://doi.org/10.1038/s41746-020-0226-6)
6. Hampel FR. The influence curve and its role in robust estimation. *J Am Stat Assoc.* 1974;69:383–393. [doi:10.1080/01621459.1974.10482962](https://doi.org/10.1080/01621459.1974.10482962)
7. Levenberg K. A method for the solution of certain non-linear problems in least squares. *Q Appl Math.* 1944;2:164–168. [doi:10.1090/qam/10666](https://doi.org/10.1090/qam/10666)
8. Marquardt DW. An algorithm for least-squares estimation of nonlinear parameters. *J Soc Ind Appl Math.* 1963;11:431–441. [doi:10.1137/0111030](https://doi.org/10.1137/0111030)
9. Mongin D, García Romero J, Alvero Cruz JR. Treadmill Maximal Exercise Tests from the Exercise Physiology and Human Performance Lab of the University of Malaga (version 1.0.1). *PhysioNet*, 2021. [doi:10.13026/7ezk-j442](https://doi.org/10.13026/7ezk-j442)
10. Sartor F, Bonato M, Papini G, et al. A 45-second self-test for cardiorespiratory fitness: heart rate-based estimation in healthy individuals. *PLoS One.* 2016;11:e0168154. [doi:10.1371/journal.pone.0168154](https://doi.org/10.1371/journal.pone.0168154)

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
