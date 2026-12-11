#pragma once

#include <cstddef>
#include <optional>
#include <span>

#include "medaid/fit.hpp"

namespace medaid {

// Heart-rate recovery: how fast the heart rate falls after exercise stops. A fast fall
// reflects a healthy parasympathetic ("rest and digest") nervous system; a fall of 12 bpm
// or less in the first minute was linked to higher mortality (Cole et al., NEJM, 1999).
//
// The defaults assume t in seconds and y in beats per minute.
struct RecoveryOptions {
    // Cleaning
    std::size_t hampel_half_window = 5;  // readings on each side
    double hampel_sigmas = 3.0;
    double hampel_min_deviation = 10.0;  // bpm: smaller jumps are never called spikes
    double max_gap = 10.0;               // s: a longer silence means the strap lost contact
    double smooth_width = 5.0;           // s: moving average used to find the peak

    // Finding the exercise peak
    double peak_halfwidth = 15.0;  // s: the peak is the highest point within this distance
    double lookback = 180.0;       // s: how far back to look for the valley before a peak
    double min_rise = 15.0;        // bpm: the peak must rise this far above that valley

    // The recovery window after the peak
    double rebound = 8.0;        // bpm: a rise this far above the lowest point so far
                                 // means a new bout of exercise, which ends the window
    double max_fit_gap = 30.0;   // s: the window continues across shorter gaps. Unlike the
                                 // trapezoid rule, a curve fit doesn't need continuous data:
                                 // it only uses the readings that exist, so it invents nothing.
    double min_duration = 30.0;  // s of recovery needed before fitting
    double max_duration = 180.0; // s: the classic recovery tests look at 1-3 minutes
    double hrr_at = 60.0;        // s: heart-rate recovery is the drop after this long

    // Refusing sensor artifacts: if, after the peak, the smoothed readings fall more than
    // artifact_drop within artifact_window seconds, no result is given. Chosen with the
    // recovery study (study/README.md): real recoveries, even the fastest, are refused less
    // than 1% of the time, while 30 bpm push-up artifacts are caught 93-98% of the time.
    double artifact_window = 5.0;  // s
    double artifact_drop = 27.0;   // bpm
};

// Where the most recent recovery is. Indices refer to the readings after clean_series.
struct RecoveryWindow {
    std::size_t peak_index;
    std::size_t end_index;  // one past the last reading of the window
    double peak_time;
    double peak_value;      // smoothed, so one noisy reading can't set the peak
    double duration;        // time from the peak to the last reading in the window
    bool at_start;          // the recording (or the stretch after a gap longer than
                            // max_fit_gap) starts at this peak,
                            // so the climb wasn't recorded and the real peak may have been
                            // earlier and higher
};

struct RecoveryResult {
    RecoveryWindow window;
    ExponentialFit fit;        // fitted with t = seconds since the peak
    double hrr;                // drop after hrr_at according to the fitted curve
    std::optional<double> hrr_observed;  // same, measured from the smoothed readings, once
                                         // there is a real reading near hrr_at (within max_gap / 2)
    std::size_t n_spikes_removed;
    std::size_t n_segments;    // stretches of readings between gaps, in the whole series
};

// Finds the most recent exercise peak and the recovery window after it. Returns nothing if
// there is no peak yet, such as when the person has only been resting. The window can be
// shorter than min_duration while the recovery is still under way.
//
// Steps: clean_series, Hampel filter for spikes, moving average, then the latest reading
// that is the highest within peak_halfwidth and has a prominence of at least min_rise: it
// rises that far above the lowest reading between it and the last higher reading (or the
// start of the lookback). If the recording starts at the peak, so no climb was recorded,
// the fall after it must be at least min_rise instead, and the window is marked at_start.
//
// Throws InvalidSeriesError on bad input.
std::optional<RecoveryWindow> find_recovery(std::span<const double> t, std::span<const double> y,
                                            const RecoveryOptions& options = {});

// find_recovery, then fit_exponential_decay on the cleaned readings in the window.
//
// Throws InvalidSeriesError on bad input, InsufficientDataError if there is no peak, the
// window is shorter than min_duration, or the readings in it don't fall, and
// SensorArtifactError if the readings in the window fall faster than a heart can slow down
// (see artifact_window and artifact_drop).
RecoveryResult analyze_recovery(std::span<const double> t, std::span<const double> y,
                                const RecoveryOptions& options = {});

}  // namespace medaid
