"""Checks the wearable-signal and heart-rate-recovery methods against SciPy and NumPy."""

import numpy as np
import pytest
from scipy.integrate import trapezoid as scipy_trapezoid
from scipy.optimize import curve_fit

import medaid_engine as engine


def decay(t, rest, amplitude, tau):
    return rest + amplitude * np.exp(-t / tau)


def session(rng, rest=70.0, peak=130.0, tau=35.0, rest_s=60, exercise_s=40, recovery_s=150,
            noise=1.5):
    """Rest, a linear climb, then an exponential recovery, one reading a second."""
    y = np.concatenate([
        np.full(rest_s, rest),
        rest + (peak - rest) * np.arange(1, exercise_s + 1) / exercise_s,
        decay(np.arange(1, recovery_s + 1), rest, peak - rest, tau),
    ])
    return np.arange(y.size, dtype=float), y + rng.normal(0, noise, y.size)


# ---------------------------------------------------------------- curve fit vs SciPy


@pytest.mark.parametrize("tau,noise,length", [
    (38.0, 2.0, 150), (15.0, 1.0, 90), (60.0, 3.0, 180), (40.0, 2.0, 30),
])
def test_fit_matches_scipy_curve_fit(tau, noise, length):
    rng = np.random.default_rng(int(tau * 10 + length))
    t = np.arange(length, dtype=float)
    y = decay(t, 72.0, 55.0, tau) + rng.normal(0, noise, length)

    ours = engine.fit_exponential_decay(t, y)
    (rest, amplitude, tau_s), cov = curve_fit(decay, t, y, p0=(y.min(), np.ptp(y), length / 3))
    se = np.sqrt(np.diag(cov))

    # Both minimise the same sum of squares, so they must land on the same answer.
    assert ours.converged
    assert ours.rest == pytest.approx(rest, rel=1e-5)
    assert ours.amplitude == pytest.approx(amplitude, rel=1e-5)
    assert ours.tau == pytest.approx(tau_s, rel=1e-5)
    # Same covariance formula as curve_fit: sigma^2 * (J^T J)^-1 with n - 3 degrees of freedom.
    assert ours.rest_se == pytest.approx(se[0], rel=1e-3)
    assert ours.amplitude_se == pytest.approx(se[1], rel=1e-3)
    assert ours.tau_se == pytest.approx(se[2], rel=1e-3)
    residuals = y - decay(t, rest, amplitude, tau_s)
    assert ours.rmse == pytest.approx(np.sqrt(np.mean(residuals ** 2)), rel=1e-5)
    assert ours.r_squared == pytest.approx(1 - residuals @ residuals / np.sum((y - y.mean()) ** 2),
                                           rel=1e-6)


def test_fit_error_bars_are_honest():
    """Over many noisy recoveries, the true tau should fall within +-2 standard errors
    about 95% of the time. If the error bars were too small, this would be much lower."""
    rng = np.random.default_rng(2026)
    t = np.arange(120, dtype=float)
    inside, errors = 0, []
    for _ in range(300):
        fit = engine.fit_exponential_decay(t, decay(t, 70.0, 50.0, 35.0) + rng.normal(0, 2.5, t.size))
        inside += abs(fit.tau - 35.0) <= 2 * fit.tau_se
        errors.append(abs(fit.tau - 35.0) / 35.0)
    assert 0.90 <= inside / 300 <= 0.99
    assert np.median(errors) < 0.05


def test_fit_reports_when_the_data_is_too_short_to_pin_tau_down():
    """35 s of a recovery with tau = 80 s, plus noise, is close to a straight line, so tau
    can't be pinned down yet. The engine finds the same least-squares minimum as SciPy and
    reports a standard error larger than half of tau, which the backend treats as
    "keep measuring" instead of a result."""
    rng = np.random.default_rng(0)
    t = np.arange(35.0)
    y = np.round(decay(t, 70.0, 16.0, 80.0) + rng.normal(0, 1.0, t.size))
    ours = engine.fit_exponential_decay(t, y)
    (_, _, tau_s), _ = curve_fit(decay, t, y, p0=(y.min(), np.ptp(y), 12), maxfev=20000)
    assert ours.converged and ours.tau == pytest.approx(tau_s, rel=1e-4)
    assert ours.tau_se > 0.5 * ours.tau


def test_fit_rejects_readings_that_do_not_fall():
    t = np.arange(20, dtype=float)
    with pytest.raises(engine.InsufficientDataError):
        engine.fit_exponential_decay(t, np.full(20, 70.0))
    with pytest.raises(engine.InsufficientDataError):
        engine.fit_exponential_decay(t, 120 - 50 * np.exp(-t / 10))


# ---------------------------------------------------------------- cleaning vs NumPy


def reference_hampel(y, k, n_sigmas, min_deviation):
    out, replaced = y.copy(), 0
    if y.size < 2 * k + 1:
        return out, 0
    for i in range(y.size):
        window = y[max(0, i - k): i + k + 1]
        center = np.median(window)
        spread = 1.4826 / np.sqrt(2) * np.median(np.abs(np.diff(window)))
        distance = abs(y[i] - center)
        if distance > n_sigmas * spread and distance > min_deviation:
            out[i], replaced = center, replaced + 1
    return out, replaced


def test_hampel_matches_a_numpy_reference():
    rng = np.random.default_rng(5)
    for _ in range(20):
        y = np.round(rng.normal(80, 3, 200))
        spikes = rng.choice(200, 6, replace=False)
        y[spikes] += rng.choice([-1, 1], 6) * rng.uniform(25, 60, 6)
        expected, n_expected = reference_hampel(y, 5, 3.0, 10.0)
        got, n_got = engine.hampel_filter(y, 5, 3.0, 10.0)
        assert n_got == n_expected
        np.testing.assert_allclose(got, expected)


def test_hampel_catches_a_spike_during_a_steep_climb():
    """A climb of 3 bpm a second makes the values in a window far apart. A spike there must
    still be caught, and the climb itself must be left alone."""
    y = np.concatenate([np.full(15, 72.0), 72 + 3 * np.arange(1, 21)])
    y[17] += 50
    cleaned, n = engine.hampel_filter(y, 5, 3.0, 10.0)
    assert n == 1
    assert cleaned[17] == pytest.approx(81, abs=4)
    np.testing.assert_array_equal(np.delete(cleaned, 17), np.delete(y, 17))


def test_moving_average_matches_a_numpy_reference():
    rng = np.random.default_rng(6)
    t = np.cumsum(rng.uniform(0.5, 1.5, 300))
    t[150:] += 40.0  # one long gap
    y = rng.normal(90, 10, 300)
    got = engine.moving_average(t, y, 5.0, 10.0)
    segment = np.searchsorted([150], np.arange(300), side="right")
    for i in range(300):
        near = (np.abs(t - t[i]) <= 2.5) & (segment == segment[i])
        assert got[i] == pytest.approx(y[near].mean(), rel=1e-12)


def test_exposure_with_gaps_matches_scipy_per_segment():
    rng = np.random.default_rng(7)
    t = np.concatenate([np.arange(0, 60.0), np.arange(200, 260.0), np.arange(400, 430.0)])
    y = rng.normal(75, 5, t.size)
    result = engine.summarize_exposure_with_gaps(t, y, 10.0)
    pieces = [(0, 60), (60, 120), (120, 150)]
    cumulative = sum(scipy_trapezoid(y[a:b], t[a:b]) for a, b in pieces)
    duration = sum(t[b - 1] - t[a] for a, b in pieces)
    assert result.n_segments == 3
    assert result.cumulative == pytest.approx(cumulative, rel=1e-12)
    assert result.duration == pytest.approx(duration)
    assert result.time_weighted_average == pytest.approx(cumulative / duration, rel=1e-12)
    assert engine.split_at_gaps(t, 10.0) == [0, 60, 120]


# ---------------------------------------------------------------- recovery


def test_analyze_recovery_on_a_synthetic_session():
    rng = np.random.default_rng(8)
    t, y = session(rng)
    y[120] += 45  # sensor spike
    result = engine.analyze_recovery(t, y)
    assert result.window.peak_time == pytest.approx(99, abs=3)
    assert result.fit.tau == pytest.approx(35, rel=0.12)
    assert result.hrr == pytest.approx(60 * (1 - np.exp(-60 / 35)), abs=4)
    assert result.hrr_observed is not None
    assert result.n_spikes_removed >= 1
    # The curve passes through the middle of the readings it was fitted to.
    window_t = t[result.window.peak_index:result.window.end_index] - result.window.peak_time
    window_y = y[result.window.peak_index:result.window.end_index]
    fitted = np.array([result.fit.at(x) for x in window_t])
    assert abs(np.median(window_y - fitted)) < 1.0


def test_find_recovery_is_none_at_rest_and_options_are_keywords():
    rng = np.random.default_rng(9)
    t = np.arange(200, dtype=float)
    y = 70 + rng.normal(0, 2, 200)
    assert engine.find_recovery(t, y) is None
    with pytest.raises(engine.InsufficientDataError):
        engine.analyze_recovery(t, y)
    # A lower bar for what counts as exercise turns noise into "peaks".
    assert engine.find_recovery(t, y, min_rise=1.0) is not None
    with pytest.raises(TypeError):
        engine.find_recovery(t, y, not_an_option=1)


def test_recovery_when_the_strap_is_connected_after_exercise():
    """The first reading is the highest: someone exercised, then connected the strap."""
    rng = np.random.default_rng(11)
    t = np.arange(150.0)
    y = decay(t, 78.0, 70.0, 35.0) + rng.normal(0, 1.5, t.size)
    window = engine.find_recovery(t, y)
    assert window is not None and window.at_start and window.peak_time < 5
    assert engine.analyze_recovery(t, y).fit.tau == pytest.approx(35, rel=0.12)


def test_recovery_with_a_short_window_waits_for_more_data():
    rng = np.random.default_rng(10)
    t, y = session(rng, recovery_s=12)
    window = engine.find_recovery(t, y)
    assert window is not None and window.duration < 30
    with pytest.raises(engine.InsufficientDataError):
        engine.analyze_recovery(t, y)
    assert engine.analyze_recovery(t, y, min_duration=10).fit.converged


# ---------------------------------------------------------------- sensor artifacts


def test_a_push_up_artifact_is_refused():
    rng = np.random.default_rng(31)
    t, y = session(rng)  # exercise from t = 60 to t = 100
    y = y.copy()
    y[(t >= 60) & (t < 108)] += 30  # the band reads 30 bpm too high, then drops back at once
    with pytest.raises(engine.SensorArtifactError):
        engine.analyze_recovery(t, y)
    assert issubclass(engine.SensorArtifactError, ValueError)
    # A lenient limit lets it through, and the clean session is never refused.
    assert engine.analyze_recovery(t, y, artifact_drop=100).fit.converged
    t2, y2 = session(np.random.default_rng(31))
    assert engine.analyze_recovery(t2, y2).fit.converged


def test_a_fast_real_recovery_is_not_refused():
    rng = np.random.default_rng(32)
    t, y = session(rng, peak=140, tau=15)  # about 20 bpm in the first 5 s
    assert engine.analyze_recovery(t, y).fit.tau == pytest.approx(15, rel=0.25)
