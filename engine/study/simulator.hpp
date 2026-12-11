#pragma once

// Fake heart-rate sessions where we choose the true answer, so the engine's error can be
// measured exactly. A session is built in the same order a real one happens:
//
//   1. the true heart rate: rest, a rise during exercise, then a recovery of a chosen shape
//   2. what the band does to it: averaging over a few seconds, a push-up artifact, noise,
//      holding a value for a few seconds, rounding to whole bpm
//   3. what goes wrong on the way: sensor spikes, a dropout where the strap lost contact
//
// Times are in seconds and heart rates in bpm, as the backend passes them to the engine.

#include <cstdint>
#include <vector>

namespace medaid::study {

enum class Kind {
    exercise,     // rest, exercise, recovery: the normal case
    no_exercise,  // rest only: any peak the engine finds is a false peak
    small_bump,   // rest with a small rise (below min_rise): should not count as exercise
};

enum class Shape {
    single,     // rest + A * exp(-t / tau): exactly the curve the engine fits
    two_phase,  // a fast and a slow exponential, as real recoveries tend to be
    plateau,    // the heart rate stays at the peak for 3 to 8 s before it starts to fall
};

struct SessionSpec {
    Kind kind = Kind::exercise;
    Shape shape = Shape::single;
    double rest = 70.0;        // resting heart rate
    double amplitude = 40.0;   // peak minus rest (A)
    double tau = 45.0;         // true recovery time constant (see TrueValues::tau)
    double rest_s = 30.0;      // seconds of rest before exercise
    double exercise_s = 40.0;  // seconds of exercise; the heart rate peaks at its end
    double rise_tau = 25.0;    // how fast the heart rate climbs during exercise: real heart
                               // rate rises with a time constant of roughly 20 to 40 s
    double recovery_s = 120.0; // seconds recorded after exercise, when the session is analyzed
    double noise_sd = 2.0;     // random error of each reading
    double band_avg_s = 0.0;   // the band reports the average of the last this-many seconds
    int band_hold_s = 0;       // the band repeats a value for 1 to this-many seconds (0: never)
    double step_bpm = 0.0;     // push-up artifact: the band reads this much too high ...
    double step_delay_s = 0.0; // ... until this long after exercise ends, then drops at once
    bool step_through_band = false;  // true: the artifact goes through the band's averaging
                                     // too, so a band that smooths its own glitches spreads
                                     // the drop over band_avg_s seconds
    int spikes = 0;            // single wild readings
    double dropout_s = 0.0;    // the strap loses contact for this long during the recovery
    double interval_s = 1.0;   // time between readings
    double jitter_s = 0.15;    // the server clock stamps each reading up to this far off
    double bump_bpm = 10.0;    // small_bump: height of the bump
    double bump_s = 20.0;      // small_bump: length of the bump
};

struct TrueValues {
    double exercise_end;  // when exercise stopped (the true start of the recovery)
    double peak;          // the true heart rate then
    // The time to fall 63% of the way from the peak to rest. For single this is the tau of
    // the formula; for plateau it is the tau of the fall after the plateau; for two_phase it
    // is measured from the true curve.
    double tau;
    double hrr60;         // the true drop in the first 60 s after exercise ends
};

struct Session {
    std::vector<double> t;  // when each reading arrived
    std::vector<double> y;  // what the band reported, whole bpm
    TrueValues truth;
};

// Builds one session. The same spec and seed always give the same session, on any platform.
Session simulate(const SessionSpec& spec, std::uint64_t seed);

// The true heart rate at time t, before the band touches it. plateau_s is the plateau
// length for the plateau shape (ignored otherwise).
double true_heart_rate(const SessionSpec& spec, double t, double plateau_s);

// For two_phase: the two time constants and the weight of the fast one, chosen so the
// curve takes exactly spec.tau seconds to fall 63% of the way to rest.
struct TwoPhase {
    double tau_fast;
    double tau_slow;
    double weight_fast;
};
TwoPhase two_phase_for(double tau);

}  // namespace medaid::study
