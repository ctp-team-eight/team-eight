#include "medaid/fit.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <optional>
#include <string>

#include "medaid/errors.hpp"

namespace medaid {

namespace {

using Vec3 = std::array<double, 3>;
using Mat3 = std::array<Vec3, 3>;

// Parameters while fitting: rest, amplitude and log(tau).
struct Params {
    double rest;
    double amplitude;
    double log_tau;
};

constexpr std::size_t kMinPoints = 5;
// exp(+-30) keeps tau between about 1e-13 and 1e13 time units: far outside any real
// recovery, but finite, so a wild trial step can't overflow.
constexpr double kMaxLogTau = 30.0;

double model(const Params& p, double t) {
    return p.rest + p.amplitude * std::exp(-t * std::exp(-p.log_tau));
}

double sum_of_squares(const Params& p, std::span<const double> t, std::span<const double> y) {
    double total = 0.0;
    for (std::size_t i = 0; i < t.size(); ++i) {
        const double r = y[i] - model(p, t[i]);
        total += r * r;
    }
    return total;
}

// J^T J and J^T r, where J has one row per reading and one column per parameter:
//   d model / d rest      = 1
//   d model / d amplitude = e,                  e = exp(-t / tau)
//   d model / d log(tau)  = amplitude * e * t / tau
void normal_equations(const Params& p, std::span<const double> t, std::span<const double> y,
                      Mat3& jtj, Vec3& jtr) {
    jtj = {};
    jtr = {};
    const double inv_tau = std::exp(-p.log_tau);
    for (std::size_t i = 0; i < t.size(); ++i) {
        const double e = std::exp(-t[i] * inv_tau);
        const Vec3 row{1.0, e, p.amplitude * e * t[i] * inv_tau};
        const double r = y[i] - (p.rest + p.amplitude * e);
        for (std::size_t a = 0; a < 3; ++a) {
            jtr[a] += row[a] * r;
            for (std::size_t b = 0; b < 3; ++b) {
                jtj[a][b] += row[a] * row[b];
            }
        }
    }
}

// Solves A x = b by Gaussian elimination with partial pivoting.
// Returns nothing if A is singular (to working precision).
std::optional<Vec3> solve(Mat3 a, Vec3 b) {
    for (std::size_t col = 0; col < 3; ++col) {
        std::size_t pivot = col;
        for (std::size_t row = col + 1; row < 3; ++row) {
            if (std::abs(a[row][col]) > std::abs(a[pivot][col])) {
                pivot = row;
            }
        }
        if (std::abs(a[pivot][col]) < 1e-300) {
            return std::nullopt;
        }
        std::swap(a[col], a[pivot]);
        std::swap(b[col], b[pivot]);
        for (std::size_t row = col + 1; row < 3; ++row) {
            const double factor = a[row][col] / a[col][col];
            for (std::size_t k = col; k < 3; ++k) {
                a[row][k] -= factor * a[col][k];
            }
            b[row] -= factor * b[col];
        }
    }
    Vec3 x{};
    for (std::size_t i = 3; i-- > 0;) {
        double s = b[i];
        for (std::size_t k = i + 1; k < 3; ++k) {
            s -= a[i][k] * x[k];
        }
        x[i] = s / a[i][i];
    }
    return x;
}

// Starting guess. For a fixed rest the model is a straight line in log space:
// log(y - rest) = log(amplitude) - t / tau. Try a few values of rest below the lowest
// reading, fit that line for each, and keep the one with the smallest error.
Params initial_guess(std::span<const double> t, std::span<const double> y) {
    const auto [lo_it, hi_it] = std::minmax_element(y.begin(), y.end());
    const double lo = *lo_it;
    const double range = *hi_it - lo;
    const auto [t_lo, t_hi] = std::minmax_element(t.begin(), t.end());
    const double t_span = std::max(*t_hi - *t_lo, 1e-9);

    std::optional<Params> best;
    double best_error = std::numeric_limits<double>::infinity();
    for (double fraction : {0.02, 0.1, 0.25, 0.5, 1.0, 2.0}) {
        const double rest = lo - fraction * range;
        double st = 0, sz = 0, stt = 0, stz = 0;
        for (std::size_t i = 0; i < t.size(); ++i) {
            const double z = std::log(y[i] - rest);
            st += t[i];
            sz += z;
            stt += t[i] * t[i];
            stz += t[i] * z;
        }
        const double n = static_cast<double>(t.size());
        const double denom = n * stt - st * st;
        if (denom <= 0.0) {
            continue;
        }
        const double slope = (n * stz - st * sz) / denom;
        const double intercept = (sz - slope * st) / n;
        // A rising or flat line has no decay rate; use the length of the data instead.
        const double tau = slope < 0.0 ? std::clamp(-1.0 / slope, t_span / 100.0, t_span * 20.0)
                                       : t_span;
        const Params guess{rest, std::exp(intercept), std::log(tau)};
        const double error = sum_of_squares(guess, t, y);
        if (error < best_error) {
            best_error = error;
            best = guess;
        }
    }
    if (!best) {
        throw InsufficientDataError("readings need to be at different times");
    }
    return *best;
}

}  // namespace

double exponential_decay_at(const ExponentialFit& fit, double t) {
    return fit.rest + fit.amplitude * std::exp(-t / fit.tau);
}

ExponentialFit fit_exponential_decay(std::span<const double> t, std::span<const double> y,
                                     std::size_t max_iterations, double tolerance) {
    if (t.size() != y.size()) {
        throw InvalidSeriesError("t and y must have the same length");
    }
    for (std::size_t i = 0; i < t.size(); ++i) {
        if (!std::isfinite(t[i]) || !std::isfinite(y[i])) {
            throw InvalidSeriesError("t and y must not contain NaN or infinite values");
        }
    }
    if (!(tolerance > 0.0) || max_iterations == 0) {
        throw InvalidSeriesError("tolerance and max_iterations must be positive");
    }
    if (t.size() < kMinPoints) {
        throw InsufficientDataError("need at least " + std::to_string(kMinPoints) +
                                    " readings to fit a curve, got " + std::to_string(t.size()));
    }
    double mean = 0.0;
    for (double v : y) {
        mean += v;
    }
    mean /= static_cast<double>(y.size());
    double total_variation = 0.0;
    for (double v : y) {
        total_variation += (v - mean) * (v - mean);
    }
    if (total_variation <= 0.0) {
        throw InsufficientDataError("the readings don't change, so there is no curve to fit");
    }

    Params p = initial_guess(t, y);
    double cost = sum_of_squares(p, t, y);
    double lambda = 1e-3;
    Mat3 jtj;
    Vec3 jtr;
    normal_equations(p, t, y, jtj, jtr);

    bool converged = false;
    std::size_t iteration = 0;
    while (iteration < max_iterations) {
        ++iteration;
        // Marquardt's scaling: damp each parameter in proportion to its own curvature, so
        // rest (in bpm) and log(tau) (unitless) are treated fairly.
        Mat3 damped = jtj;
        for (std::size_t k = 0; k < 3; ++k) {
            damped[k][k] += lambda * std::max(jtj[k][k], 1e-12);
        }
        const std::optional<Vec3> step = solve(damped, jtr);
        if (!step) {
            lambda *= 10.0;
            continue;
        }

        const Params trial{p.rest + (*step)[0], p.amplitude + (*step)[1],
                           std::clamp(p.log_tau + (*step)[2], -kMaxLogTau, kMaxLogTau)};
        const double trial_cost = sum_of_squares(trial, t, y);
        if (std::isfinite(trial_cost) && trial_cost < cost) {
            const double improvement = cost - trial_cost;
            const double step_size = std::max({std::abs((*step)[0]) / (std::abs(p.rest) + 1.0),
                                               std::abs((*step)[1]) / (std::abs(p.amplitude) + 1.0),
                                               std::abs((*step)[2])});
            p = trial;
            cost = trial_cost;
            lambda = std::max(lambda / 10.0, 1e-15);
            normal_equations(p, t, y, jtj, jtr);
            if (improvement <= tolerance * cost || step_size <= tolerance || cost < 1e-24) {
                converged = true;
                break;
            }
        } else {
            lambda *= 10.0;
            // No step of any size lowers the error: we are at the minimum, to the
            // precision of double arithmetic.
            if (lambda > 1e15) {
                converged = true;
                break;
            }
        }
    }

    if (!(p.amplitude > 0.0)) {
        throw InsufficientDataError("the readings are not falling, so there is no recovery to fit");
    }

    // Standard errors from the covariance matrix sigma^2 * (J^T J)^-1, where sigma^2 is the
    // residual variance with 3 degrees of freedom used by the fit. Same as SciPy's curve_fit.
    const double tau = std::exp(p.log_tau);
    const double n = static_cast<double>(t.size());
    const double sigma2 = cost / (n - 3.0);
    Vec3 se{};
    for (std::size_t k = 0; k < 3; ++k) {
        Vec3 unit{};
        unit[k] = 1.0;
        const std::optional<Vec3> column = solve(jtj, unit);  // column k of (J^T J)^-1
        se[k] = column && (*column)[k] >= 0.0 ? std::sqrt(sigma2 * (*column)[k])
                                              : std::numeric_limits<double>::infinity();
    }

    return ExponentialFit{
        p.rest,
        p.amplitude,
        tau,
        se[0],
        se[1],
        tau * se[2],  // d tau = tau * d log(tau)
        1.0 - cost / total_variation,
        std::sqrt(cost / n),
        t.size(),
        iteration,
        converged,
    };
}

}  // namespace medaid
