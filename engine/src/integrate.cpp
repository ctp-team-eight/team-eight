#include "medaid/integrate.hpp"

#include <cmath>
#include <string>
#include <vector>

#include "medaid/errors.hpp"
#include "medaid/interpolate.hpp"
#include "medaid/series.hpp"
#include "medaid/signal.hpp"

namespace medaid {

double trapezoid(std::span<const double> t, std::span<const double> y) {
    if (t.size() != y.size()) {
        throw InvalidSeriesError("t and y must have the same length");
    }
    if (t.size() < 2) {
        throw InvalidSeriesError("trapezoid needs at least 2 points");
    }

    double total = 0.0;
    for (std::size_t i = 0; i < t.size(); ++i) {
        if (!std::isfinite(t[i]) || !std::isfinite(y[i])) {
            throw InvalidSeriesError("t and y must not contain NaN or infinite values");
        }
        if (i == 0) {
            continue;
        }
        const double gap = t[i] - t[i - 1];
        if (gap <= 0.0) {
            throw InvalidSeriesError("t must be strictly increasing");
        }
        total += gap * (y[i - 1] + y[i]) / 2.0;
    }
    return total;
}

ExposureSummary summarize_exposure(std::span<const double> t, std::span<const double> y,
                                   std::size_t min_points) {
    const Series series = clean_series(t, y);

    // At least 2 points are always needed, because one point has no duration.
    if (series.t.size() < min_points || series.t.size() < 2) {
        throw InsufficientDataError("need at least " + std::to_string(min_points) +
                                    " readings at different times, got " +
                                    std::to_string(series.t.size()));
    }

    const double cumulative = trapezoid(series.t, series.y);
    const double duration = series.t.back() - series.t.front();
    return ExposureSummary{series.t.size(), duration, cumulative, cumulative / duration};
}

SegmentedExposure summarize_exposure_with_gaps(std::span<const double> t,
                                               std::span<const double> y, double max_gap,
                                               std::size_t min_points) {
    const Series series = clean_series(t, y);
    if (series.t.size() < min_points || series.t.size() < 2) {
        throw InsufficientDataError("need at least " + std::to_string(min_points) +
                                    " readings at different times, got " +
                                    std::to_string(series.t.size()));
    }

    std::vector<std::size_t> starts = split_at_gaps(series.t, max_gap);
    const std::size_t n_segments = starts.size();
    starts.push_back(series.t.size());

    double cumulative = 0.0;
    double duration = 0.0;
    for (std::size_t s = 0; s + 1 < starts.size(); ++s) {
        const std::size_t first = starts[s];
        const std::size_t count = starts[s + 1] - first;
        if (count < 2) {
            continue;  // one reading alone covers no time
        }
        const std::span<const double> seg_t(series.t.data() + first, count);
        const std::span<const double> seg_y(series.y.data() + first, count);
        cumulative += trapezoid(seg_t, seg_y);
        duration += seg_t.back() - seg_t.front();
    }
    if (duration <= 0.0) {
        throw InsufficientDataError("no two readings are close enough together to cover any time");
    }
    return SegmentedExposure{series.t.size(), n_segments, duration,
                             series.t.back() - series.t.front(), cumulative,
                             cumulative / duration};
}

double average_between(std::span<const double> t, std::span<const double> y, double start,
                       double end) {
    if (!(start < end)) {
        throw InvalidSeriesError("start must be before end");
    }

    const Series series = clean_series(t, y);
    if (series.t.size() < 2) {
        throw InsufficientDataError("need at least 2 readings at different times");
    }

    std::vector<double> clipped_t{start};
    std::vector<double> clipped_y{interpolate_linear(series.t, series.y, start)};
    for (std::size_t i = 0; i < series.t.size(); ++i) {
        if (series.t[i] > start && series.t[i] < end) {
            clipped_t.push_back(series.t[i]);
            clipped_y.push_back(series.y[i]);
        }
    }
    clipped_t.push_back(end);
    clipped_y.push_back(interpolate_linear(series.t, series.y, end));

    return trapezoid(clipped_t, clipped_y) / (end - start);
}

}  // namespace medaid
