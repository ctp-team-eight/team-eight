#include "analysis.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>
#include <optional>
#include <string>
#include <vector>

#include "medaid/errors.hpp"
#include "medaid/recovery.hpp"

namespace medaid::study {

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();

medaid::RecoveryOptions engine_options(const Condition& c) {
    medaid::RecoveryOptions o;  // every other setting stays at the engine's default
    o.min_rise = c.min_rise;
    o.smooth_width = c.smooth_width;
    o.min_duration = kFitFrom;
    return o;
}

// A number for the CSV: 4 significant digits, or an empty field for "no value".
std::string num(double x) {
    if (!std::isfinite(x)) {
        return "";
    }
    char buf[32];
    std::snprintf(buf, sizeof buf, "%.4g", x);
    return buf;
}

std::string setting(double x) {
    char buf[32];
    std::snprintf(buf, sizeof buf, "%g", x);
    return buf;
}

// Median of the values (the mean of the two middle ones for an even count). Sorts in place.
double median(std::vector<double>& v) {
    if (v.empty()) {
        return kNaN;
    }
    std::sort(v.begin(), v.end());
    const std::size_t n = v.size();
    return n % 2 == 1 ? v[n / 2] : (v[n / 2 - 1] + v[n / 2]) / 2.0;
}

// 90th percentile by the nearest-rank rule: the smallest value with at least 90% of the
// values at or below it. Expects sorted input (median() sorts it).
double p90(const std::vector<double>& sorted) {
    if (sorted.empty()) {
        return kNaN;
    }
    const auto rank = static_cast<std::size_t>(std::ceil(0.9 * static_cast<double>(sorted.size())));
    return sorted[std::max<std::size_t>(rank, 1) - 1];
}

double share(std::size_t part, std::size_t whole) {
    return whole == 0 ? kNaN : static_cast<double>(part) / static_cast<double>(whole);
}

std::string condition_fields(const std::string& grid, int index, const Condition& c) {
    const SessionSpec& s = c.spec;
    return grid + "," + std::to_string(index) + "," + to_string(s.kind) + "," + to_string(s.shape) +
           "," + setting(s.tau) + "," + setting(s.amplitude) + "," + setting(s.noise_sd) + "," +
           setting(s.band_avg_s) + "," + std::to_string(s.band_hold_s) + "," +
           setting(s.rise_tau) + "," +
           setting(s.step_bpm) + "," + setting(s.step_delay_s) + "," + setting(s.recovery_s) +
           "," + setting(s.dropout_s) + "," + std::to_string(s.spikes) + "," +
           setting(c.min_rise) + "," + setting(c.smooth_width);
}

constexpr const char* kConditionHeader =
    "grid,condition,kind,shape,tau,amplitude,noise,band_avg,band_hold,rise_tau,step_bpm,step_delay,"
    "recovery_s,dropout_s,spikes,min_rise,smooth_width";

}  // namespace

const char* to_string(Status status) {
    switch (status) {
        case Status::ok: return "ok";
        case Status::insufficient_data: return "insufficient_data";
        case Status::no_peak: return "no_peak";
        case Status::not_converged: return "not_converged";
        case Status::invalid: return "invalid";
        case Status::artifact: return "artifact";
    }
    return "?";
}

RunResult run_one(const Condition& condition, std::uint64_t seed) {
    const Session session = simulate(condition.spec, seed);
    const medaid::RecoveryOptions options = engine_options(condition);
    RunResult r{seed, session.truth, Status::invalid, kNaN, kNaN, kNaN, kNaN, kNaN, kNaN, kNaN, 0};

    try {
        const medaid::RecoveryResult result = medaid::analyze_recovery(session.t, session.y, options);
        const medaid::ExponentialFit& fit = result.fit;
        r.window_s = result.window.duration;
        r.peak_offset = result.window.peak_time - session.truth.exercise_end;
        r.tau = fit.tau;
        r.tau_se = fit.tau_se;
        r.hrr = result.hrr;
        r.hrr_observed = result.hrr_observed.value_or(kNaN);
        r.rmse = fit.rmse;
        r.iterations = static_cast<int>(fit.iterations);
        // The same plausibility checks the backend makes before it trusts a fit.
        const bool plausible = fit.converged && fit.tau > 0.0 && fit.tau <= kMaxTau &&
                               std::isfinite(fit.tau_se);
        r.status = plausible ? Status::ok : Status::not_converged;
    } catch (const medaid::SensorArtifactError&) {
        // Refused by the push-up rule. find_recovery still says where the peak was.
        r.status = Status::artifact;
        try {
            if (const auto w = medaid::find_recovery(session.t, session.y, options)) {
                r.window_s = w->duration;
                r.peak_offset = w->peak_time - session.truth.exercise_end;
            }
        } catch (...) {
            r.status = Status::invalid;
        }
    } catch (const medaid::InsufficientDataError&) {
        // Normal: no peak, or a peak with too little or not falling recovery. find_recovery
        // tells the two apart (it only runs in this case, so it costs little).
        try {
            const std::optional<medaid::RecoveryWindow> w =
                medaid::find_recovery(session.t, session.y, options);
            r.status = w ? Status::insufficient_data : Status::no_peak;
            if (w) {
                r.window_s = w->duration;
                r.peak_offset = w->peak_time - session.truth.exercise_end;
            }
        } catch (...) {
            r.status = Status::invalid;
        }
    } catch (...) {
        r.status = Status::invalid;  // InvalidSeriesError or anything else: recorded, never thrown
    }
    return r;
}

bool shown(const RunResult& r, double min_duration, double se_cutoff) {
    return r.status == Status::ok && r.window_s >= min_duration && r.tau_se <= se_cutoff * r.tau;
}

std::string summary_header() {
    return std::string(kConditionHeader) +
           ",min_duration,se_cutoff,runs,n_ok,n_insufficient,n_no_peak,n_not_converged,n_invalid,n_artifact,"
           "peak_offset_median,shown,refusal_rate,false_peak_rate,tau_err_median_pct,"
           "tau_err_p90_pct,tau_within10,hrr_err_median,hrr_err_p90,hrr_within3,hrr_obs_n,"
           "hrr_obs_err_median,hrr_obs_within3,coverage\n";
}

std::string summary_rows(const std::string& grid, int condition_index, const Condition& c,
                         std::span<const RunResult> runs) {
    // What doesn't depend on the settings applied afterwards.
    std::size_t count[6] = {};
    std::vector<double> offsets;
    for (const RunResult& r : runs) {
        ++count[static_cast<int>(r.status)];
        if (std::isfinite(r.peak_offset)) {
            offsets.push_back(r.peak_offset);
        }
    }
    const std::string fixed =
        std::to_string(runs.size()) + "," + std::to_string(count[0]) + "," +
        std::to_string(count[1]) + "," + std::to_string(count[2]) + "," + std::to_string(count[3]) +
        "," + std::to_string(count[4]) + "," + std::to_string(count[5]) + "," + num(median(offsets));
    const bool exercise = c.spec.kind == Kind::exercise;
    const std::string head = condition_fields(grid, condition_index, c);

    std::string out;
    for (double min_duration : kMinDurations) {
        for (double cutoff : kSeCutoffs) {
            std::vector<double> tau_err;
            std::vector<double> hrr_err;
            std::vector<double> obs_err;
            std::size_t tau10 = 0, hrr3 = 0, obs3 = 0, covered = 0;
            for (const RunResult& r : runs) {
                if (!shown(r, min_duration, cutoff)) {
                    continue;
                }
                const double te = 100.0 * std::abs(r.tau - r.truth.tau) / r.truth.tau;
                const double he = std::abs(r.hrr - r.truth.hrr60);
                tau_err.push_back(te);
                hrr_err.push_back(he);
                tau10 += te <= 10.0;
                hrr3 += he <= 3.0;
                covered += std::abs(r.tau - r.truth.tau) <= 2.0 * r.tau_se;
                if (std::isfinite(r.hrr_observed)) {
                    const double oe = std::abs(r.hrr_observed - r.truth.hrr60);
                    obs_err.push_back(oe);
                    obs3 += oe <= 3.0;
                }
            }
            const std::size_t n = tau_err.size();
            const double shown_rate = share(n, runs.size());
            out += head + "," + setting(min_duration) + "," + setting(cutoff) + "," + fixed + "," +
                   std::to_string(n) + "," + (exercise ? num(1.0 - shown_rate) : "") + "," +
                   (exercise ? "" : num(shown_rate)) + ",";
            if (exercise) {
                const double tau_med = median(tau_err);
                const double hrr_med = median(hrr_err);
                out += num(tau_med) + "," + num(p90(tau_err)) + "," + num(share(tau10, n)) + "," +
                       num(hrr_med) + "," + num(p90(hrr_err)) + "," + num(share(hrr3, n)) + "," +
                       std::to_string(obs_err.size()) + "," + num(median(obs_err)) + "," +
                       num(share(obs3, obs_err.size())) + "," + num(share(covered, n)) + "\n";
            } else {
                out += ",,,,,,,,,\n";  // no true recovery, so no accuracy to measure
            }
        }
    }
    return out;
}

std::string run_header() {
    return std::string(kConditionHeader) +
           ",repeat,seed,true_tau,true_hrr60,status,window_s,peak_offset,tau,tau_se,hrr,"
           "hrr_observed,rmse,iterations\n";
}

std::string run_row(const std::string& grid, int condition_index, int repeat, const Condition& c,
                    const RunResult& r) {
    return condition_fields(grid, condition_index, c) + "," + std::to_string(repeat) + "," +
           std::to_string(r.seed) + "," + num(r.truth.tau) + "," + num(r.truth.hrr60) + "," +
           to_string(r.status) + "," + num(r.window_s) + "," + num(r.peak_offset) + "," +
           num(r.tau) + "," + num(r.tau_se) + "," + num(r.hrr) + "," + num(r.hrr_observed) + "," +
           num(r.rmse) + "," + std::to_string(r.iterations) + "\n";
}

}  // namespace medaid::study
