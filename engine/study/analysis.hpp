#pragma once

// One run of the study (simulate a session, give it to the real engine, compare with the
// truth) and the summary of many runs of one condition.

#include <cstdint>
#include <span>
#include <string>
#include <vector>

#include "grid.hpp"
#include "simulator.hpp"

namespace medaid::study {

// What the engine did with one session.
enum class Status {
    ok,                 // fitted, converged, tau plausible and its standard error finite
    insufficient_data,  // a peak, but too little or not falling recovery to fit (normal)
    no_peak,            // the engine found no exercise peak
    not_converged,      // a fit came back, but it didn't converge or tau is implausible
    invalid,            // the engine reported invalid input: a bug, never expected
    artifact,           // refused: the readings fall faster than a heart can slow down
};
const char* to_string(Status status);

// The engine is run with min_duration this short, and longer min_duration settings are
// applied afterwards from the window length. (min_duration only decides whether to fit, not
// how, so this gives the same answer as rerunning with each setting.)
inline constexpr double kFitFrom = 10.0;
// The backend never shows a tau longer than this (MAX_TAU_SECONDS in live.py).
inline constexpr double kMaxTau = 600.0;

struct RunResult {
    std::uint64_t seed;
    TrueValues truth;
    Status status;
    double window_s;     // length of the recovery window; NaN without a peak
    double peak_offset;  // detected peak time minus true exercise end; NaN without a peak
    double tau;          // the remaining fields are NaN unless status is ok or not_converged
    double tau_se;
    double hrr;
    double hrr_observed; // NaN if the engine couldn't measure it (no reading near 60 s)
    double rmse;
    int iterations;
};

// Simulates one session and analyzes it with the real engine. Never throws: the engine's
// exceptions become a status, because an exception must not escape a parallel loop.
RunResult run_one(const Condition& condition, std::uint64_t seed);

// Would the backend show this result with these settings?
bool shown(const RunResult& r, double min_duration, double se_cutoff);

// CSV output. Every number is written with a fixed format, so files compare byte for byte.
std::string summary_header();
// One line per (min_duration, se_cutoff) combination for one condition.
std::string summary_rows(const std::string& grid, int condition_index, const Condition& c,
                         std::span<const RunResult> runs);
std::string run_header();
std::string run_row(const std::string& grid, int condition_index, int repeat, const Condition& c,
                    const RunResult& r);

}  // namespace medaid::study
