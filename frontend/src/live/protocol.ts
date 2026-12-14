// The home test, always the same, so sessions can be compared: how hard someone exercises
// changes the heart-rate drop as much as the fitness model's whole typical error (see
// analysis/README.md, model card). 30 squats in 45 s is the exercise of the Ruffier test, as
// used to estimate fitness from heart-rate recovery by Sartor et al., PLoS One, 2016
// (https://doi.org/10.1371/journal.pone.0168154). The backend's "how_to_test" text says the same.
export const REST_S = 60; // stand still first
export const SQUATS = 30;
export const SQUAT_S = 45;
export const STILL_S = 120; // stand still after
export const SARTOR_URL = "https://doi.org/10.1371/journal.pone.0168154";
