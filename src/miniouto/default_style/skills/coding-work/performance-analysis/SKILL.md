---
name: performance-analysis
description: Read when a performance problem needs measuring, finding the bottleneck, improving it, and re-measuring — profiler and timing commands, bottleneck classification, and regression checks.
---

# Performance analysis — measure, find the bottleneck, improve, re-measure

Working method for any performance work: establish a baseline with a real measurement before changing anything, locate the bottleneck with a profiler rather than intuition, improve one hypothesis at a time, re-measure under identical conditions, and prove the optimization did not change behavior.

## 1. Measure first — never optimize on a guess

**No measurement, no optimization.** "It feels slow" is a symptom, not a finding. Establish the baseline before touching code, because without it you cannot tell an improvement from noise — or prove the change was worth its complexity.

### Choose the metric

| Symptom | Metric to capture | Tool |
|---|---|---|
| A request / command / test run is slow | Wall-clock latency, ideally per request or per iteration | `/usr/bin/time`, `time`, `hyperfine`, `perf stat` |
| CPU is high | CPU time, function-level hot spots | `cProfile`, `py-spy`, `perf`, `perf flamegraph` |
| Memory grows or spikes | RSS / peak RSS, allocation sites | `/usr/bin/time -f %M`, `tracemalloc`, `memray`, `heaptrack`, `massif` |
| I/O bound | Syscall counts, time in read/write, query counts | `strace -c`, DB query log, `iostat` |
| Throughput is low | Requests/sec, rows/sec | `wrk`, `hey`, `ab`, `pytest-benchmark` |

### Baseline commands

```bash
# Wall time and peak RSS of a command — repeat to see variance
for i in 1 2 3 4 5; do /usr/bin/time -f 'elapsed=%es user=%Us sys=%Ss maxrss=%MKB' ./run.sh; done 2>&1 | tee /tmp/perf-baseline.log

# Statistical comparison of two commands (hyperfine, if installed)
hyperfine --warmup 2 './run-old.sh' './run-new.sh'

# Python function-level profile — deterministic sort by cumulative time
python3 -m cProfile -s cumtime -o /tmp/prof.out script.py
python3 -c 'import pstats; pstats.Stats("/tmp/prof.out").sort_stats("cumtime").print_stats(25)'

# Sampling profiler on a running process — no code change, low overhead (py-spy, if installed)
py-spy record -o /tmp/profile.svg --format speedscope --pid <pid> --duration 30
py-spy top --pid <pid>

# Linux-wide hot spots with symbols on the running process (perf, if installed and permitted)
perf stat -d ./run.sh
perf record -F 99 -g -- ./run.sh && perf report --stdio | head -40

# CPU-time breakdown by syscall
strace -c -f ./run.sh
```

Record the numbers **before** changing anything: the command, the environment (CPU governor, background load, dataset size, warm vs. cold cache), and the raw output. Store profiles under `/tmp/`, never in the project tree.

Repetition rules: run at least 5 times, discard the first run or warm up first, report the **median** and the spread (min/max or standard deviation), and compare like with like — same machine, same input, same build flags, same cache state.

## 2. Identify the bottleneck

Profile output ranks where time goes. Read it top-down and classify the top entries before optimizing anything:

| Class | Signature in the profile | Typical direction |
|---|---|---|
| **CPU hot spot** | One function owns a large `% cumulative` / self time; flame graph has a wide tower | Algorithm, data structure, or vectorization — not micro-optimizations |
| **Algorithmic complexity** | Time scales super-linearly with input size (double N, time ×4) | Replace O(n²) scan with a dict/set lookup; hoist work out of loops |
| **I/O — disk or network** | Time in `read`/`write`/`recv`/`send`, or DB driver calls; CPU mostly idle | Batch, cache, avoid the round trip, add an index, prefetch |
| **Locks / serialization** | Threads or tasks waiting; low CPU utilization despite concurrency | Widen the critical section's scope, shard the lock, reduce contention |
| **Allocation churn** | Many small objects; GC time visible; high allocation rate | Reuse buffers, use `__slots__`, stream instead of materializing |
| **Startup / import cost** | Time before the first useful work; cold process is slow, warm is fast | Lazy-import, trim dependencies, cache compiled artifacts |
| **Latency hiding a throughput problem** | Single-request latency acceptable, throughput collapses under concurrency | Measure under load, not with a single request |

Rules:
- **The top of the profile is the target.** Work on the item that owns the largest share; a 2× gain on a 3% function is invisible.
- **Confirm with a second view.** A hot line in `cProfile` plus a wide frame in the flame graph is a confirmed hot spot; either alone can be an artifact (e.g., profiler overhead inflating tiny function calls).
- **Find the complexity class empirically** when input size matters: time the function at N and at 2N — a 4× jump points at O(n²), a 2× jump at O(n log n) or O(n). Let scaling behavior, not intuition, set the direction.
- **Memory**: take two snapshots with `tracemalloc` (`snapshot_before = tracemalloc.take_snapshot()` … `snapshot_after = tracemalloc.take_snapshot()`; `stats = snapshot_after.compare_to(snapshot_before, 'lineno')`), then read `top_stats[:10]` to see which lines allocate the most.
- **I/O**: `strace -c` gives syscall counts; a database query log gives the query count per request. An N+1 query pattern shows up as a query count that scales with row count.

## 3. Improve — one hypothesis at a time

Form the optimization as a hypothesis tied to the measurement: "The profile shows 70% in `parse_rows`; replacing the per-row regex with a split-based parser should cut total time by ~50%."

- **One change per measurement.** Two optimizations at once mean you cannot attribute the gain — or the regression — to either.
- **Cheapest credible change first.** Reordering a check, caching a repeated computation, or batching a query is usually a smaller diff than a rewrite, and often captures most of the win.
- **Keep the baseline code reachable** until the re-measurement is done — do not delete the old path in the same edit as the optimization.
- **Note every behavioral assumption** the optimization relies on (input is sorted, duplicates do not matter, float precision tolerance), and add a test for each one you are about to break.

## 4. Re-measure — identical conditions, statistical honesty

Re-run **exactly the baseline command** from §1 on the same input, machine, and cache state. Then judge the result honestly:

```bash
# Same loop, same command — compare the medians, not the best runs
for i in 1 2 3 4 5; do /usr/bin/time -f 'elapsed=%es user=%Us sys=%Ss maxrss=%MKB' ./run.sh; done 2>&1 | tee /tmp/perf-after.log

# hyperfine reports mean ± σ and the change; require the interval to exclude zero
hyperfine --warmup 2 './run-old.sh' './run-new.sh'
```

- **Report median and spread** for both runs, then the delta. A 5% change inside a ±10% noise band is not a result.
- **Require the improvement to exceed the noise.** `hyperfine` prints "Faster: 1.30 ± 0.05 times"; an interval that straddles 1.0 means no demonstrated change.
- **Small effects need more samples.** If a single run takes milliseconds, time a loop of 1,000 iterations; `timeit` (`python3 -m timeit -s 'from pkg import f' 'f(x)'`) and `pytest-benchmark` exist for this.
- **Watch the other metrics.** A latency gain that doubles peak RSS or CPU is a trade-off, not a win — report it as such.

## 5. Confirm no functional regression

An optimization that changes behavior is a bug. Before calling it done:

- **Run the full test suite** — the project's real command, exit 0.
- **Check edge cases explicitly** — empty input, single element, very large input, unsorted input, duplicate keys. A fast path that assumes sorted input must be guarded or documented.
- **Exercise the real surface** (`verification` skill, layer 3) — the CLI, endpoint, or library call the user touches.
- **Compare outputs** where feasible: run old and new on the same input and diff the results (`diff <(./run-old.sh data) <(./run-new.sh data)`).

If speed and correctness conflict, correctness wins. Report the trade-off rather than shipping the faster, wrong version.

## 6. Pitfalls

- **Optimizing without measuring.** Without a baseline, an "improvement" is unverifiable and often makes things slower.
- **Trusting a micro-benchmark.** A tight `timeit` loop that fits in cache, gets special-cased by the interpreter, or omits the real workload's branch pattern does not predict production. Confirm a micro-benchmark win at the application level.
- **Profiling overhead distortion.** `cProfile` inflates the cost of small, frequently called functions; verify with a sampling profiler (`py-spy`, `perf`) before acting on a call-count-heavy profile.
- **Measuring under the wrong conditions.** Cold vs. warm cache, CPU frequency scaling, background load, debug vs. release build — a comparison that changes any of these is not a comparison.
- **Breaking behavior for speed.** Replacing exact arithmetic with floats, dropping validation, or changing sort stability — every one is a regression even if the benchmark improved.
- **Optimizing the wrong thing.** A 10× speedup on a function that is 1% of the runtime is invisible; work on the profile's top entry.

## Quick reference

| Situation | Do |
|---|---|
| "It's slow" | Measure first: `/usr/bin/time` ×5 → record median and spread → then profile |
| Where is the time going? | `cProfile` / `py-spy` / `perf` → classify CPU, I/O, locks, allocation, complexity |
| Scaling with input? | Time at N and 2N — ×4 says O(n²) |
| Which change? | One hypothesis tied to the top profile entry; cheapest credible change first |
| Did it work? | Same command, same conditions, ≥5 runs, median ± spread; improvement must exceed noise |
| Is it still correct? | Full suite + edge cases + real surface + old/new output diff |
