# MedAid Engine

The C++20 library behind MedAid's health trend calculations. Python calls it through [nanobind](https://nanobind.readthedocs.io/) bindings.

Lab results arrive at uneven intervals, so a plain average can mislead. The engine calculates values over time instead, using the actual gaps between readings.

## What it does

| Function | What it does |
|---|---|
| `clean_series(t, y)` | Rejects NaN or infinite values, sorts by time and averages readings with the same time |
| `trapezoid(t, y)` | Integrates `y` over `t` on an uneven grid |
| `summarize_exposure(t, y, min_points=3)` | Runs both of the above and returns `n_points`, `duration`, `cumulative` and `time_weighted_average` |
| `interpolate_linear(t, y, at)` | Estimates `y` at a time between readings, using a straight line |
| `average_between(t, y, start, end)` | Returns the time-weighted average between two times, such as one calendar year |
| `hampel_filter(y, half_window=5, n_sigmas=3, min_deviation=0)` | Replaces sensor spikes with the local median. Returns `(y, n_replaced)` |
| `split_at_gaps(t, max_gap)` | Index where each stretch of readings between gaps starts |
| `moving_average(t, y, width, max_gap)` | Centered moving average over a time window, never across a gap |
| `summarize_exposure_with_gaps(t, y, max_gap, min_points=3)` | Like `summarize_exposure`, but skips gaps instead of drawing a line across them |
| `fit_exponential_decay(t, y)` | Fits `y = rest + amplitude * exp(-t / tau)` with Levenberg–Marquardt, with standard errors |
| `find_recovery(t, y, **options)` | The most recent exercise peak and the recovery window after it, or `None` |
| `analyze_recovery(t, y, **options)` | `find_recovery`, the push-up artifact check, then the curve fit: heart-rate recovery after 60 s (`hrr`, `hrr_observed`) and the fit |

## Setup

You need Python 3.10+, CMake 3.20+ and a C++20 compiler. Run these from the `engine/` folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install ".[test]"
pytest
```

Run `pip install ".[test]"` again after changing any C++ file. Python keeps using the old build until you do.

## Using it from Python

```python
import medaid_engine as engine

t_years = [0.0, 0.5, 1.5, 3.0]
a1c = [6.1, 6.4, 6.8, 6.5]

result = engine.summarize_exposure(t_years, a1c)
print(round(result.cumulative, 2))             # 19.7, in %·years
print(round(result.time_weighted_average, 2))  # 6.57
```

The engine doesn't track units. The backend passes time in fractional years (days / 365.25), and cumulative values come back in the lab's unit multiplied by years.

Convert dates to whole days before calling the engine, because only readings with exactly the same `t` are merged.

## Yearly averages

The engine doesn't know about calendars. For each year, the backend works out the start and end, keeps them within the first and last readings, and calls `average_between`. It should skip years with no real readings, because the result would only be an estimate from the line across the gap.

## Heart-rate recovery

Heart-rate recovery is how fast the heart rate falls after exercise. A fall of 12 bpm or less in the first minute after a treadmill test was linked to higher mortality ([Cole et al., *NEJM*, 1999](https://www.nejm.org/doi/full/10.1056/NEJM199910283411804)). The backend calls `analyze_recovery` with time in seconds and heart rate in bpm.

```python
result = engine.analyze_recovery(t_seconds, bpm)
result.fit.tau, result.fit.tau_se   # 38.7, 1.0: time to fall 63% of the way to rest
result.hrr                          # drop after 60 s according to the curve
result.hrr_observed                 # the same, measured, or None without a reading near 60 s
```

The steps, all in C++ (`src/signal.cpp`, `src/recovery.cpp`, `src/fit.cpp`):

1. **Clean.** `clean_series`, then a Hampel filter. The filter estimates the noise from differences between neighbouring readings, not from the spread around the median as the textbook version does, so a spike during a steep climb is still caught. With fewer than 11 readings it changes nothing, because two neighbours aren't enough to tell a spike from a real change.
2. **Find the peak.** On a 5 s moving average, the latest reading that is the highest within 15 s and has a **prominence** of at least 15 bpm: it rises that far above the lowest point between it and the last higher reading. A bump during a slow recovery never stands out from its own valley, so it can't be mistaken for a new bout of exercise. If the recording starts at the peak (the strap was connected after exercising, or came back after a gap over 30 s), no climb was recorded, so the peak counts if the heart rate then falls at least 15 bpm; `window.at_start` is then `True`.
3. **Choose the window.** From the peak until 3 minutes, a gap over 30 s, or a rise of 8 bpm above the lowest point so far (the next bout). The fit can cross short gaps because it only uses readings that exist; the trapezoid rule can't, because it would draw a line across the gap.
4. **Refuse sensor artifacts.** If, after the peak, the 5 s-smoothed readings fall more than **27 bpm within 5 seconds**, the engine raises `SensorArtifactError` and gives no result: a heart doesn't slow down that fast, but a band that shifted on the arm (for example during push-ups) does. See [Refusing push-up artifacts](#refusing-push-up-artifacts).
5. **Fit.** Levenberg–Marquardt on `rest + A * exp(-t / tau)`, with `tau` fitted as `log(tau)` so it stays positive. The starting guess tries several resting levels and fits a straight line to `log(y - rest)`. Each step solves `(JᵀJ + λ·diag(JᵀJ)) δ = Jᵀr` by Gaussian elimination. Standard errors come from `σ²(JᵀJ)⁻¹`, the same formula as SciPy's `curve_fit`.

All options are in `RecoveryOptions` (`include/medaid/recovery.hpp`) and can be passed as keywords from Python, such as `analyze_recovery(t, y, min_duration=20)`.

### How it was validated

| Check | Result |
|---|---|
| Fit vs SciPy `curve_fit` on noisy data, including a 30 s partial recovery | Same parameters to 5 significant digits, same standard errors |
| 300 noisy recoveries with a known `tau`, clean simulated data | The true `tau` is inside ±2 standard errors 90–99% of the time (the test bound), median error under 5% |
| The recovery study with realistic band behaviour ([study/README.md](study/README.md)) | The ±2 standard errors contained the true `tau` only **63%** of the time for a single-exponential recovery and **33%** for a two-phase one: the band repeating values and averaging makes the readings less independent than the formula assumes, and a two-phase recovery isn't the curve being fitted. The ± is not adjusted for this yet |
| 1,000 random hard cases | Wherever the fit converges (95%), it reaches the same minimum as SciPy. In the rest the recording is far shorter than `tau`, so the data is close to a straight line; the engine reports that it didn't converge, while SciPy can return `tau` of hundreds of thousands of seconds |
| 200 messy sensor sessions: values held 2–4 s, 5 s lag, 3 spikes, a 15 s dropout in half | All 200 fitted, median `tau` error 6%, 90% within 17%; spikes removed per session: median 3 |
| One hour of readings (3,600) | About 2 ms for the whole analysis |

When the standard error of `tau` is over half of `tau`, the backend shows "keep still" instead of a result: early in a slow recovery the curve can't be pinned down yet.

### Refusing push-up artifacts

During push-ups the arm carries the body's weight, and an optical band on the forearm can read far too high, then drop back at once when the exercise stops. In one real push-up session the band's reading fell about 40 bpm within 5 seconds. Left alone, the engine fits that drop as a recovery and reports an HRR60 wrong by about the size of the artifact.

So `analyze_recovery` refuses when the 5 s-smoothed readings after the peak fall more than `artifact_drop` (27 bpm) within `artifact_window` (5 s). Pairs of readings with a gap between them don't count. The values were chosen with the recovery study: the limit was that real recoveries, even the fastest and biggest with a noisy band, must be refused less than 1% of the time; within that, catch as many 30 and 45 bpm artifacts as possible.

Trade-off for the 5 s window (4.8 million real results that would be shown, and push-up artifacts after the band's averaging, band averaging 0 to 8 s):

| Threshold | False refusals, overall | Worst shape × τ × amplitude × noise | 15 bpm caught | 30 bpm caught | 45 bpm caught |
|---|---|---|---|---|---|
| 20 bpm | 0.587% | 20.4% | 37.5% | 100% | 100% |
| 22 bpm | 0.222% | 9.8% | 19.8% | 99.8% | 100% |
| 24 bpm | 0.079% | 4.2% | 8.7% | 99.3% | 100% |
| 26 bpm | 0.026% | 1.52% | 3.1% | 97.7% | 100% |
| **27 bpm** | **0.015%** | **0.91%** | **1.8%** | **95.9%** | **100%** |
| 28 bpm | 0.008% | 0.46% | 0.9% | 93.1% | 100% |
| 30 bpm | 0.002% | 0.13% | 0.2% | 83.6% | 100% |

The worst combination is always the fastest, biggest recovery (τ 20 s, 60 bpm above rest) with a noisy band (5 bpm): the rule refuses the fittest people first, so the threshold is set to keep even them under 1%. 26 bpm would catch more artifacts but refuse 1.5% of them; 27 bpm is the lowest threshold that meets the limit. The full study (1,000 runs per condition) confirmed it: 0.015% of real results refused overall, 0.94% in the worst combination, 0.17% for τ 20 s with 60 bpm across all shapes and noise levels, and 97.4% of 30 bpm and 100% of 45 bpm push-up artifacts refused.

30 bpm artifacts caught at 27 bpm, by how many seconds the band averages its readings:

| Band averaging | Artifact added after the band's averaging | Artifact goes through the band's averaging |
|---|---|---|
| 0 s | 98.3% | 98.4% |
| 2 s | 97.6% | 88.3% |
| 4 s | 96.5% | 76.3% |
| 6 s | 94.6% | 52.9% |
| 8 s | 92.6% | 26.1% |

If a band smoothed its own glitches over 6 to 8 s, the jump would become a gradual fall that looks like a fast real recovery, and no rule based on how fast the readings fall could catch it. Our band doesn't seem to: in the real push-up session its reading fell about 40 bpm within 5 s, so it smooths its glitches over no more than about 5 s, where the left column applies.

### Limits

- Artifacts of 15 bpm or less can't be told apart from a fast real recovery, so they can still shift HRR60 by about that much (only about 2% of them are caught).
- A band that smooths its own glitches over 6 s or more would hide 30 bpm artifacts from the rule (see the table above).
- All of these numbers come from simulated sessions. The band model is an approximation, and none of this is a medical claim.

## Errors

| Python exception | Meaning | What the backend should do |
|---|---|---|
| `InsufficientDataError` | Too few readings at different times, no exercise peak yet, too short a recovery, or readings that don't fall | Return `200` with `status: "insufficient_data"` (the live page shows a waiting message) |
| `SensorArtifactError` | The readings fall faster than a heart can slow down (the band moved) | Show no result, and ask the person to keep the band still (`status: "band_moved"` on the live page) |
| `InvalidSeriesError` | NaN, infinite values, mismatched lengths, unsorted times or a period outside the readings | Treat it as a bug: log it and return `500` |

All are subclasses of `ValueError`. See [the API conventions](../docs/api-conventions.md).

## C++ tests

These don't need Python. CMake downloads Catch2 the first time you configure.

```bash
cmake -S . -B build -DMEDAID_BUILD_TESTS=ON
cmake --build build -j4
ctest --test-dir build --output-on-failure
```

## Layout

```text
include/medaid/   Public C++ headers
src/              C++ implementation
bindings/         The nanobind layer between C++ and Python
python/           The Python package
tests/cpp/        C++ unit tests (test_engine.cpp, test_recovery.cpp)
tests/python/     Binding tests, checked against SciPy
```

To add a method: write it in `src/` and declare it in `include/medaid/`, add a C++ test, expose it in `bindings/module.cpp` and `__init__.py`, then add a Python test.
