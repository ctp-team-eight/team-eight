#include "grid.hpp"

#include <initializer_list>

namespace medaid::study {

namespace {

using Values = std::initializer_list<double>;
using Shapes = std::initializer_list<Shape>;

constexpr Shapes kAllShapes = {Shape::single, Shape::two_phase, Shape::plateau};

// The band repeats a value for up to 3 s in every grid except the one that varies it:
// that's how my band behaves.
constexpr int kTypicalHold = 3;

// Every combination of the listed values, in a fixed order (the last list varies fastest).
std::vector<Condition> exercise_grid(Shapes shapes, Values taus, Values amplitudes, Values noises,
                                     Values band_avgs, Values recoveries, Values dropouts,
                                     std::initializer_list<int> spikes, int hold) {
    std::vector<Condition> out;
    for (Shape shape : shapes)
        for (double tau : taus)
            for (double amplitude : amplitudes)
                for (double noise : noises)
                    for (double band : band_avgs)
                        for (double recovery : recoveries)
                            for (double dropout : dropouts)
                                for (int spike : spikes) {
                                    Condition c;
                                    c.spec.shape = shape;
                                    c.spec.tau = tau;
                                    c.spec.amplitude = amplitude;
                                    c.spec.noise_sd = noise;
                                    c.spec.band_avg_s = band;
                                    c.spec.recovery_s = recovery;
                                    c.spec.dropout_s = dropout;
                                    c.spec.spikes = spike;
                                    c.spec.band_hold_s = hold;
                                    out.push_back(c);
                                }
    return out;
}

// Rest only, or rest with a small bump: there is no exercise, so any result is a false peak.
std::vector<Condition> false_peak_grid(Values noises, Values band_avgs, Values recoveries,
                                       std::initializer_list<int> spikes, Values bumps) {
    std::vector<Condition> out;
    for (double noise : noises)
        for (double band : band_avgs)
            for (double recovery : recoveries)
                for (int spike : spikes) {
                    Condition c;
                    c.spec.kind = Kind::no_exercise;
                    c.spec.noise_sd = noise;
                    c.spec.band_avg_s = band;
                    c.spec.recovery_s = recovery;
                    c.spec.spikes = spike;
                    c.spec.band_hold_s = kTypicalHold;
                    out.push_back(c);
                    for (double bump : bumps) {
                        c.spec.kind = Kind::small_bump;
                        c.spec.bump_bpm = bump;
                        out.push_back(c);
                    }
                }
    return out;
}

// Push-ups: the band reads step_bpm too high until step_delay seconds after exercise ends.
std::vector<Condition> pushup_grid(Values steps, Values delays, Values taus, Values amplitudes,
                                   Values noises, Values band_avgs, Values recoveries) {
    std::vector<Condition> out;
    for (double step : steps)
        for (double delay : delays)
            for (Condition c : exercise_grid(kAllShapes, taus, amplitudes, noises, band_avgs,
                                             recoveries, {0.0}, {0}, kTypicalHold)) {
                c.spec.step_bpm = step;
                c.spec.step_delay_s = delay;
                out.push_back(c);
            }
    return out;
}

// The same conditions analyzed with one engine setting changed.
Grid sweep(const std::string& name, int repeats, std::vector<Condition> conditions,
           double min_rise, double smooth_width) {
    for (Condition& c : conditions) {
        c.min_rise = min_rise;
        c.smooth_width = smooth_width;
    }
    return Grid{name, repeats, std::move(conditions)};
}

}  // namespace

std::vector<Grid> full_study(int repeats, int sweep_repeats) {
    const std::vector<Condition> main = exercise_grid(
        kAllShapes, {20, 30, 45, 60, 90, 120}, {20, 40, 60}, {1, 2, 3, 5}, {0, 2, 4, 6, 8},
        {30, 45, 60, 90, 120, 180}, {0, 10, 20}, {0, 3}, kTypicalHold);
    const std::vector<Condition> false_peaks =
        false_peak_grid({1, 2, 3, 5}, {0, 4}, {30, 60, 120, 180}, {0, 3}, {8, 12});

    std::vector<Condition> hold;
    for (int h : {0, 1, 2, 3, 5}) {
        for (const Condition& c : exercise_grid({Shape::single, Shape::two_phase}, {30, 60}, {40},
                                                {2}, {0, 4}, {60, 120}, {0}, {0}, h)) {
            hold.push_back(c);
        }
    }

    // How fast the heart rate climbs changes how flat the top is, and so where the engine
    // places the peak: 12 s (a very flat top) against the main grid's 25 s.
    std::vector<Condition> rise;
    for (double rise_tau : {12.0, 25.0}) {
        for (Condition c : exercise_grid(kAllShapes, {30, 60, 90}, {40}, {2}, {0, 4}, {60, 120},
                                         {0}, {0}, kTypicalHold)) {
            c.spec.rise_tau = rise_tau;
            rise.push_back(c);
        }
    }

    std::vector<Condition> sweep_set = main;
    sweep_set.insert(sweep_set.end(), false_peaks.begin(), false_peaks.end());

    return {
        Grid{"main", repeats, main},
        Grid{"false_peak", repeats, false_peaks},
        Grid{"hold", repeats, hold},
        Grid{"rise", repeats, rise},
        Grid{"pushup", repeats,
             pushup_grid({0, 15, 30, 45}, {3, 8, 15}, {30, 45, 60, 90}, {40, 60}, {2, 3}, {0, 4},
                         {60, 120, 180})},
        sweep("sweep_min_rise_10", sweep_repeats, sweep_set, 10.0, 5.0),
        sweep("sweep_min_rise_20", sweep_repeats, sweep_set, 20.0, 5.0),
        sweep("sweep_min_rise_25", sweep_repeats, sweep_set, 25.0, 5.0),
        sweep("sweep_smooth_3", sweep_repeats, sweep_set, 15.0, 3.0),
        sweep("sweep_smooth_8", sweep_repeats, sweep_set, 15.0, 8.0),
    };
}

std::vector<Grid> quick_study(int repeats) {
    const std::vector<Condition> main = exercise_grid(kAllShapes, {30, 60}, {40}, {2}, {0, 4},
                                                      {30, 60, 120}, {0, 10}, {0, 3}, kTypicalHold);
    const std::vector<Condition> false_peaks = false_peak_grid({2}, {0}, {60}, {0, 3}, {12});
    return {
        Grid{"main", repeats, main},
        Grid{"false_peak", repeats, false_peaks},
        Grid{"pushup", repeats, pushup_grid({0, 30}, {8}, {45}, {40}, {2}, {0}, {120})},
        sweep("sweep_min_rise_10", repeats, false_peaks, 10.0, 5.0),
    };
}

const char* to_string(Kind kind) {
    switch (kind) {
        case Kind::exercise: return "exercise";
        case Kind::no_exercise: return "no_exercise";
        case Kind::small_bump: return "small_bump";
    }
    return "?";
}

const char* to_string(Shape shape) {
    switch (shape) {
        case Shape::single: return "single";
        case Shape::two_phase: return "two_phase";
        case Shape::plateau: return "plateau";
    }
    return "?";
}

}  // namespace medaid::study
