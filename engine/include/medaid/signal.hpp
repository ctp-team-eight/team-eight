#pragma once

#include <cstddef>
#include <span>
#include <vector>

namespace medaid {

// Readings from a wearable sensor: dense (about one a second) but noisy, with spikes when
// the sensor slips and gaps when it loses contact. These functions clean that up before
// any calculation. Like the rest of the engine they don't track units; the backend passes
// seconds and beats per minute.

struct HampelResult {
    std::vector<double> y;    // the readings, with spikes replaced by the local median
    std::size_t n_replaced;   // how many readings were replaced
};

// Hampel filter: compares each reading with the median of its neighbours (half_window on
// each side). A reading further than n_sigmas * noise from that median, and also further
// than min_deviation, is a spike and is replaced by the median.
//
// The noise level is estimated robustly from the median absolute difference between
// neighbouring readings, scaled to a standard deviation. The textbook Hampel filter uses
// the spread around the median (MAD) instead, but during a steep, real climb, such as
// exercise, that spread is large because of the climb itself, and a spike would slip
// through. Differences between neighbours stay small on a climb.
//
// min_deviation matters for integer sensors like heart rate: in a calm window every value
// can be equal, the spread is 0, and without a floor a 1 bpm change would count as a spike.
//
// With fewer than 2 * half_window + 1 readings nothing is replaced: there isn't enough
// context to tell a spike from a real change.
//
// Medians ignore a single wild value, which is why this beats a moving average here:
// a moving average would smear a spike over its neighbours instead of removing it.
//
// Throws InvalidSeriesError if y contains NaN or infinite values or half_window is 0.
HampelResult hampel_filter(std::span<const double> y, std::size_t half_window = 5,
                           double n_sigmas = 3.0, double min_deviation = 0.0);

// Splits readings where the time between two of them is longer than max_gap, such as when a
// strap loses skin contact. Returns the index where each segment starts; the first is 0.
// t must be strictly increasing, as clean_series returns it.
//
// Throws InvalidSeriesError if max_gap is not positive or t is not strictly increasing.
std::vector<std::size_t> split_at_gaps(std::span<const double> t, double max_gap);

// Centered moving average over a time window: each value becomes the mean of the readings
// within width / 2 before and after it. It never averages across a gap longer than max_gap,
// so readings on either side of a gap don't blend together.
//
// Throws InvalidSeriesError on bad input or a width that is not positive.
std::vector<double> moving_average(std::span<const double> t, std::span<const double> y,
                                   double width, double max_gap);

}  // namespace medaid
