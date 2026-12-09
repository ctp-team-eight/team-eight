#pragma once

#include <cstddef>
#include <span>

namespace medaid {

inline constexpr std::size_t kDefaultMinPoints = 3;

struct ExposureSummary {
    std::size_t n_points;          // readings left after cleaning
    double duration;               // last t minus first t
    double cumulative;             // integral of y over t, in y-units * t-units
    double time_weighted_average;  // cumulative / duration
};

// Trapezoid rule on an uneven grid: the sum of (t[i+1] - t[i]) * (y[i] + y[i+1]) / 2.
//
// t must be finite and strictly increasing, and y must be finite.
// Throws InvalidSeriesError otherwise, or if there are fewer than 2 points.
double trapezoid(std::span<const double> t, std::span<const double> y);

// Cleans the readings, then calculates exposure with the trapezoid rule.
//
// Throws InvalidSeriesError on bad input, and InsufficientDataError if fewer
// than min_points readings remain after cleaning.
ExposureSummary summarize_exposure(std::span<const double> t, std::span<const double> y,
                                   std::size_t min_points = kDefaultMinPoints);

// Like summarize_exposure, but for sensor readings that can have gaps (a strap that lost
// skin contact). The trapezoid rule runs inside each stretch of readings and skips any gap
// longer than max_gap, instead of drawing a straight line across it and counting data that
// was never measured. duration is the time actually covered by readings.
struct SegmentedExposure {
    std::size_t n_points;          // readings left after cleaning
    std::size_t n_segments;        // stretches of readings between gaps
    double duration;               // time covered by readings, gaps left out
    double span;                   // last t minus first t, gaps included
    double cumulative;             // integral of y over the covered time
    double time_weighted_average;  // cumulative / duration
};

// Throws InvalidSeriesError on bad input or a max_gap that is not positive, and
// InsufficientDataError if fewer than min_points readings remain or no time is covered.
SegmentedExposure summarize_exposure_with_gaps(std::span<const double> t,
                                               std::span<const double> y, double max_gap,
                                               std::size_t min_points = kDefaultMinPoints);

// Time-weighted average of y between start and end, such as one calendar year.
// Estimates y at start and end with linear interpolation, keeps the real readings
// between them, then uses the trapezoid rule.
//
// Throws InvalidSeriesError if start >= end or the range goes outside the readings,
// and InsufficientDataError if fewer than 2 readings remain after cleaning.
double average_between(std::span<const double> t, std::span<const double> y, double start,
                       double end);

}  // namespace medaid
