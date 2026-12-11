#pragma once

// Random numbers for the simulation study, built so every run is reproducible.
//
// The C++ standard fixes exactly which numbers std::mt19937_64 produces, but not how
// std::normal_distribution or std::uniform_real_distribution turn them into doubles: macOS
// (libc++) and Linux (libstdc++) give different values. So this file does that step
// itself, from the generator's raw 64-bit output, and the simulated sessions are the same
// on every platform.

#include <cmath>
#include <cstdint>
#include <numbers>
#include <random>

namespace medaid::study {

// SplitMix64: a tiny, well-tested hash that turns any 64-bit number into a well-mixed one.
// Used to give every run its own seed, so no generator is ever shared between threads.
constexpr std::uint64_t splitmix64(std::uint64_t x) {
    x += 0x9E3779B97F4A7C15ULL;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ULL;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBULL;
    return x ^ (x >> 31);
}

// The seed of one run, from the base seed and where the run sits in the study. It depends
// only on these numbers, never on which thread runs it or in what order.
constexpr std::uint64_t run_seed(std::uint64_t base, std::uint64_t grid, std::uint64_t condition,
                                 std::uint64_t repeat) {
    std::uint64_t s = splitmix64(base);
    s = splitmix64(s ^ grid);
    s = splitmix64(s ^ condition);
    return splitmix64(s ^ repeat);
}

class Rng {
public:
    explicit Rng(std::uint64_t seed) : engine_(seed) {}

    // Uniform in [0, 1): the top 53 bits of one output, which is exactly the precision of a
    // double.
    double uniform() { return static_cast<double>(engine_() >> 11) * 0x1.0p-53; }

    double uniform(double lo, double hi) { return lo + (hi - lo) * uniform(); }

    // A whole number from lo to hi, both included.
    int integer(int lo, int hi) {
        return lo + static_cast<int>(uniform() * static_cast<double>(hi - lo + 1));
    }

    // Normal noise with mean 0 and standard deviation sd, by the Box-Muller method: two
    // uniform numbers become one normal one. (It makes a second one too, which is dropped to
    // keep the code simple and the stream easy to reason about.)
    double normal(double sd) {
        const double u1 = 1.0 - uniform();  // in (0, 1], so the log is finite
        const double u2 = uniform();
        return sd * std::sqrt(-2.0 * std::log(u1)) * std::cos(2.0 * std::numbers::pi * u2);
    }

private:
    std::mt19937_64 engine_;
};

}  // namespace medaid::study
