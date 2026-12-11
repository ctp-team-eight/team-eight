#pragma once

// The conditions the study tests. A condition is one simulated situation (a recovery shape,
// noise level, band behaviour, ...) plus the engine settings used to analyze it. Each
// condition is run many times with different random seeds.

#include <string>
#include <vector>

#include "simulator.hpp"

namespace medaid::study {

struct Condition {
    SessionSpec spec;
    double min_rise = 15.0;     // engine setting: how far a peak must rise to count
    double smooth_width = 5.0;  // engine setting: moving average used to find the peak
};

struct Grid {
    std::string name;  // also the output file: summary_<name>.csv
    int repeats;       // runs per condition
    std::vector<Condition> conditions;
};

// The full study: main, band hold, push-up, false-peak and the settings sweeps.
// repeats: runs per condition in the main, hold, push-up and false-peak grids.
// sweep_repeats: runs per condition in the settings sweeps.
std::vector<Grid> full_study(int repeats, int sweep_repeats);

// A small version of every grid, for a check that finishes in seconds.
std::vector<Grid> quick_study(int repeats);

// The fixed engine settings the study sweeps over after the runs: a result is shown only if
// the recovery window is at least min_duration long and tau_se / tau is at most the cutoff.
inline constexpr double kMinDurations[] = {20.0, 30.0, 45.0, 60.0};
inline constexpr double kSeCutoffs[] = {0.2, 0.3, 0.4, 0.5};

const char* to_string(Kind kind);
const char* to_string(Shape shape);

}  // namespace medaid::study
