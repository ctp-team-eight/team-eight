# Fitness model files

`fitness_model.json` (the VO2 max model) and `fitness_norms.json` (percentile tables) are read by `app/services/fitness_model.py` with plain Python. Their format is in [analysis/README.md](../../../analysis/README.md#model-files), and `analysis/pipeline/build_model.py` produces them.

These are the **trained files** (`"placeholder": false`), written by `analysis/pipeline/build_model.py` with a fixed seed. Don't edit them by hand: rerun the pipeline. The model card (what the model is, how accurate it is, and what it must not be used for) is in [analysis/README.md](../../../analysis/README.md#model-card-vo2-max-estimate).

**Derived data, CC BY-NC-SA 4.0.** These files are computed from: Mongin D, García Romero J, Alvero Cruz JR. *Treadmill Maximal Exercise Tests from the Exercise Physiology and Human Performance Lab of the University of Malaga* (version 1.0.1). PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442. Unlike the rest of MedAid (MIT), they may only be shared for non-commercial purposes, with this citation, under the same license (https://creativecommons.org/licenses/by-nc-sa/4.0/).
