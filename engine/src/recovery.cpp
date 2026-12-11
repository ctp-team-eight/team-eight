#include "medaid/recovery.hpp"

#include <algorithm>
#include <cstddef>
#include <limits>
#include <string>
#include <vector>

#include "medaid/errors.hpp"
#include "medaid/interpolate.hpp"
#include "medaid/series.hpp"
#include "medaid/signal.hpp"

namespace medaid {

namespace {

// The readings after each cleaning step, shared by find_recovery and analyze_recovery.
struct Prepared {
    Series series;                // sorted, same-time readings merged
    std::vector<double> despiked; // after the Hampel filter
    std::vector<double> smooth;   // after the moving average
    std::size_t n_spikes_removed;
};

Prepared prepare(std::span<const double> t, std::span<const double> y,
                 const RecoveryOptions& o) {
    Prepared p;
    p.series = clean_series(t, y);
    HampelResult h = hampel_filter(p.series.y, o.hampel_half_window, o.hampel_sigmas,
                                   o.hampel_min_deviation);
    p.despiked = std::move(h.y);
    p.n_spikes_removed = h.n_replaced;
    p.smooth = moving_average(p.series.t, p.despiked, o.smooth_width, o.max_gap);
    return p;
}

// The largest fall of the smoothed readings within `window` seconds, between readings of
// the recovery window [first, last). Pairs of readings more than 2 s further apart than
// `window` are skipped: there is a gap between them, and a fall across a gap is not a fall
// anyone observed.
double fastest_fall(const Prepared& p, std::size_t first, std::size_t last, double window) {
    constexpr double kGapTolerance = 2.0;  // s
    const std::vector<double>& t = p.series.t;
    const std::vector<double>& s = p.smooth;
    double largest = 0.0;
    std::size_t j = first;
    for (std::size_t i = first; i < last; ++i) {
        j = std::max(j, i);
        while (j < last && t[j] < t[i] + window) {
            ++j;
        }
        if (j >= last) {
            break;
        }
        if (t[j] - t[i] <= window + kGapTolerance) {
            largest = std::max(largest, s[i] - s[j]);
        }
    }
    return largest;
}

void check_options(const RecoveryOptions& o) {
    if (!(o.peak_halfwidth > 0.0 && o.lookback > 0.0 && o.min_rise > 0.0 && o.rebound > 0.0 &&
          o.max_fit_gap > 0.0 && o.artifact_window > 0.0 && o.artifact_drop > 0.0 &&
          o.min_duration > 0.0 && o.max_duration >= o.min_duration && o.hrr_at > 0.0)) {
        throw InvalidSeriesError("recovery options must be positive, with max_duration >= min_duration");
    }
}

std::optional<RecoveryWindow> locate(const Prepared& p, const RecoveryOptions& o) {
    const std::vector<double>& t = p.series.t;
    const std::vector<double>& s = p.smooth;
    const std::size_t n = t.size();

    // Walk backwards, so the first peak found is the most recent one.
    for (std::size_t i = n; i-- > 0;) {
        // The highest point nearby. Ties go to the latest reading, which is where the
        // heart rate starts to fall after a flat top.
        bool is_peak = true;
        for (std::size_t j = i; j-- > 0 && t[i] - t[j] <= o.peak_halfwidth;) {
            if (s[j] > s[i]) {
                is_peak = false;
                break;
            }
        }
        for (std::size_t j = i + 1; is_peak && j < n && t[j] - t[i] <= o.peak_halfwidth; ++j) {
            if (s[j] >= s[i]) {
                is_peak = false;
            }
        }
        if (!is_peak) {
            continue;
        }

        // Where the recording before this reading starts: the beginning of the data, or the
        // end of the last gap longer than max_fit_gap (the strap was off long enough for
        // anything to happen). Shorter gaps count as continuous, as in the recovery window.
        std::size_t start = i;
        while (start > 0 && t[start] - t[start - 1] <= o.max_fit_gap) {
            --start;
        }

        // The window runs until max_duration, a gap longer than max_fit_gap, or the start of
        // the next bout.
        std::size_t end = i + 1;
        double lowest = s[i];
        while (end < n && t[end] - t[i] <= o.max_duration && t[end] - t[end - 1] <= o.max_fit_gap) {
            if (s[end] > lowest + o.rebound) {
                break;
            }
            lowest = std::min(lowest, s[end]);
            ++end;
        }

        // Prominence: it must rise at least min_rise above the lowest point before it.
        // Look back only until the heart rate was higher than this peak (or lookback runs
        // out), so a small bump during a slow recovery, still far above the resting rate,
        // never counts as a new bout of exercise.
        //
        // If the recording starts at the peak (someone exercised, then connected the strap),
        // there is no climb to see. Then the peak counts if the heart rate falls at least
        // min_rise after it, and at_start says the real peak may have been earlier.
        const bool at_start = t[i] - t[start] < o.peak_halfwidth;
        double valley = s[i];
        for (std::size_t j = i; j-- > start && t[i] - t[j] <= o.lookback && s[j] <= s[i];) {
            valley = std::min(valley, s[j]);
        }
        const double prominence = at_start ? s[i] - lowest : s[i] - valley;
        if (prominence < o.min_rise) {
            continue;
        }
        return RecoveryWindow{i, end, t[i], s[i], t[end - 1] - t[i], at_start};
    }
    return std::nullopt;
}

}  // namespace

std::optional<RecoveryWindow> find_recovery(std::span<const double> t, std::span<const double> y,
                                            const RecoveryOptions& options) {
    check_options(options);
    return locate(prepare(t, y, options), options);
}

RecoveryResult analyze_recovery(std::span<const double> t, std::span<const double> y,
                                const RecoveryOptions& options) {
    check_options(options);
    const Prepared p = prepare(t, y, options);
    const std::optional<RecoveryWindow> window = locate(p, options);
    if (!window) {
        throw InsufficientDataError("no exercise peak yet");
    }
    if (window->duration < options.min_duration) {
        throw InsufficientDataError("need " + std::to_string(options.min_duration) +
                                    " s of recovery after the peak, have " +
                                    std::to_string(window->duration));
    }

    // A heart slows down fast after exercise, but not by artifact_drop bpm within
    // artifact_window seconds: a fall like that is the sensor moving, and any result from
    // these readings would be wrong.
    if (fastest_fall(p, window->peak_index, window->end_index, options.artifact_window) >
        options.artifact_drop) {
        throw SensorArtifactError("the readings fall faster than a heart can slow down");
    }

    // Fit the despiked readings, not the smoothed ones: smoothing would blunt the peak and
    // make the fall look slower than it is. Time restarts at 0 at the peak.
    std::vector<double> fit_t;
    std::vector<double> fit_y;
    for (std::size_t k = window->peak_index; k < window->end_index; ++k) {
        fit_t.push_back(p.series.t[k] - window->peak_time);
        fit_y.push_back(p.despiked[k]);
    }
    const ExponentialFit fit = fit_exponential_decay(fit_t, fit_y);

    // Measured drop: only if a real reading lies close to the hrr_at mark, so the value
    // never comes from a straight line drawn across a gap.
    std::optional<double> observed;
    const double target = window->peak_time + options.hrr_at;
    if (window->duration >= options.hrr_at) {
        const std::span<const double> wt(p.series.t.data() + window->peak_index,
                                         window->end_index - window->peak_index);
        const std::span<const double> ws(p.smooth.data() + window->peak_index, wt.size());
        const auto after = std::lower_bound(wt.begin(), wt.end(), target);
        double nearest = std::numeric_limits<double>::infinity();
        if (after != wt.end()) {
            nearest = *after - target;
        }
        if (after != wt.begin()) {
            nearest = std::min(nearest, target - *(after - 1));
        }
        if (nearest <= options.max_gap / 2.0) {
            observed = window->peak_value - interpolate_linear(wt, ws, target);
        }
    }

    return RecoveryResult{
        *window,
        fit,
        exponential_decay_at(fit, 0.0) - exponential_decay_at(fit, options.hrr_at),
        observed,
        p.n_spikes_removed,
        split_at_gaps(p.series.t, options.max_gap).size(),
    };
}

}  // namespace medaid
