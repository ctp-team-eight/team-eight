#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>
#include <nanobind/stl/optional.h>
#include <nanobind/stl/vector.h>

#include <algorithm>
#include <cstddef>
#include <span>
#include <vector>

#include "medaid/errors.hpp"
#include "medaid/fit.hpp"
#include "medaid/integrate.hpp"
#include "medaid/interpolate.hpp"
#include "medaid/recovery.hpp"
#include "medaid/series.hpp"
#include "medaid/signal.hpp"

namespace nb = nanobind;
using namespace nb::literals;

namespace {

using InputArray = nb::ndarray<const double, nb::ndim<1>, nb::c_contig, nb::device::cpu>;
using OutputArray = nb::ndarray<nb::numpy, double, nb::ndim<1>>;

std::span<const double> as_span(const InputArray& a) { return {a.data(), a.size()}; }

// Copies into a NumPy array that owns its memory, freed when Python is done with it.
OutputArray to_numpy(const std::vector<double>& values) {
    auto* data = new double[values.size()];
    std::copy(values.begin(), values.end(), data);
    nb::capsule owner(data, [](void* p) noexcept { delete[] static_cast<double*>(p); });
    return OutputArray(data, {values.size()}, owner);
}

}  // namespace

NB_MODULE(_core, m) {
    m.doc() = "MedAid numerical engine (C++ core)";

    nb::exception<medaid::InvalidSeriesError>(m, "InvalidSeriesError", PyExc_ValueError);
    nb::exception<medaid::InsufficientDataError>(m, "InsufficientDataError", PyExc_ValueError);
    nb::exception<medaid::SensorArtifactError>(m, "SensorArtifactError", PyExc_ValueError);

    nb::class_<medaid::ExposureSummary>(m, "ExposureSummary")
        .def_ro("n_points", &medaid::ExposureSummary::n_points)
        .def_ro("duration", &medaid::ExposureSummary::duration)
        .def_ro("cumulative", &medaid::ExposureSummary::cumulative)
        .def_ro("time_weighted_average", &medaid::ExposureSummary::time_weighted_average);

    m.def(
        "clean_series",
        [](InputArray t, InputArray y) {
            const medaid::Series series = medaid::clean_series(as_span(t), as_span(y));
            return nb::make_tuple(to_numpy(series.t), to_numpy(series.y));
        },
        "t"_a, "y"_a, "Validate, sort and merge readings. Returns (t, y).");

    m.def(
        "trapezoid",
        [](InputArray t, InputArray y) { return medaid::trapezoid(as_span(t), as_span(y)); },
        "t"_a, "y"_a, "Integrate y over a strictly increasing, possibly uneven t.");

    m.def(
        "summarize_exposure",
        [](InputArray t, InputArray y, std::size_t min_points) {
            return medaid::summarize_exposure(as_span(t), as_span(y), min_points);
        },
        "t"_a, "y"_a, "min_points"_a = medaid::kDefaultMinPoints,
        "Clean the readings, then return cumulative exposure and time-weighted average.");

    m.def(
        "interpolate_linear",
        [](InputArray t, InputArray y, double at) {
            return medaid::interpolate_linear(as_span(t), as_span(y), at);
        },
        "t"_a, "y"_a, "at"_a, "Estimate y at time `at` with a straight line between readings.");

    m.def(
        "average_between",
        [](InputArray t, InputArray y, double start, double end) {
            return medaid::average_between(as_span(t), as_span(y), start, end);
        },
        "t"_a, "y"_a, "start"_a, "end"_a, "Time-weighted average of y between start and end.");

    // ---- wearable signals and heart-rate recovery

    nb::class_<medaid::SegmentedExposure>(m, "SegmentedExposure")
        .def_ro("n_points", &medaid::SegmentedExposure::n_points)
        .def_ro("n_segments", &medaid::SegmentedExposure::n_segments)
        .def_ro("duration", &medaid::SegmentedExposure::duration)
        .def_ro("span", &medaid::SegmentedExposure::span)
        .def_ro("cumulative", &medaid::SegmentedExposure::cumulative)
        .def_ro("time_weighted_average", &medaid::SegmentedExposure::time_weighted_average);

    nb::class_<medaid::ExponentialFit>(m, "ExponentialFit")
        .def_ro("rest", &medaid::ExponentialFit::rest)
        .def_ro("amplitude", &medaid::ExponentialFit::amplitude)
        .def_ro("tau", &medaid::ExponentialFit::tau)
        .def_ro("rest_se", &medaid::ExponentialFit::rest_se)
        .def_ro("amplitude_se", &medaid::ExponentialFit::amplitude_se)
        .def_ro("tau_se", &medaid::ExponentialFit::tau_se)
        .def_ro("r_squared", &medaid::ExponentialFit::r_squared)
        .def_ro("rmse", &medaid::ExponentialFit::rmse)
        .def_ro("n_points", &medaid::ExponentialFit::n_points)
        .def_ro("iterations", &medaid::ExponentialFit::iterations)
        .def_ro("converged", &medaid::ExponentialFit::converged)
        .def("at", &medaid::exponential_decay_at, "t"_a, "The fitted curve at time t.");

    nb::class_<medaid::RecoveryOptions>(m, "RecoveryOptions")
        .def(nb::init<>())
        .def_rw("hampel_half_window", &medaid::RecoveryOptions::hampel_half_window)
        .def_rw("hampel_sigmas", &medaid::RecoveryOptions::hampel_sigmas)
        .def_rw("hampel_min_deviation", &medaid::RecoveryOptions::hampel_min_deviation)
        .def_rw("max_gap", &medaid::RecoveryOptions::max_gap)
        .def_rw("smooth_width", &medaid::RecoveryOptions::smooth_width)
        .def_rw("peak_halfwidth", &medaid::RecoveryOptions::peak_halfwidth)
        .def_rw("lookback", &medaid::RecoveryOptions::lookback)
        .def_rw("min_rise", &medaid::RecoveryOptions::min_rise)
        .def_rw("rebound", &medaid::RecoveryOptions::rebound)
        .def_rw("max_fit_gap", &medaid::RecoveryOptions::max_fit_gap)
        .def_rw("min_duration", &medaid::RecoveryOptions::min_duration)
        .def_rw("max_duration", &medaid::RecoveryOptions::max_duration)
        .def_rw("hrr_at", &medaid::RecoveryOptions::hrr_at)
        .def_rw("artifact_window", &medaid::RecoveryOptions::artifact_window)
        .def_rw("artifact_drop", &medaid::RecoveryOptions::artifact_drop);

    nb::class_<medaid::RecoveryWindow>(m, "RecoveryWindow")
        .def_ro("peak_index", &medaid::RecoveryWindow::peak_index)
        .def_ro("end_index", &medaid::RecoveryWindow::end_index)
        .def_ro("peak_time", &medaid::RecoveryWindow::peak_time)
        .def_ro("peak_value", &medaid::RecoveryWindow::peak_value)
        .def_ro("duration", &medaid::RecoveryWindow::duration)
        .def_ro("at_start", &medaid::RecoveryWindow::at_start);

    nb::class_<medaid::RecoveryResult>(m, "RecoveryResult")
        .def_ro("window", &medaid::RecoveryResult::window)
        .def_ro("fit", &medaid::RecoveryResult::fit)
        .def_ro("hrr", &medaid::RecoveryResult::hrr)
        .def_ro("hrr_observed", &medaid::RecoveryResult::hrr_observed)
        .def_ro("n_spikes_removed", &medaid::RecoveryResult::n_spikes_removed)
        .def_ro("n_segments", &medaid::RecoveryResult::n_segments);

    m.def(
        "hampel_filter",
        [](InputArray y, std::size_t half_window, double n_sigmas, double min_deviation) {
            const medaid::HampelResult h =
                medaid::hampel_filter(as_span(y), half_window, n_sigmas, min_deviation);
            return nb::make_tuple(to_numpy(h.y), h.n_replaced);
        },
        "y"_a, "half_window"_a = 5, "n_sigmas"_a = 3.0, "min_deviation"_a = 0.0,
        "Replace spikes with the local median. Returns (y, n_replaced).");

    m.def(
        "split_at_gaps",
        [](InputArray t, double max_gap) { return medaid::split_at_gaps(as_span(t), max_gap); },
        "t"_a, "max_gap"_a, "Index where each stretch of readings between gaps starts.");

    m.def(
        "moving_average",
        [](InputArray t, InputArray y, double width, double max_gap) {
            return to_numpy(medaid::moving_average(as_span(t), as_span(y), width, max_gap));
        },
        "t"_a, "y"_a, "width"_a, "max_gap"_a, "Centered moving average that never crosses a gap.");

    m.def(
        "summarize_exposure_with_gaps",
        [](InputArray t, InputArray y, double max_gap, std::size_t min_points) {
            return medaid::summarize_exposure_with_gaps(as_span(t), as_span(y), max_gap, min_points);
        },
        "t"_a, "y"_a, "max_gap"_a, "min_points"_a = medaid::kDefaultMinPoints,
        "Trapezoid rule within each stretch of readings, skipping gaps longer than max_gap.");

    m.def(
        "fit_exponential_decay",
        [](InputArray t, InputArray y, std::size_t max_iterations, double tolerance) {
            return medaid::fit_exponential_decay(as_span(t), as_span(y), max_iterations, tolerance);
        },
        "t"_a, "y"_a, "max_iterations"_a = 200, "tolerance"_a = 1e-10,
        "Fit y = rest + amplitude * exp(-t / tau) with Levenberg-Marquardt.");

    m.def(
        "find_recovery",
        [](InputArray t, InputArray y, const medaid::RecoveryOptions& options) {
            return medaid::find_recovery(as_span(t), as_span(y), options);
        },
        "t"_a, "y"_a, "options"_a = medaid::RecoveryOptions{},
        "The most recent exercise peak and the recovery window after it, or None.");

    m.def(
        "analyze_recovery",
        [](InputArray t, InputArray y, const medaid::RecoveryOptions& options) {
            return medaid::analyze_recovery(as_span(t), as_span(y), options);
        },
        "t"_a, "y"_a, "options"_a = medaid::RecoveryOptions{},
        "Find the most recent recovery and fit an exponential decay to it.");
}
