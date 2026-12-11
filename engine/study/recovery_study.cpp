// The recovery simulation study: how accurate are the engine's heart-rate recovery results?
//
//   recovery_study --quick --out study_quick          # a small check, a few seconds
//   recovery_study --out study_full                    # the full study
//   recovery_study --list                              # what would run, without running it
//
// Options: --threads N, --repeats N, --sweep-repeats N, --seed S, --out DIR, --quick,
//          --range START END, --grid NAME, --per-run, --list, --bench
//
// How it works: the conditions of every grid are put in one list. The list is processed in
// blocks of conditions; inside a block every run (condition x repeat) is independent, so
// OpenMP spreads them over all cores. After each block its summary rows are written and its
// runs are discarded, so memory stays small however big the study is.

#include <omp.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <string>
#include <vector>

#include "analysis.hpp"
#include "grid.hpp"
#include "rng.hpp"

using namespace medaid::study;

namespace {

// Roughly this many runs per block: big enough to keep every core busy, small enough that
// a block's results take only a few MB.
constexpr long kRunsPerBlock = 50000;

struct Options {
    bool quick = false;
    bool per_run = false;
    bool list = false;
    bool bench = false;
    int threads = 0;  // 0: OpenMP's default, all cores
    int repeats = 0;  // 0: the default for full or quick
    int sweep_repeats = 0;
    std::uint64_t seed = 2026;
    std::string out = "study_out";
    std::string grid;  // empty: every grid
    long range_start = 0;
    long range_end = -1;  // -1: to the end
};

[[noreturn]] void usage(const char* problem) {
    std::fprintf(stderr, "recovery_study: %s\n", problem);
    std::fprintf(stderr,
                 "options: --threads N --repeats N --sweep-repeats N --seed S --out DIR --quick\n"
                 "         --range START END --grid NAME --per-run --list --bench\n");
    std::exit(2);
}

Options parse(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        const auto next = [&]() -> std::string {
            if (i + 1 >= argc) usage(("missing value after " + a).c_str());
            return argv[++i];
        };
        if (a == "--quick") o.quick = true;
        else if (a == "--per-run") o.per_run = true;
        else if (a == "--list") o.list = true;
        else if (a == "--bench") o.bench = true;
        else if (a == "--threads") o.threads = std::stoi(next());
        else if (a == "--repeats") o.repeats = std::stoi(next());
        else if (a == "--sweep-repeats") o.sweep_repeats = std::stoi(next());
        else if (a == "--seed") o.seed = std::stoull(next());
        else if (a == "--out") o.out = next();
        else if (a == "--grid") o.grid = next();
        else if (a == "--range") {
            o.range_start = std::stol(next());
            o.range_end = std::stol(next());
        } else usage(("unknown option " + a).c_str());
    }
    return o;
}

// A grid's id for the seeds comes from its name (FNV-1a hash), so adding, removing or
// reordering grids never changes the sessions of the others.
std::uint64_t name_id(const std::string& name) {
    std::uint64_t h = 0xcbf29ce484222325ULL;
    for (unsigned char ch : name) {
        h = (h ^ ch) * 0x100000001b3ULL;
    }
    return h;
}

struct Item {
    const Grid* grid;
    int condition;
};

// Output files, opened when first needed. A grid's header is written only together with
// its first condition, so the files of two --range halves, joined end to end, are exactly
// the file of one full run.
class Outputs {
public:
    Outputs(std::filesystem::path dir, bool per_run) : dir_(std::move(dir)), per_run_(per_run) {}

    void write(const Grid& g, int condition, const std::string& summary, const std::string& runs) {
        std::ofstream& s = file("summary_" + g.name + ".csv");
        if (condition == 0) s << summary_header();
        s << summary;
        if (per_run_) {
            std::ofstream& r = file("runs_" + g.name + ".csv");
            if (condition == 0) r << run_header();
            r << runs;
        }
    }

private:
    std::ofstream& file(const std::string& name) {
        auto it = files_.find(name);
        if (it == files_.end()) {
            it = files_.emplace(name, std::ofstream(dir_ / name, std::ios::binary | std::ios::trunc)).first;
        }
        return it->second;
    }

    std::filesystem::path dir_;
    bool per_run_;
    std::map<std::string, std::ofstream> files_;
};

// Runs every repeat of conditions items[first, last) into results, spread over all threads.
// Every run gets its own seed and its own slot in results. No generator, lock or file is
// shared between threads, so the results don't depend on the thread count.
void run_block(const std::vector<Item>& items, long first, long last, int repeats,
               std::uint64_t base_seed, std::vector<RunResult>& results) {
    const long n_runs = (last - first) * repeats;
    results.assign(static_cast<std::size_t>(n_runs), RunResult{});
#pragma omp parallel for schedule(dynamic, 16)
    for (long k = 0; k < n_runs; ++k) {
        const Item& item = items[first + k / repeats];
        const Grid& g = *item.grid;
        const auto repeat = static_cast<std::uint64_t>(k % repeats);
        const std::uint64_t seed =
            run_seed(base_seed, name_id(g.name), static_cast<std::uint64_t>(item.condition), repeat);
        results[static_cast<std::size_t>(k)] = run_one(g.conditions[item.condition], seed);
    }
}

// A number that changes if any run's result changes: used to check that every thread
// count computed exactly the same thing.
double checksum(const std::vector<RunResult>& results) {
    double sum = 0.0;
    for (const RunResult& r : results) {
        sum += static_cast<int>(r.status) + (r.status == Status::ok ? r.tau + r.hrr : 0.0);
    }
    return sum;
}

// Step 5: the same fixed workload with 1, 2, 4, ... threads, 3 times each.
int benchmark(const std::vector<Grid>& grids, const Options& o) {
    // Every 79th condition of the main grid, at 250 repeats each. 79 is prime, so it shares
    // no factor with the grid's layout and the sample visits every combination of settings
    // evenly. (An earlier version used every 81st, which only ever hit 4 of the 36
    // combinations of spikes, dropout and recovery length, and so underestimated the cost
    // of a run.)
    std::vector<Item> items;
    const Grid& main_grid = grids.front();
    for (int c = 0; c < static_cast<int>(main_grid.conditions.size()); c += 79) items.push_back({&main_grid, c});
    const int repeats = 250;
    const long n_runs = static_cast<long>(items.size()) * repeats;

    std::vector<int> counts;
    const int cores = omp_get_num_procs();
    for (int t : {1, 2, 4, 8, 12, 16, 20, 24, 32, 48, 64}) {
        if (t <= cores) counts.push_back(t);
    }
    if (counts.back() != cores) counts.push_back(cores);

    std::filesystem::create_directories(o.out);
    std::ofstream csv(std::filesystem::path(o.out) / "speedup.csv", std::ios::binary | std::ios::trunc);
    csv << "threads,trial,seconds,runs,speedup,efficiency\n";
    std::printf("workload: %zu conditions x %d repeats = %ld runs, on a machine with %d cores\n",
                items.size(), repeats, n_runs, cores);

    std::vector<RunResult> results;
    double one_thread = 0.0;
    double reference = 0.0;
    for (int threads : counts) {
        omp_set_num_threads(threads);
        double best = 1e300;
        for (int trial = 1; trial <= 3; ++trial) {
            const double t0 = omp_get_wtime();
            run_block(items, 0, static_cast<long>(items.size()), repeats, o.seed, results);
            const double seconds = omp_get_wtime() - t0;
            if (threads == 1 && trial == 1) reference = checksum(results);
            if (checksum(results) != reference) {
                std::fprintf(stderr, "results differ with %d threads\n", threads);
                return 1;
            }
            best = std::min(best, seconds);
            if (threads == 1) one_thread = trial == 1 ? seconds : std::min(one_thread, seconds);
            char line[160];
            std::snprintf(line, sizeof line, "%d,%d,%.4f,%ld,%.3f,%.3f\n", threads, trial, seconds,
                          n_runs, one_thread / seconds, one_thread / seconds / threads);
            csv << line;
        }
        std::printf("%3d threads: best of 3 %.3f s, speedup %.2fx, efficiency %.0f%%\n", threads,
                    best, one_thread / best, 100.0 * one_thread / best / threads);
    }
    std::printf("results identical for every thread count; written to %s/speedup.csv\n",
                o.out.c_str());
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    const Options o = parse(argc, argv);
    if (o.threads > 0) {
        omp_set_num_threads(o.threads);
    }
    std::vector<Grid> grids = o.quick
        ? quick_study(o.repeats > 0 ? o.repeats : 50)
        : full_study(o.repeats > 0 ? o.repeats : 1000, o.sweep_repeats > 0 ? o.sweep_repeats : 200);
    if (o.bench) {
        return benchmark(full_study(1000, 200), o);
    }

    // One list of every condition to run, in a fixed order.
    std::vector<Item> items;
    for (const Grid& g : grids) {
        if (!o.grid.empty() && g.name != o.grid) continue;
        for (int c = 0; c < static_cast<int>(g.conditions.size()); ++c) items.push_back({&g, c});
    }
    const long end = o.range_end < 0 ? static_cast<long>(items.size())
                                     : std::min<long>(o.range_end, static_cast<long>(items.size()));
    if (o.range_start < 0 || o.range_start > end) usage("bad --range");

    long total_runs = 0;
    for (long i = o.range_start; i < end; ++i) total_runs += items[i].grid->repeats;
    if (o.list) {
        for (const Grid& g : grids) {
            std::printf("%-20s %7zu conditions x %5d repeats = %10ld runs\n", g.name.c_str(),
                        g.conditions.size(), g.repeats,
                        static_cast<long>(g.conditions.size()) * g.repeats);
        }
        std::printf("selected: conditions %ld to %ld of %zu, %ld runs\n", o.range_start, end,
                    items.size(), total_runs);
        return 0;
    }

    std::filesystem::create_directories(o.out);
    Outputs outputs(o.out, o.per_run);
    std::vector<RunResult> results;
    const double started = omp_get_wtime();
    double run_seconds = 0.0, summary_seconds = 0.0, write_seconds = 0.0;

    for (long first = o.range_start; first < end;) {
        // A block: consecutive conditions of the same grid, about kRunsPerBlock runs in all.
        const Grid& g = *items[first].grid;
        const long per_block = std::max<long>(1, kRunsPerBlock / g.repeats);
        long last = first;
        while (last < end && last - first < per_block && items[last].grid == &g) ++last;
        const double t0 = omp_get_wtime();
        run_block(items, first, last, g.repeats, o.seed, results);
        const double t1 = omp_get_wtime();
        run_seconds += t1 - t0;

        // The summaries of the block's conditions are independent too, so they are computed in
        // parallel, each into its own string. Then they are written in a fixed order, so the
        // files are the same whatever thread finished first.
        const long n_conditions = last - first;
        std::vector<std::string> summaries(static_cast<std::size_t>(n_conditions));
        std::vector<std::string> rows(o.per_run ? summaries.size() : 0);
#pragma omp parallel for schedule(dynamic)
        for (long i = 0; i < n_conditions; ++i) {
            const Item& item = items[first + i];
            const Condition& c = g.conditions[item.condition];
            const std::span<const RunResult> runs(results.data() + i * g.repeats,
                                                  static_cast<std::size_t>(g.repeats));
            summaries[i] = summary_rows(g.name, item.condition, c, runs);
            if (o.per_run) {
                for (int r = 0; r < g.repeats; ++r) rows[i] += run_row(g.name, item.condition, r, c, runs[r]);
            }
        }
        const double t2 = omp_get_wtime();
        summary_seconds += t2 - t1;
        for (long i = 0; i < n_conditions; ++i) {
            outputs.write(g, items[first + i].condition, summaries[i], o.per_run ? rows[i] : std::string());
        }
        write_seconds += omp_get_wtime() - t2;
        first = last;
    }

    const double seconds = omp_get_wtime() - started;
    std::printf("%ld runs on %d threads in %.2f s (%.0f runs/s)\n", total_runs,
                omp_get_max_threads(), seconds, total_runs / seconds);
    std::printf("  runs %.1f s, summaries %.1f s, writing files %.1f s, other %.1f s\n",
                run_seconds, summary_seconds, write_seconds,
                seconds - run_seconds - summary_seconds - write_seconds);
    return 0;
}
