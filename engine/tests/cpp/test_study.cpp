// Tests for the recovery simulation study (engine/study/): the random numbers, the
// simulated sessions, and one run through the real engine.

#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <random>

#include "analysis.hpp"
#include "rng.hpp"
#include "simulator.hpp"

using Catch::Approx;
using namespace medaid::study;

namespace {

// A clean session: no noise, no band effects, no glitches. Only the rounding to whole bpm.
SessionSpec clean_spec() {
    SessionSpec s;
    s.noise_sd = 0.0;
    s.jitter_s = 0.0;
    s.recovery_s = 180.0;
    return s;
}

// Index of the highest reading (the first one, if several are equal).
std::size_t argmax(const Session& s) {
    return static_cast<std::size_t>(std::max_element(s.y.begin(), s.y.end()) - s.y.begin());
}

}  // namespace

// ---------------------------------------------------------------- random numbers

TEST_CASE("the generators produce their published reference values") {
    // SplitMix64's first output for seed 0, as in its reference implementation.
    CHECK(splitmix64(0) == 0xE220A8397B1DCDAFULL);
    // The C++ standard requires this as the 10,000th output of a default std::mt19937_64.
    std::mt19937_64 engine;
    engine.discard(9999);
    CHECK(engine() == 9981545732273789042ULL);
}

TEST_CASE("uniform and normal numbers match golden values on every platform") {
    // If another standard library or compiler changed these, the study's sessions would
    // change too, and this test would say so.
    Rng u(42);
    CHECK(u.uniform() == 0.75515553295453897);  // pure integer arithmetic: exact
    CHECK(u.uniform() == 0.63903139385469743);
    CHECK(u.uniform() == 0.7521452007480266);
    Rng n(42);  // uses log and cos, which may differ in the last bit between platforms
    CHECK(n.normal(1.0) == Approx(-1.0771745442782885).epsilon(1e-12));
    CHECK(n.normal(1.0) == Approx(1.0945198485006107).epsilon(1e-12));
    CHECK(n.normal(1.0) == Approx(1.7947316657951717).epsilon(1e-12));
    CHECK(run_seed(2026, 7, 3, 5) == 8419909813232459616ULL);
}

TEST_CASE("normal noise has the requested spread") {
    Rng r(7);
    double sum = 0.0, sum_sq = 0.0;
    const int n = 200000;
    for (int i = 0; i < n; ++i) {
        const double x = r.normal(2.0);
        sum += x;
        sum_sq += x * x;
    }
    CHECK(sum / n == Approx(0.0).margin(0.02));
    CHECK(std::sqrt(sum_sq / n) == Approx(2.0).epsilon(0.01));
}

// ---------------------------------------------------------------- sessions

TEST_CASE("the same seed gives the same session, a different seed a different one") {
    SessionSpec s;
    s.spikes = 3;
    s.dropout_s = 10.0;
    const Session a = simulate(s, 99);
    const Session b = simulate(s, 99);
    const Session c = simulate(s, 100);
    CHECK(a.t == b.t);
    CHECK(a.y == b.y);
    CHECK(a.y != c.y);
}

TEST_CASE("the true values follow from the spec") {
    SessionSpec s = clean_spec();
    s.rest = 70.0;
    s.amplitude = 40.0;
    s.tau = 45.0;
    const Session session = simulate(s, 1);
    CHECK(session.truth.exercise_end == Approx(70.0));
    CHECK(session.truth.peak == Approx(110.0));
    CHECK(session.truth.tau == 45.0);
    CHECK(session.truth.hrr60 == Approx(40.0 * (1.0 - std::exp(-60.0 / 45.0))));
}

TEST_CASE("two_phase takes exactly tau seconds to fall 63% of the way to rest") {
    SessionSpec s;
    s.shape = Shape::two_phase;
    for (double tau : {20.0, 45.0, 120.0}) {
        s.tau = tau;
        const double end = s.rest_s + s.exercise_s;
        const double left = (true_heart_rate(s, end + tau, 0.0) - s.rest) / s.amplitude;
        CHECK(left == Approx(std::exp(-1.0)).epsilon(1e-9));
        const TwoPhase p = two_phase_for(tau);
        CHECK(p.tau_fast < tau);
        CHECK(p.tau_slow > tau);
    }
}

TEST_CASE("plateau holds the peak before the fall starts") {
    SessionSpec s;
    s.shape = Shape::plateau;
    const double end = s.rest_s + s.exercise_s;
    CHECK(true_heart_rate(s, end + 4.0, 5.0) == Approx(s.rest + s.amplitude));
    CHECK(true_heart_rate(s, end + 5.0 + s.tau, 5.0) ==
          Approx(s.rest + s.amplitude * std::exp(-1.0)));
}

TEST_CASE("the engine recovers tau from a clean single-exponential session") {
    SessionSpec s = clean_spec();
    s.tau = 45.0;
    const Condition c{s};
    const RunResult r = run_one(c, 3);
    REQUIRE(r.status == Status::ok);
    CHECK(r.tau == Approx(45.0).epsilon(0.03));  // only the rounding to whole bpm is noise
    CHECK(std::abs(r.peak_offset) <= 2.0);
    CHECK(r.hrr == Approx(r.truth.hrr60).margin(1.5));
}

TEST_CASE("band averaging lowers a sharp peak and delays the fall") {
    // A short, hard burst of exercise gives a sharp peak. Averaging the last 8 s blends the
    // peak with the readings around it, so the band never reports it. (After a long bout the
    // top is flat, and averaging hardly lowers it; the delay remains either way.)
    SessionSpec s = clean_spec();
    s.exercise_s = 10.0;
    const Session sharp = simulate(s, 5);
    s.band_avg_s = 8.0;
    const Session blurred = simulate(s, 5);
    // About 3 bpm lower here: the climb is steep (4 bpm/s) but the fall after it is slow,
    // so the window around the peak still averages high values.
    CHECK(blurred.y[argmax(blurred)] <= sharp.y[argmax(sharp)] - 2.0);

    // The time the readings first fall below halfway between peak and rest, after exercise.
    const auto halfway = [&](const Session& x) {
        const double level = s.rest + s.amplitude / 2.0;
        for (std::size_t i = argmax(x); i < x.y.size(); ++i) {
            if (x.y[i] < level) return x.t[i];
        }
        return 1e9;
    };
    // A trailing 8 s average lags the true curve by about 4 s.
    CHECK(halfway(blurred) - halfway(sharp) == Approx(4.0).margin(1.5));
}

TEST_CASE("the push-up artifact drops by step_bpm at the chosen time") {
    SessionSpec s = clean_spec();
    s.step_bpm = 30.0;
    s.step_delay_s = 8.0;
    const Session session = simulate(s, 6);
    const double drop_at = session.truth.exercise_end + 8.0;
    double before = 0.0, after = 0.0;
    for (std::size_t i = 1; i < session.t.size(); ++i) {
        if (session.t[i - 1] < drop_at && session.t[i] >= drop_at) {
            before = session.y[i - 1];
            after = session.y[i];
        }
    }
    // 30 bpm of artifact plus about 1 bpm of real recovery in that second.
    CHECK(before - after == Approx(31.0).margin(2.0));
}

TEST_CASE("an artifact that goes through the band's averaging falls over several seconds") {
    SessionSpec s = clean_spec();
    s.step_bpm = 30.0;
    s.step_delay_s = 8.0;
    s.band_avg_s = 6.0;
    s.step_through_band = true;
    const Session session = simulate(s, 6);
    double biggest_one_second_drop = 0.0;
    for (std::size_t i = 1; i < session.y.size(); ++i) {
        biggest_one_second_drop = std::max(biggest_one_second_drop, session.y[i - 1] - session.y[i]);
    }
    CHECK(biggest_one_second_drop < 10.0);  // spread over about 6 readings
    // After the averaging window has passed, the whole 30 bpm is gone.
    const double end = session.truth.exercise_end;
    double before = 0.0, after = 0.0;
    for (std::size_t i = 0; i < session.t.size(); ++i) {
        if (session.t[i] < end + 7.5) before = session.y[i];
        if (after == 0.0 && session.t[i] > end + 8.0 + 6.5) after = session.y[i];
    }
    CHECK(before - after > 30.0);
}

TEST_CASE("band hold repeats values, dropouts remove readings, spikes stand out") {
    SessionSpec s = clean_spec();
    s.band_hold_s = 3;
    const Session held = simulate(s, 8);
    std::size_t repeats = 0;
    for (std::size_t i = 1; i < held.y.size(); ++i) repeats += held.y[i] == held.y[i - 1];
    CHECK(repeats > held.y.size() / 3);

    s = clean_spec();
    const std::size_t full = simulate(s, 8).t.size();
    s.dropout_s = 20.0;
    CHECK(simulate(s, 8).t.size() == Approx(full - 20).margin(1));

    s = clean_spec();
    s.spikes = 3;
    const Session spiky = simulate(s, 8);
    const Session plain = simulate(clean_spec(), 8);
    std::size_t different = 0;
    for (std::size_t i = 0; i < plain.y.size(); ++i) different += std::abs(spiky.y[i] - plain.y[i]) >= 25.0;
    CHECK(different == 3);
}

TEST_CASE("no-exercise sessions have no recovery to find") {
    SessionSpec s;
    s.kind = Kind::no_exercise;
    const RunResult r = run_one(Condition{s}, 11);
    CHECK(r.status == Status::no_peak);
    CHECK(r.truth.hrr60 == 0.0);
}

TEST_CASE("shown applies min_duration and the tau_se cutoff afterwards") {
    RunResult r{};
    r.status = Status::ok;
    r.window_s = 40.0;
    r.tau = 50.0;
    r.tau_se = 12.0;  // 24% of tau
    CHECK(shown(r, 30.0, 0.3));
    CHECK_FALSE(shown(r, 45.0, 0.3));  // window too short
    CHECK_FALSE(shown(r, 30.0, 0.2));  // too uncertain
    r.status = Status::not_converged;
    CHECK_FALSE(shown(r, 20.0, 0.5));
}
