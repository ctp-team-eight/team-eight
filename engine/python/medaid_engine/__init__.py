"""MedAid numerical engine. The calculations are implemented in C++ (see ../../src)."""

import numpy as np

from . import _core
from ._core import (
    ExponentialFit,
    ExposureSummary,
    InsufficientDataError,
    InvalidSeriesError,
    RecoveryOptions,
    RecoveryResult,
    RecoveryWindow,
    SegmentedExposure,
    SensorArtifactError,
)

__all__ = [
    "ExponentialFit",
    "ExposureSummary",
    "InsufficientDataError",
    "InvalidSeriesError",
    "RecoveryOptions",
    "RecoveryResult",
    "RecoveryWindow",
    "SegmentedExposure",
    "SensorArtifactError",
    "analyze_recovery",
    "average_between",
    "clean_series",
    "find_recovery",
    "fit_exponential_decay",
    "hampel_filter",
    "interpolate_linear",
    "moving_average",
    "split_at_gaps",
    "summarize_exposure",
    "summarize_exposure_with_gaps",
    "trapezoid",
]


def _as_array(values):
    # The C++ layer only accepts float64 arrays, so lists and integers convert here.
    return np.asarray(values, dtype=np.float64)


def clean_series(t, y):
    """Validate, sort and merge readings. Returns (t, y) as NumPy arrays."""
    return _core.clean_series(_as_array(t), _as_array(y))


def trapezoid(t, y):
    """Integrate y over a strictly increasing, possibly uneven t."""
    return _core.trapezoid(_as_array(t), _as_array(y))


def summarize_exposure(t, y, min_points=3):
    """Clean the readings, then return cumulative exposure and time-weighted average."""
    return _core.summarize_exposure(_as_array(t), _as_array(y), min_points)


def interpolate_linear(t, y, at):
    """Estimate y at time `at` with a straight line between readings."""
    return _core.interpolate_linear(_as_array(t), _as_array(y), at)


def average_between(t, y, start, end):
    """Time-weighted average of y between start and end."""
    return _core.average_between(_as_array(t), _as_array(y), start, end)


# ---- wearable signals and heart-rate recovery


def hampel_filter(y, half_window=5, n_sigmas=3.0, min_deviation=0.0):
    """Replace spikes with the local median. Returns (y, n_replaced)."""
    return _core.hampel_filter(_as_array(y), half_window, n_sigmas, min_deviation)


def split_at_gaps(t, max_gap):
    """Index where each stretch of readings between gaps longer than max_gap starts."""
    return _core.split_at_gaps(_as_array(t), max_gap)


def moving_average(t, y, width, max_gap):
    """Centered moving average over a time window, never across a gap."""
    return _core.moving_average(_as_array(t), _as_array(y), width, max_gap)


def summarize_exposure_with_gaps(t, y, max_gap, min_points=3):
    """Trapezoid rule within each stretch of readings, skipping gaps longer than max_gap."""
    return _core.summarize_exposure_with_gaps(_as_array(t), _as_array(y), max_gap, min_points)


def fit_exponential_decay(t, y, max_iterations=200, tolerance=1e-10):
    """Fit y = rest + amplitude * exp(-t / tau) with Levenberg-Marquardt."""
    return _core.fit_exponential_decay(_as_array(t), _as_array(y), max_iterations, tolerance)


def _options(overrides):
    options = RecoveryOptions()
    for name, value in overrides.items():
        if not hasattr(options, name):
            raise TypeError(f"unknown recovery option: {name}")
        setattr(options, name, value)
    return options


def find_recovery(t, y, **options):
    """The most recent exercise peak and the recovery window after it, or None.
    t in seconds and y in bpm with the default options; any RecoveryOptions field can be
    passed as a keyword."""
    return _core.find_recovery(_as_array(t), _as_array(y), _options(options))


def analyze_recovery(t, y, **options):
    """Find the most recent recovery and fit an exponential decay to it."""
    return _core.analyze_recovery(_as_array(t), _as_array(y), _options(options))
