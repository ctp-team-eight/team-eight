#include "simulator.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <numbers>
#include <vector>

#include "rng.hpp"

namespace medaid::study {

namespace {

constexpr double kFineStep = 0.1;  // the true heart rate is simulated every 0.1 s
// The two phases of a two_phase recovery, relative to each other: a fast fall carrying 60%
// of the drop, and a slow one five times longer. Real recoveries have a fast phase from
// the vagus nerve switching back on and a slower one as adrenaline clears.
constexpr double kFastShare = 0.6;
constexpr double kFastRelative = 0.4;
constexpr double kSlowRelative = 2.0;

// Fraction of the drop still left at time x for a two_phase curve with scale 1.
double two_phase_left(double x) {
    return kFastShare * std::exp(-x / kFastRelative) +
           (1.0 - kFastShare) * std::exp(-x / kSlowRelative);
}

double exercise_end(const SessionSpec& s) { return s.rest_s + s.exercise_s; }

// Rest, or a saturating climb that reaches rest + A exactly when exercise ends.
double before_recovery(const SessionSpec& s, double t) {
    if (s.kind == Kind::no_exercise) {
        return s.rest;
    }
    if (s.kind == Kind::small_bump) {
        const double x = t - s.rest_s;
        return x > 0.0 && x < s.bump_s ? s.rest + s.bump_bpm * std::sin(std::numbers::pi * x / s.bump_s)
                                       : s.rest;
    }
    if (t <= s.rest_s) {
        return s.rest;
    }
    const double x = t - s.rest_s;
    return s.rest + s.amplitude * (1.0 - std::exp(-x / s.rise_tau)) /
                        (1.0 - std::exp(-s.exercise_s / s.rise_tau));
}

// Readings that fall inside the dropout are removed: the strap was off.
bool in_dropout(double t, double start, double length) {
    return length > 0.0 && t >= start && t < start + length;
}

}  // namespace

TwoPhase two_phase_for(double tau) {
    // two_phase_left falls from 1 to 0, so bisection finds where it equals exp(-1) (63% of
    // the way down) for scale 1. The time scales linearly with the scale, so one division
    // then gives the scale for any tau.
    double lo = 0.0;
    double hi = 10.0;
    for (int k = 0; k < 200; ++k) {
        const double mid = (lo + hi) / 2.0;
        (two_phase_left(mid) > std::exp(-1.0) ? lo : hi) = mid;
    }
    const double scale = tau / ((lo + hi) / 2.0);
    return TwoPhase{kFastRelative * scale, kSlowRelative * scale, kFastShare};
}

namespace {

// The true heart rate of one session. The two_phase constants are worked out once here,
// not for every one of the thousands of 0.1 s steps.
class TrueCurve {
public:
    TrueCurve(const SessionSpec& s, double plateau_s)
        : s_(s), plateau_s_(plateau_s), end_(exercise_end(s)), phases_(two_phase_for(s.tau)) {}

    double at(double t) const {
        if (s_.kind != Kind::exercise || t <= end_) {
            return before_recovery(s_, t);
        }
        const double x = t - end_;
        switch (s_.shape) {
            case Shape::single:
                return s_.rest + s_.amplitude * std::exp(-x / s_.tau);
            case Shape::plateau:
                return x < plateau_s_
                           ? s_.rest + s_.amplitude
                           : s_.rest + s_.amplitude * std::exp(-(x - plateau_s_) / s_.tau);
            case Shape::two_phase:
                return s_.rest + s_.amplitude *
                                     (phases_.weight_fast * std::exp(-x / phases_.tau_fast) +
                                      (1.0 - phases_.weight_fast) * std::exp(-x / phases_.tau_slow));
        }
        return s_.rest;
    }

private:
    const SessionSpec& s_;
    double plateau_s_;
    double end_;
    TwoPhase phases_;
};

}  // namespace

double true_heart_rate(const SessionSpec& s, double t, double plateau_s) {
    return TrueCurve(s, plateau_s).at(t);
}

Session simulate(const SessionSpec& s, std::uint64_t seed) {
    Rng rng(seed);
    const double end = exercise_end(s);
    const double total = end + s.recovery_s;

    // Random choices for the whole session come first, always in the same order.
    const double plateau_s = s.shape == Shape::plateau ? rng.uniform(3.0, 8.0) : 0.0;
    const double dropout_start =
        end + rng.uniform(0.0, std::max(0.0, s.recovery_s - s.dropout_s));

    // 1. The true heart rate every 0.1 s, and running sums of it, so the band's average over
    //    the last band_avg_s seconds costs one subtraction.
    const TrueCurve curve(s, plateau_s);
    const auto artifact = [&](double t) {
        return s.step_bpm > 0.0 && t >= s.rest_s && t < end + s.step_delay_s ? s.step_bpm : 0.0;
    };
    const auto n_fine = static_cast<std::size_t>(std::ceil(total / kFineStep)) + 2;
    std::vector<double> sums(n_fine + 1, 0.0);
    for (std::size_t i = 0; i < n_fine; ++i) {
        const double t = static_cast<double>(i) * kFineStep;
        sums[i + 1] = sums[i] + curve.at(t) + (s.step_through_band ? artifact(t) : 0.0);
    }
    const auto window = static_cast<std::size_t>(std::llround(s.band_avg_s / kFineStep));
    const auto band_average = [&](double t) {
        const std::size_t i = std::min(n_fine - 1, static_cast<std::size_t>(t / kFineStep));
        const std::size_t first = i + 1 > window ? i + 1 - std::max<std::size_t>(window, 1) : 0;
        return (sums[i + 1] - sums[first]) / static_cast<double>(i + 1 - first);
    };

    // 2. What the band reports, one reading per interval.
    Session out;
    double held = 0.0;
    double next_update = -1.0;
    for (int k = 0;; ++k) {
        const double t = std::max(0.0, k * s.interval_s + rng.uniform(-s.jitter_s, s.jitter_s));
        if (t > total) {
            break;
        }
        if (s.band_hold_s <= 0 || t >= next_update) {
            double value = band_average(t) + rng.normal(s.noise_sd);
            if (!s.step_through_band) {
                value += artifact(t);  // the push-up artifact, after the band's averaging
            }
            held = value;
            next_update = t + rng.integer(1, std::max(1, s.band_hold_s));
        }
        out.t.push_back(t);
        out.y.push_back(std::round(held));
    }

    // 3. Spikes at distinct readings, then the dropout.
    std::vector<std::size_t> hit;
    while (static_cast<int>(hit.size()) < s.spikes && hit.size() < out.y.size()) {
        const auto i = static_cast<std::size_t>(rng.integer(0, static_cast<int>(out.y.size()) - 1));
        if (std::find(hit.begin(), hit.end(), i) == hit.end()) {
            hit.push_back(i);
            out.y[i] += std::round((rng.uniform() < 0.5 ? -1.0 : 1.0) * rng.uniform(25.0, 50.0));
        }
    }
    if (s.dropout_s > 0.0) {
        std::vector<double> t2;
        std::vector<double> y2;
        for (std::size_t i = 0; i < out.t.size(); ++i) {
            if (!in_dropout(out.t[i], dropout_start, s.dropout_s)) {
                t2.push_back(out.t[i]);
                y2.push_back(out.y[i]);
            }
        }
        out.t = std::move(t2);
        out.y = std::move(y2);
    }

    // The true answers, never including what the band did.
    const double peak = curve.at(end);
    double tau = s.tau;
    if (s.kind != Kind::exercise) {
        tau = 0.0;
    }
    out.truth = TrueValues{end, peak, tau, peak - curve.at(end + 60.0)};
    if (s.kind != Kind::exercise) {
        out.truth.hrr60 = 0.0;
    }
    return out;
}

}  // namespace medaid::study
