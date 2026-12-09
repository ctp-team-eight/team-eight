#pragma once

#include <cstddef>
#include <span>

namespace medaid {

// Result of fitting y(t) = rest + amplitude * exp(-t / tau) by least squares.
struct ExponentialFit {
    double rest;          // where the curve levels off (the asymptote)
    double amplitude;     // how far above rest it starts at t = 0
    double tau;           // time constant: after tau the gap to rest has shrunk to 37%
    double rest_se;       // standard errors of the three parameters, from the
    double amplitude_se;  // covariance matrix sigma^2 * (J^T J)^-1. Large values mean
    double tau_se;        // the data can't pin the parameter down yet.
    double r_squared;     // share of the variation in y the curve explains (1 is perfect)
    double rmse;          // typical distance between a reading and the curve, in y-units
    std::size_t n_points;
    std::size_t iterations;
    bool converged;       // false if it stopped at max_iterations without settling
};

// Fits y = rest + amplitude * exp(-t / tau) with the Levenberg-Marquardt method:
//
//   1. Start from a guess: rest just below the lowest reading, tau from a straight-line
//      fit of log(y - rest) against t (the model is a line in that space).
//   2. Each step solves (J^T J + lambda * diag(J^T J)) * delta = J^T r, where J holds the
//      model's derivatives with respect to each parameter and r the residuals.
//      A small lambda makes this a Gauss-Newton step (fast near the answer), a large one
//      a short gradient-descent step (safe far from it).
//   3. If the step lowers the sum of squared residuals, keep it and shrink lambda;
//      otherwise reject it and grow lambda. Stop when the improvement becomes negligible.
//
// tau is fitted as log(tau), which keeps it positive without explicit bounds.
//
// t should start near 0 (the backend passes seconds since the peak). Needs at least 5
// points. Throws InvalidSeriesError on bad input, and InsufficientDataError if the
// readings don't fall (amplitude would not be positive) or there are too few of them.
ExponentialFit fit_exponential_decay(std::span<const double> t, std::span<const double> y,
                                     std::size_t max_iterations = 200,
                                     double tolerance = 1e-10);

// The fitted curve at time t.
double exponential_decay_at(const ExponentialFit& fit, double t);

}  // namespace medaid
