# Recovery simulation study

How accurate are the engine's heart-rate recovery results? With real data we can't tell, because the true answer is unknown. This study makes fake sessions where we choose the true recovery time constant (τ) and the true drop in the first minute (HRR60), runs each one through the real engine, unchanged, and measures the error across many conditions: recovery shape, noise, how the band averages and holds values, push-up artifacts, dropouts, spikes, and how long the recovery has been recorded.

It is a separate program. It is not part of the website or the Python package, and it is only built when you ask for it.

## Build

You need CMake 3.20+, a C++20 compiler and OpenMP.

**Linux** (GCC includes OpenMP):

```bash
cd engine
cmake -S . -B build -DMEDAID_BUILD_STUDY=ON -DMEDAID_BUILD_TESTS=ON
cmake --build build -j
ctest --test-dir build --output-on-failure   # engine tests, study tests, determinism check
```

**macOS**: Apple's compiler has no OpenMP of its own. Install `libomp` with Homebrew and point CMake at it:

```bash
brew install libomp
cmake -S . -B build -DMEDAID_BUILD_STUDY=ON -DMEDAID_BUILD_TESTS=ON \
  -DOpenMP_ROOT=$(brew --prefix libomp)
cmake --build build -j
```

`MEDAID_BUILD_STUDY` is off by default, so a normal build, `pip install`, and the Docker image never need OpenMP.

## Run

```bash
./build/recovery_study --list                       # what would run, without running it
./build/recovery_study --quick --out study_out_quick # a small version of every grid, seconds
./build/recovery_study --out study_out               # the full study, about 82 million runs
```

| Option | Meaning |
|---|---|
| `--threads N` | Use N threads (default: all cores) |
| `--repeats N` | Runs per condition (default 1000, or 50 with `--quick`) |
| `--sweep-repeats N` | Runs per condition in the settings sweeps (default 200) |
| `--seed S` | Base seed (default 2026) |
| `--out DIR` | Where the CSV files go (default `study_out`) |
| `--grid NAME` | Run only one grid, such as `main` or `pushup` |
| `--range START END` | Run only conditions START to END-1 of the whole list, to split the work across machines |
| `--per-run` | Also write one row per run (large: use with `--quick` or a single grid) |
| `--bench` | The speedup benchmark: a fixed workload with 1, 2, 4, ... threads, 3 times each, written to `speedup.csv` |

Output folders named `study_out*` are ignored by git: the full study writes about 550 MB.

## Grids

| Grid | What varies | Conditions |
|---|---|---|
| `main` | shape (single, two_phase, plateau), τ, amplitude, noise, band averaging, recovery recorded, dropout, spikes | 38,880 |
| `false_peak` | rest only, or a small bump (8 or 12 bpm): any result is a false peak | 192 |
| `hold` | how long the band repeats a value (0 to 5 s) | 80 |
| `rise` | how fast the heart rate climbs during exercise (12 s vs 25 s) | 144 |
| `pushup` | a push-up artifact: the band reads 0 to 45 bpm too high, then drops at once (after the band's averaging; `SessionSpec::step_through_band` puts it through the averaging instead) | 3,456 |
| `sweep_*` | `main` and `false_peak` again, with `min_rise` 10/20/25 or `smooth_width` 3/8 | 39,072 each |

Two engine settings are applied after the runs instead of rerunning: `min_duration` (20, 30, 45, 60 s) and the "keep still" cutoff on τ's standard error (0.2 to 0.5 of τ). Every summary has one row per combination.

## Output

`summary_<grid>.csv`: one row per condition and per (`min_duration`, `se_cutoff`) combination, with the run count, how many ended in each status (`ok`, `insufficient_data`, `no_peak`, `not_converged`, `invalid`, and `artifact` when the engine refused the readings as a sensor artifact), the median offset of the detected peak, how many results would be shown, the refusal rate (exercise) or false-peak rate (no exercise), and among the shown results: τ error (median and 90th percentile, in %), share of τ within 10%, HRR60 error (median, 90th percentile, in bpm), share within 3 bpm (for the curve's `hrr` and the measured `hrr_observed`), and coverage (share of runs where the true τ lies within ±2 standard errors).

## Timing

Measured on an Intel Core Ultra 9 275HX laptop (24 physical cores: 8 performance and 16 efficiency, no hyper-threading), under WSL2.

| | Time |
|---|---|
| Full study, 81.75 million runs, 24 threads | **about 5 min 11 s** (311 s: runs 305 s, summaries 4.5 s, writing files 2 s) |
| Full study, 1 thread | **about 66 min** (3,952 s) |
| Speedup | **12.7×** on 24 threads, with all 10 output files byte-identical to the 24-thread run |
| The 24-thread run before the summaries ran in parallel | about 5 min 52 s (summaries took 51 s on one thread) |

The 1-thread time comes from the output files' timestamps (the folder was created when the run started, and every file was last written when the program closed them on exit), because the terminal output was lost. It is accurate to a few seconds. The 12.7× speedup of the full study matches the benchmark below.

Speedup benchmark (`--bench`, best of 3, 123,250 runs from every 79th condition of the main grid):

| Threads | 1 | 2 | 4 | 8 | 12 | 16 | 20 | 24 |
|---|---|---|---|---|---|---|---|---|
| Speedup | 1.00 | 1.98 | 3.81 | 6.37 | 8.11 | 9.89 | 11.57 | 12.62 |
| Efficiency | 100% | 99% | 95% | 80% | 68% | 62% | 58% | 53% |

A repeat gave 12.9× on 24 threads. The speedup flattens because a single busy core runs at its highest turbo speed while many busy cores share the laptop's power budget and run slower, and because the 16 efficiency cores are slower than the 8 performance cores. Memory isn't the limit (the full study uses under 100 MB) and the runs share no locks. An earlier version of the benchmark sampled every 81st condition; 81 shares factors with the grid's layout, so that sample missed most combinations of spikes, dropout and recovery length, under-estimated the cost of a run, and showed a 16.6× speedup that doesn't hold for the full mix. Every 79th condition (79 is prime) samples the grid evenly, and its prediction (310 s) matches the full study's 305 s of runs.

## Findings so far

Today's settings (`min_duration` 30 s, keep-still cutoff 0.5), averaged over the main grid's conditions:

- **HRR60 is the trustworthy number.** With 90 s or more of recovery recorded it is within 3 bpm of the truth about 80% of the time for single and two-phase recoveries, but only about 57% for a recovery with a plateau, where the measured `hrr_observed` does better (about 65%).
- **τ is much less reliable**: within 10% only 29–52% of the time for single recoveries and about 20% for two-phase ones.
- **The ± is too narrow with a realistic band**: ±2 standard errors contained the true τ 63% of the time for single recoveries and 33% for two-phase ones, not 95%. The band repeating values is a main cause (coverage falls from 0.82 with no hold to 0.58 with a 5 s hold).
- **Push-up artifacts** made HRR60 wrong by about the artifact's size and were never refused, until the engine's sensor-artifact rule (27 bpm in 5 s): now 97.4% of 30 bpm and 100% of 45 bpm artifacts are refused, while 0.015% of real results are (0.94% in the worst combination). See [the engine README](../README.md#refusing-push-up-artifacts).
- **False peaks**: rest alone gave a result 2.2% of the time, a small 8–12 bpm bump 20.5%.

## Limits

- The data is simulated. The band model (averaging, holding values, artifacts) and the recovery shapes are simplified versions of real ones.
- Artifacts of 15 bpm or less can't be told apart from a fast real recovery, so they can still shift HRR60 by about that much.
- None of this is a medical claim.

## Reproducibility

- **The random sessions are identical on every system.** Each run's seed comes from a hash of the base seed, grid, condition and repeat, and the random numbers are made from `std::mt19937_64`'s raw output, which the C++ standard fixes exactly. The study doesn't use `std::normal_distribution` or `std::uniform_real_distribution`, whose output differs between Linux and macOS. A test checks golden values.
- **On the same machine, the output files are byte-identical for any number of threads**, and two `--range` halves joined end to end equal one full run. The `study_determinism` test checks both.
- **Across systems, the engine's own floating-point math may differ in the last bit**, because it uses the system's `exp` and `log`. Results are written with 4 significant digits, so such a difference rarely shows, but files from Linux and macOS are not guaranteed to be identical byte for byte.

## Files

| File | What it does |
|---|---|
| `rng.hpp` | Portable random numbers and per-run seeds |
| `simulator.hpp/.cpp` | Builds a fake session and its true values |
| `grid.hpp/.cpp` | The conditions of every grid |
| `analysis.hpp/.cpp` | One run through the real engine, and the summary of many runs |
| `recovery_study.cpp` | The program: blocks of runs in parallel with OpenMP, summaries written in a fixed order |
| `check_determinism.cmake` | The determinism test |
