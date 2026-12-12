# Charts from the treadmill exercise tests

Summary charts made by `analysis/notebooks/01_explore.ipynb` and `01b_engine_real_data.ipynb`. None of them shows a single person's recording.

**Derived data, CC BY-NC-SA 4.0.** These charts are computed from: Mongin D, García Romero J, Alvero Cruz JR. *Treadmill Maximal Exercise Tests from the Exercise Physiology and Human Performance Lab of the University of Malaga* (version 1.0.1). PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442. They may be shared for non-commercial purposes with this citation, under the same license (https://creativecommons.org/licenses/by-nc-sa/4.0/). The raw data is not in this repository; see `analysis/README.md`.

| Chart | What it shows |
|---|---|
| `recovery_duration.png` | How long the recovery after the effort is recorded (median 188 s) |
| `participants.png` | Age, weight, height and BMI by sex |
| `vo2max_peak_hr.png` | VO2 max, VO2 max against age, and peak heart rate against age |
| `engine_status.png` | How often the C++ engine gives a result on the 992 real recoveries, and why not |
| `peak_detection.png` | Why the engine misses the peak of a long graded test when it has to find it by itself |
| `fastest_fall.png` | The fastest 5 s fall in each real recovery, against the 27 bpm "band moved" threshold |
| `hrr_agreement.png` | Curve-based vs measured HRR60, and the engine vs the textbook HRR60 |
