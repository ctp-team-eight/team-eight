#include "medaid/signal.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <string>
#include <vector>

#include "medaid/errors.hpp"

namespace medaid {

namespace {

// Median of a small working copy. nth_element is O(n), cheaper than sorting the window.
double median(std::vector<double>& values) {
    const std::size_t n = values.size();
    const std::size_t mid = n / 2;
    std::nth_element(values.begin(), values.begin() + static_cast<std::ptrdiff_t>(mid),
                     values.end());
    const double upper = values[mid];
    if (n % 2 == 1) {
        return upper;
    }
    // Even count: average the two middle values. The lower one is the largest value
    // in the first half, which nth_element left unsorted.
    const double lower =
        *std::max_element(values.begin(), values.begin() + static_cast<std::ptrdiff_t>(mid));
    return (lower + upper) / 2.0;
}

void require_finite(std::span<const double> values, const char* name) {
    for (double v : values) {
        if (!std::isfinite(v)) {
            throw InvalidSeriesError(std::string(name) + " must not contain NaN or infinite values");
        }
    }
}

void require_increasing(std::span<const double> t) {
    require_finite(t, "t");
    for (std::size_t i = 1; i < t.size(); ++i) {
        if (!(t[i] > t[i - 1])) {
            throw InvalidSeriesError("t must be strictly increasing");
        }
    }
}

}  // namespace

HampelResult hampel_filter(std::span<const double> y, std::size_t half_window, double n_sigmas,
                           double min_deviation) {
    if (half_window == 0) {
        throw InvalidSeriesError("half_window must be at least 1");
    }
    if (!(n_sigmas > 0.0) || !(min_deviation >= 0.0)) {
        throw InvalidSeriesError("n_sigmas must be positive and min_deviation not negative");
    }
    require_finite(y, "y");

    // For normal noise with standard deviation sigma, the difference of two readings has
    // standard deviation sigma * sqrt(2), and its median absolute value is 0.6745 times that.
    // So sigma = 1.4826 * median(|difference|) / sqrt(2).
    const double kDiffToSigma = 1.4826 / std::sqrt(2.0);

    HampelResult out{std::vector<double>(y.begin(), y.end()), 0};
    // With fewer readings than one full window there is not enough context to tell a
    // spike from a real change (in 60, 80, 80 the 60 would look like a spike), so leave
    // the readings alone.
    if (y.size() < 2 * half_window + 1) {
        return out;
    }
    std::vector<double> window;
    std::vector<double> deviations;
    for (std::size_t i = 0; i < y.size(); ++i) {
        // The window shrinks at the edges instead of inventing values beyond the data.
        const std::size_t lo = i >= half_window ? i - half_window : 0;
        const std::size_t hi = std::min(y.size(), i + half_window + 1);
        window.assign(y.begin() + static_cast<std::ptrdiff_t>(lo),
                      y.begin() + static_cast<std::ptrdiff_t>(hi));
        const double center = median(window);

        // The noise level comes from differences between neighbouring readings, not from
        // the spread around the median: during a steep but real climb (exercise) the values
        // in a window are far apart, which would make a spike look normal, while the
        // differences between neighbours stay small. The median ignores the two large
        // differences a spike itself causes.
        deviations.clear();
        for (std::size_t j = lo; j + 1 < hi; ++j) {
            deviations.push_back(std::abs(y[j + 1] - y[j]));
        }
        const double spread = kDiffToSigma * median(deviations);

        const double distance = std::abs(y[i] - center);
        if (distance > n_sigmas * spread && distance > min_deviation) {
            out.y[i] = center;  // filtered values come from the original y, never from out.y
            ++out.n_replaced;
        }
    }
    return out;
}

std::vector<std::size_t> split_at_gaps(std::span<const double> t, double max_gap) {
    if (!(max_gap > 0.0)) {
        throw InvalidSeriesError("max_gap must be positive");
    }
    require_increasing(t);

    std::vector<std::size_t> starts;
    if (t.empty()) {
        return starts;
    }
    starts.push_back(0);
    for (std::size_t i = 1; i < t.size(); ++i) {
        if (t[i] - t[i - 1] > max_gap) {
            starts.push_back(i);
        }
    }
    return starts;
}

std::vector<double> moving_average(std::span<const double> t, std::span<const double> y,
                                   double width, double max_gap) {
    if (t.size() != y.size()) {
        throw InvalidSeriesError("t and y must have the same length");
    }
    if (!(width > 0.0)) {
        throw InvalidSeriesError("width must be positive");
    }
    require_finite(y, "y");
    std::vector<std::size_t> starts = split_at_gaps(t, max_gap);
    starts.push_back(t.size());

    std::vector<double> out(y.size());
    const double half = width / 2.0;
    for (std::size_t s = 0; s + 1 < starts.size(); ++s) {
        // Two pointers sweep each segment once, so this is O(n), not O(n * window).
        std::size_t lo = starts[s];
        std::size_t hi = starts[s];
        double sum = 0.0;
        for (std::size_t i = starts[s]; i < starts[s + 1]; ++i) {
            while (hi < starts[s + 1] && t[hi] <= t[i] + half) {
                sum += y[hi++];
            }
            while (t[lo] < t[i] - half) {
                sum -= y[lo++];
            }
            out[i] = sum / static_cast<double>(hi - lo);
        }
    }
    return out;
}

}  // namespace medaid
