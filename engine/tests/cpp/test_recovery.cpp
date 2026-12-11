#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>
#include <cmath>
#include <limits>
#include <random>
#include <vector>

#include "medaid/errors.hpp"
#include "medaid/fit.hpp"
#include "medaid/integrate.hpp"
#include "medaid/recovery.hpp"
#include "medaid/signal.hpp"

using Catch::Approx;
using Values = std::vector<double>;

namespace {

// A synthetic exercise session, one reading a second: rest, a linear climb during
// exercise, then an exponential recovery. Mirrors what a real strap records.
struct Session {
    Values t;
    Values y;
};

Session make_session(double rest, double peak, double tau, double rest_s, double exercise_s,
                     double recovery_s, double noise_sd, unsigned seed, double t0 = 0.0,
                     Session session = {}) {
    std::mt19937 rng(seed);
    std::normal_distribution<double> noise(0.0, noise_sd);
    double t = t0;
    for (double s = 0; s < rest_s; s += 1.0, t += 1.0) {
        session.t.push_back(t);
        session.y.push_back(rest + noise(rng));
    }
    for (double s = 0; s < exercise_s; s += 1.0, t += 1.0) {
        session.t.push_back(t);
        session.y.push_back(rest + (peak - rest) * (s + 1.0) / exercise_s + noise(rng));
    }
    for (double s = 1; s <= recovery_s; s += 1.0, t += 1.0) {
        session.t.push_back(t);
        session.y.push_back(rest + (peak - rest) * std::exp(-s / tau) + noise(rng));
    }
    return session;
}

Values decay(const Values& t, double rest, double amplitude, double tau) {
    Values y;
    for (double x : t) {
        y.push_back(rest + amplitude * std::exp(-x / tau));
    }
    return y;
}

Values seconds(int n) {
    Values t;
    for (int i = 0; i < n; ++i) {
        t.push_back(static_cast<double>(i));
    }
    return t;
}

}  // namespace

// ---------------------------------------------------------------- Hampel filter

TEST_CASE("hampel_filter replaces a single spike with the local median") {
    Values y(21, 70.0);
    y[10] = 140.0;
    y[3] = 71.0;
    const medaid::HampelResult h = medaid::hampel_filter(y, 5, 3.0, 10.0);
    CHECK(h.n_replaced == 1);
    CHECK(h.y[10] == 70.0);
    CHECK(h.y[3] == 71.0);  // a 1 bpm wobble is below min_deviation
}

TEST_CASE("hampel_filter keeps a real, lasting change") {
    Values y(20, 70.0);
    y.insert(y.end(), 20, 110.0);
    const medaid::HampelResult h = medaid::hampel_filter(y, 5, 3.0, 10.0);
    CHECK(h.n_replaced == 0);
    CHECK(h.y == y);
}

TEST_CASE("hampel_filter min_deviation stops integer noise from counting as spikes") {
    Values y(11, 70.0);
    y[5] = 72.0;
    CHECK(medaid::hampel_filter(y, 5, 3.0, 0.0).n_replaced == 1);  // spread is 0
    CHECK(medaid::hampel_filter(y, 5, 3.0, 10.0).n_replaced == 0);
}

TEST_CASE("hampel_filter handles spikes at the edges and adjacent spikes") {
    Values y(30, 80.0);
    y[0] = 160.0;
    y[15] = 20.0;
    y[16] = 20.0;
    const medaid::HampelResult h = medaid::hampel_filter(y, 5, 3.0, 10.0);
    CHECK(h.n_replaced == 3);
    CHECK(h.y == Values(30, 80.0));
}

TEST_CASE("hampel_filter catches a spike during a steep climb") {
    Values y(15, 72.0);
    for (int k = 1; k <= 20; ++k) {
        y.push_back(72.0 + 3.0 * k);
    }
    Values with_spike = y;
    with_spike[17] += 50.0;
    const medaid::HampelResult h = medaid::hampel_filter(with_spike, 5, 3.0, 10.0);
    CHECK(h.n_replaced == 1);
    CHECK(h.y[17] == Approx(81.0).margin(4.0));
    for (std::size_t i = 0; i < y.size(); ++i) {
        if (i != 17) {
            CHECK(h.y[i] == y[i]);
        }
    }
}

TEST_CASE("hampel_filter leaves short series alone") {
    const Values y{60.0, 80.0, 80.0};
    const medaid::HampelResult h = medaid::hampel_filter(y, 5, 3.0, 10.0);
    CHECK(h.n_replaced == 0);
    CHECK(h.y == y);
}

TEST_CASE("hampel_filter rejects bad input") {
    const double nan = std::numeric_limits<double>::quiet_NaN();
    CHECK_THROWS_AS(medaid::hampel_filter(Values{1.0, nan}), medaid::InvalidSeriesError);
    CHECK_THROWS_AS(medaid::hampel_filter(Values{1.0, 2.0}, 0), medaid::InvalidSeriesError);
    CHECK(medaid::hampel_filter(Values{}).n_replaced == 0);
}

// ---------------------------------------------------------------- gaps and smoothing

TEST_CASE("split_at_gaps starts a new segment after each long silence") {
    const Values t{0, 1, 2, 20, 21, 40};
    CHECK(medaid::split_at_gaps(t, 5.0) == std::vector<std::size_t>{0, 3, 5});
    CHECK(medaid::split_at_gaps(t, 100.0) == std::vector<std::size_t>{0});
    CHECK(medaid::split_at_gaps(Values{}, 5.0).empty());
    CHECK_THROWS_AS(medaid::split_at_gaps(Values{2, 1}, 5.0), medaid::InvalidSeriesError);
    CHECK_THROWS_AS(medaid::split_at_gaps(t, 0.0), medaid::InvalidSeriesError);
}

TEST_CASE("moving_average leaves a straight line unchanged away from the edges") {
    const Values t = seconds(30);
    Values y;
    for (double x : t) {
        y.push_back(3.0 * x + 1.0);
    }
    const Values s = medaid::moving_average(t, y, 5.0, 10.0);
    for (std::size_t i = 3; i + 3 < t.size(); ++i) {
        CHECK(s[i] == Approx(y[i]));
    }
}

TEST_CASE("moving_average never blends readings across a gap") {
    const Values t{0, 1, 2, 100, 101};
    const Values y{10, 10, 10, 50, 50};
    CHECK(medaid::moving_average(t, y, 10.0, 5.0) == Values{10, 10, 10, 50, 50});
}

TEST_CASE("summarize_exposure_with_gaps skips time that was never measured") {
    // 60 bpm for 2 s, a 98 s gap with no readings, then 90 bpm for 2 s.
    const Values t{0, 1, 2, 100, 101, 102};
    const Values y{60, 60, 60, 90, 90, 90};
    const medaid::SegmentedExposure s = medaid::summarize_exposure_with_gaps(t, y, 10.0);
    CHECK(s.n_segments == 2);
    CHECK(s.duration == Approx(4.0));
    CHECK(s.span == Approx(102.0));
    CHECK(s.time_weighted_average == Approx(75.0));
    // The plain trapezoid rule draws a line across the gap and calls it 75 bpm for 98 s.
    CHECK(medaid::summarize_exposure(t, y).duration == Approx(102.0));
}

TEST_CASE("summarize_exposure_with_gaps matches summarize_exposure when there are no gaps") {
    const Values t{0, 1, 2.5, 4};
    const Values y{70, 80, 75, 72};
    CHECK(medaid::summarize_exposure_with_gaps(t, y, 10.0).time_weighted_average ==
          Approx(medaid::summarize_exposure(t, y).time_weighted_average));
}

TEST_CASE("summarize_exposure_with_gaps needs some covered time") {
    // Three readings, each alone between gaps: nothing is covered.
    CHECK_THROWS_AS(medaid::summarize_exposure_with_gaps(Values{0, 50, 100}, Values{1, 2, 3}, 10.0),
                    medaid::InsufficientDataError);
}

// ---------------------------------------------------------------- curve fit

TEST_CASE("fit_exponential_decay recovers the parameters of noiseless data") {
    const Values t = seconds(121);
    const medaid::ExponentialFit f = medaid::fit_exponential_decay(t, decay(t, 70.0, 50.0, 40.0));
    CHECK(f.converged);
    CHECK(f.rest == Approx(70.0).epsilon(1e-6));
    CHECK(f.amplitude == Approx(50.0).epsilon(1e-6));
    CHECK(f.tau == Approx(40.0).epsilon(1e-6));
    CHECK(f.r_squared == Approx(1.0).epsilon(1e-9));
    CHECK(medaid::exponential_decay_at(f, 40.0) == Approx(70.0 + 50.0 / std::exp(1.0)));
}

TEST_CASE("fit_exponential_decay works with uneven spacing and a fast or slow decay") {
    const Values t{0, 0.5, 2, 3, 7, 11, 20, 26, 41, 60, 90};
    for (double tau : {4.0, 25.0, 300.0}) {
        const medaid::ExponentialFit f = medaid::fit_exponential_decay(t, decay(t, 65.0, 40.0, tau));
        CHECK(f.converged);
        CHECK(f.tau == Approx(tau).epsilon(1e-5));
    }
}

TEST_CASE("fit_exponential_decay on noisy readings stays within its own error bars") {
    std::mt19937 rng(8);
    std::normal_distribution<double> noise(0.0, 2.0);
    const Values t = seconds(150);
    Values y = decay(t, 72.0, 55.0, 38.0);
    for (double& v : y) {
        v += noise(rng);
    }
    const medaid::ExponentialFit f = medaid::fit_exponential_decay(t, y);
    CHECK(f.converged);
    CHECK(std::abs(f.tau - 38.0) < 3.0 * f.tau_se);
    CHECK(std::abs(f.rest - 72.0) < 3.0 * f.rest_se);
    CHECK(f.tau_se < 5.0);
    CHECK(f.rmse == Approx(2.0).margin(0.4));
    CHECK(f.r_squared > 0.95);
}

TEST_CASE("fit_exponential_decay is less certain with less data") {
    std::mt19937 rng(3);
    std::normal_distribution<double> noise(0.0, 2.0);
    Values y = decay(seconds(150), 72.0, 55.0, 38.0);
    for (double& v : y) {
        v += noise(rng);
    }
    const Values t_short = seconds(30);
    const Values y_short(y.begin(), y.begin() + 30);
    const medaid::ExponentialFit full = medaid::fit_exponential_decay(seconds(150), y);
    const medaid::ExponentialFit early = medaid::fit_exponential_decay(t_short, y_short);
    CHECK(early.converged);
    CHECK(early.tau_se > full.tau_se);
    CHECK(early.rest_se > full.rest_se);
}

TEST_CASE("fit_exponential_decay rejects data with no recovery to fit") {
    const Values t = seconds(20);
    CHECK_THROWS_AS(medaid::fit_exponential_decay(t, Values(20, 70.0)), medaid::InsufficientDataError);
    CHECK_THROWS_AS(medaid::fit_exponential_decay(t, decay(t, 120.0, -50.0, 10.0)),
                    medaid::InsufficientDataError);  // rising
    CHECK_THROWS_AS(medaid::fit_exponential_decay(seconds(4), Values{9, 7, 6, 5}),
                    medaid::InsufficientDataError);
    const double nan = std::numeric_limits<double>::quiet_NaN();
    CHECK_THROWS_AS(medaid::fit_exponential_decay(Values{0, 1, 2, 3, 4}, Values{9, 7, nan, 5, 4}),
                    medaid::InvalidSeriesError);
}

// ---------------------------------------------------------------- recovery

TEST_CASE("analyze_recovery measures a recovery after exercise") {
    // 60 s rest at 70, 40 s of exercise up to 130, 150 s recovery with tau = 35 s.
    Session s = make_session(70.0, 130.0, 35.0, 60, 40, 150, 1.5, 8);
    s.y[120] += 45.0;  // two sensor spikes during the recovery
    s.y[160] -= 40.0;
    const medaid::RecoveryResult r = medaid::analyze_recovery(s.t, s.y);

    CHECK(r.window.peak_time == Approx(99.0).margin(3.0));
    CHECK(r.window.peak_value == Approx(130.0).margin(4.0));
    CHECK(r.window.duration == Approx(150.0).margin(4.0));
    CHECK(r.fit.converged);
    CHECK(r.fit.tau == Approx(35.0).epsilon(0.12));
    CHECK(r.fit.rest == Approx(70.0).margin(3.0));
    CHECK(r.n_spikes_removed >= 2);
    CHECK(r.n_segments == 1);
    // True drop after 60 s: 60 * (1 - exp(-60 / 35)) = 49.2 bpm.
    CHECK(r.hrr == Approx(49.2).margin(4.0));
    REQUIRE(r.hrr_observed.has_value());
    CHECK(*r.hrr_observed == Approx(49.2).margin(5.0));
}

TEST_CASE("find_recovery finds nothing while resting") {
    const Session s = make_session(70.0, 70.0, 30.0, 200, 0, 0, 2.0, 1);
    CHECK_FALSE(medaid::find_recovery(s.t, s.y).has_value());
    CHECK_THROWS_AS(medaid::analyze_recovery(s.t, s.y), medaid::InsufficientDataError);
}

TEST_CASE("find_recovery reports a recovery that has only just started") {
    const Session s = make_session(70.0, 125.0, 35.0, 60, 30, 12, 1.0, 2);
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->duration < 30.0);
    CHECK_THROWS_AS(medaid::analyze_recovery(s.t, s.y), medaid::InsufficientDataError);
}

TEST_CASE("find_recovery uses the most recent of two bouts") {
    Session s = make_session(70.0, 120.0, 30.0, 40, 30, 120, 1.0, 4);
    s = make_session(70.0, 140.0, 30.0, 20, 30, 90, 1.0, 5, s.t.back() + 1.0, s);
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->peak_time > 200.0);
    CHECK(w->peak_value == Approx(140.0).margin(4.0));
}

TEST_CASE("find_recovery ends the window when the heart rate climbs again") {
    // Recover for 50 s, then the heart rate climbs 12 bpm: more than the 8 bpm rebound,
    // so the recovery window ends there, but less than the 15 bpm needed for a new peak.
    Session s = make_session(70.0, 130.0, 30.0, 40, 30, 50, 1.0, 6);
    const double t = s.t.back();
    const double y = s.y.back();
    for (int k = 1; k <= 12; ++k) {
        s.t.push_back(t + k);
        s.y.push_back(y + k);
    }
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->peak_time == Approx(69.0).margin(3.0));
    CHECK(w->duration < 60.0);
}

TEST_CASE("find_recovery ignores bumps during a slow recovery") {
    // After the peak the heart rate settles at 95, well above the resting 70, with bumps.
    Session s = make_session(70.0, 130.0, 20.0, 40, 30, 0, 1.0, 10);
    std::mt19937 rng(11);
    std::normal_distribution<double> noise(0.0, 2.5);
    for (int k = 1; k <= 120; ++k) {
        s.t.push_back(s.t.back() + 1.0);
        s.y.push_back(95.0 + 35.0 * std::exp(-k / 20.0) + noise(rng));
    }
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->peak_time == Approx(69.0).margin(3.0));
    const medaid::RecoveryResult r = medaid::analyze_recovery(s.t, s.y);
    CHECK(r.fit.rest == Approx(95.0).margin(3.0));
    CHECK(r.fit.tau == Approx(20.0).epsilon(0.2));
}

TEST_CASE("find_recovery accepts a recording that starts at the peak") {
    // The strap was connected after the exercise: the first reading is the highest.
    const Session s = make_session(75.0, 140.0, 30.0, 0, 0, 150, 1.0, 13);
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->at_start);
    CHECK(w->peak_time < 5.0);
    const medaid::RecoveryResult r = medaid::analyze_recovery(s.t, s.y);
    CHECK(r.fit.tau == Approx(30.0).epsilon(0.12));
    CHECK(r.fit.rest == Approx(75.0).margin(3.0));

    // A peak after a full recorded climb is not at_start.
    const Session full = make_session(70.0, 130.0, 35.0, 60, 40, 60, 1.0, 14);
    const auto w2 = medaid::find_recovery(full.t, full.y);
    REQUIRE(w2.has_value());
    CHECK_FALSE(w2->at_start);
}

TEST_CASE("find_recovery doesn't call a noisy resting start a peak") {
    const Session s = make_session(72.0, 72.0, 30.0, 150, 0, 0, 2.5, 15);
    CHECK_FALSE(medaid::find_recovery(s.t, s.y).has_value());
}

TEST_CASE("find_recovery treats the end of a gap like the start of a recording") {
    // Resting, then the strap is off for a minute (exercise happened then), and it comes
    // back on at the peak. The resting readings before the gap don't count as the climb.
    Session s = make_session(72.0, 72.0, 30.0, 40, 0, 0, 1.0, 16);
    s = make_session(72.0, 135.0, 30.0, 0, 0, 120, 1.0, 17, s.t.back() + 60.0, s);
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->at_start);
    CHECK(w->peak_time == Approx(100.0).margin(3.0));
}

TEST_CASE("find_recovery reports a new bout of exercise as just started") {
    Session s = make_session(70.0, 130.0, 30.0, 40, 30, 50, 1.0, 6);
    const double t = s.t.back();
    const double y = s.y.back();
    for (int k = 1; k <= 25; ++k) {  // climbing 25 bpm: a new bout, still going
        s.t.push_back(t + k);
        s.y.push_back(y + k);
    }
    const auto w = medaid::find_recovery(s.t, s.y);
    REQUIRE(w.has_value());
    CHECK(w->peak_time > 120.0);
    CHECK(w->duration < 5.0);
}

TEST_CASE("analyze_recovery fits across a short gap but not a long one") {
    // The strap loses contact for 15 s, 20 s into the recovery.
    Session s = make_session(70.0, 130.0, 30.0, 40, 30, 120, 1.0, 7);
    Session short_gap;
    for (std::size_t k = 0; k < s.t.size(); ++k) {
        if (s.t[k] < 90.0 || s.t[k] >= 105.0) {
            short_gap.t.push_back(s.t[k]);
            short_gap.y.push_back(s.y[k]);
        }
    }
    const medaid::RecoveryResult r = medaid::analyze_recovery(short_gap.t, short_gap.y);
    CHECK(r.window.duration == Approx(120.0).margin(3.0));
    CHECK(r.fit.tau == Approx(30.0).epsilon(0.15));
    CHECK(r.n_segments == 2);

    // Off for 60 s instead: the window ends at the gap, with too little recovery to fit.
    Session long_gap;
    for (std::size_t k = 0; k < s.t.size(); ++k) {
        if (s.t[k] < 90.0 || s.t[k] >= 150.0) {
            long_gap.t.push_back(s.t[k]);
            long_gap.y.push_back(s.y[k]);
        }
    }
    const auto w = medaid::find_recovery(long_gap.t, long_gap.y);
    REQUIRE(w.has_value());
    CHECK(w->duration < 30.0);
    CHECK_THROWS_AS(medaid::analyze_recovery(long_gap.t, long_gap.y), medaid::InsufficientDataError);
}

TEST_CASE("analyze_recovery only measures the 60 s drop from a real reading") {
    // No readings between 40 s and 80 s after the peak: the curve still predicts the drop,
    // but there is nothing to measure it from.
    Session s = make_session(70.0, 130.0, 30.0, 40, 30, 150, 1.0, 12);
    Session gap;
    for (std::size_t k = 0; k < s.t.size(); ++k) {
        const double since_peak = s.t[k] - 69.0;
        if (since_peak < 40.0 || since_peak > 65.0) {
            gap.t.push_back(s.t[k]);
            gap.y.push_back(s.y[k]);
        }
    }
    const medaid::RecoveryResult r = medaid::analyze_recovery(gap.t, gap.y);
    CHECK_FALSE(r.hrr_observed.has_value());
    CHECK(r.hrr == Approx(60.0 * (1.0 - std::exp(-2.0))).margin(4.0));
}

// ---------------------------------------------------------------- sensor artifacts

namespace {

// A push-up artifact: the band reads `step` bpm too high from the start of exercise until
// `delay` seconds after it ends, then drops back at once.
Session with_artifact(Session s, double exercise_start, double exercise_end, double step,
                      double delay) {
    for (std::size_t k = 0; k < s.t.size(); ++k) {
        if (s.t[k] >= exercise_start && s.t[k] < exercise_end + delay) {
            s.y[k] += step;
        }
    }
    return s;
}

}  // namespace

TEST_CASE("analyze_recovery refuses readings that fall faster than a heart can") {
    // 60 s rest, 40 s exercise ending at t = 100, then a 30 bpm artifact that lasts 8 s more.
    const Session clean = make_session(70.0, 130.0, 35.0, 60, 40, 150, 1.0, 21);
    const Session artifact = with_artifact(clean, 60.0, 100.0, 30.0, 8.0);
    CHECK_THROWS_AS(medaid::analyze_recovery(artifact.t, artifact.y), medaid::SensorArtifactError);
    // The same session without the artifact gives a result.
    CHECK(medaid::analyze_recovery(clean.t, clean.y).fit.converged);
    // find_recovery is unchanged: it still reports where the recovery is.
    CHECK(medaid::find_recovery(artifact.t, artifact.y).has_value());
}

TEST_CASE("the fastest real recoveries are not refused") {
    // tau 15 s and 70 bpm above rest: about 20 bpm in the first 5 s, below the 27 bpm limit.
    const Session fast = make_session(70.0, 140.0, 15.0, 60, 40, 150, 2.0, 22);
    CHECK_NOTHROW(medaid::analyze_recovery(fast.t, fast.y));
}

TEST_CASE("a fall across a gap is not counted as a fast fall") {
    // tau 20 s, 60 bpm: across a 20 s dropout early in the recovery the readings differ by
    // about 30 bpm, but no one saw that fall happen in 5 s, so it isn't refused.
    Session s = make_session(70.0, 130.0, 20.0, 60, 40, 150, 1.0, 23);
    Session gapped;
    for (std::size_t k = 0; k < s.t.size(); ++k) {
        if (s.t[k] < 104.0 || s.t[k] >= 124.0) {
            gapped.t.push_back(s.t[k]);
            gapped.y.push_back(s.y[k]);
        }
    }
    CHECK_NOTHROW(medaid::analyze_recovery(gapped.t, gapped.y));
}

TEST_CASE("the artifact limit is a setting") {
    const Session clean = make_session(70.0, 130.0, 35.0, 60, 40, 150, 1.0, 24);
    const Session artifact = with_artifact(clean, 60.0, 100.0, 30.0, 8.0);
    medaid::RecoveryOptions lenient;
    lenient.artifact_drop = 100.0;
    CHECK_NOTHROW(medaid::analyze_recovery(artifact.t, artifact.y, lenient));
    medaid::RecoveryOptions bad;
    bad.artifact_window = 0.0;
    CHECK_THROWS_AS(medaid::analyze_recovery(clean.t, clean.y, bad), medaid::InvalidSeriesError);
}
