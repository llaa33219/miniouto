---
name: performance-analysis
description: Read this when something is too slow, too heavy, or too memory-hungry and the cause is not yet known — before optimizing anything, when a user reports latency, when a benchmark must be run, or when a performance fix must be proven. Covers baseline measurement first (profiler, never guessing), bottleneck identification, one improvement hypothesis at a time, re-measurement under identical conditions, and confirming no functional regression. Measurement → bottleneck → improve → re-measure.
---

# Performance analysis

Working method for making something faster or lighter: **measure first, find the bottleneck, change one thing, re-measure the same way, and prove nothing broke.** The loop is measurement → bottleneck → improvement → re-measurement; it repeats until the target is met or the remaining cost is not worth it.

The rule that makes the loop work: **never optimize what you have not measured.** A guess about where time goes is wrong often enough that acting on it wastes the one thing the task has a budget for — attempts. The profiler's output is the evidence; intuition is a hypothesis to test, not a finding.

## 1. Establish the baseline before touching anything

1. **Write down the complaint as a number.** "It is slow" is not a baseline. "The import step takes 8.2 s on a 50 MB file; target is under 2 s" is. Capture the number on the **unmodified** code, first.
2. **Pick the metric that matches the complaint.**

| Complaint | Metric | Tool |
|---|---|---|
| Wall-clock latency of a command or request | total time, p50/p95 over N runs | `time`, wall-clock timing script |
| CPU time inside Python | cumulative and internal time per function | `cProfile` (§2.1) |
| Memory growth or a leak | bytes allocated, peak, top allocating lines | `tracemalloc` (§2.2) |
| A hot loop, no Python-level attribution | native stack samples | `perf`, `py-spy` — when installed (§2.3) |
| Two command-line tools or two builds compared | min/mean/max over many runs | `hyperfine` — when installed (§2.3) |

3. **Make the measurement repeatable.** Same input, same machine state, same command, several runs. Report the spread (min/max or p50/p95), not a single lucky run.

Before relying on any external tool, confirm it exists on this host — a documented command that is not installed fails the run it was meant to prove:

```bash
for t in hyperfine perf py-spy; do command -v "$t" >/dev/null 2>&1 && echo "$t: $(command -v $t)" || echo "$t: absent"; done
```

An absent tool is **not** a blocker: fall back to the standard-library route below and say in the report which tool was unavailable.

## 2. Measure — the routes

### 2.1 CPU time in Python — `cProfile` (standard library)

Profile a script or module directly and sort by cumulative time:

```bash
uv run python -m cProfile -s cumtime path/to/script.py
```

The columns are `ncalls  tottime  percall  cumtime  percall  filename:lineno(function)`. Read **`tottime`** for where time is actually spent inside a function, and **`cumtime`** for which entry points drag that cost in. A function with high `cumtime` and low `tottime` is a caller, not the culprit.

For an application (not a plain script), profile a specific callable and print only the top entries:

```bash
cat > /tmp/prof_<name>.py <<'PY'
import cProfile, pstats, io, sys
sys.path.insert(0, "/abs/path/to/project/src")
from yourpkg.work import the_entry_point          # the callable the complaint is about
pr = cProfile.Profile()
pr.enable(); the_entry_point(); pr.disable()
s = io.StringIO()
pstats.Stats(pr, stream=s).sort_stats("cumtime").print_stats(15)
print(s.getvalue())
PY
uv run python /tmp/prof_<name>.py
```

`sort_stats("tottime")` finds the hot leaf functions; `"cumtime"` finds the expensive call paths. Use both before deciding — they answer different questions.

### 2.2 Memory — `tracemalloc` (standard library)

```bash
cat > /tmp/mem_<name>.py <<'PY'
import tracemalloc, sys
sys.path.insert(0, "/abs/path/to/project/src")
from yourpkg.work import the_entry_point
tracemalloc.start(25)                             # keep 25 frames of allocation traceback
keep = the_entry_point()                          # hold the result: a snapshot after it is freed shows nothing
snap = tracemalloc.take_snapshot()
for stat in snap.statistics("lineno")[:10]:       # top 10 allocating lines, by size
    print(stat)
PY
uv run python /tmp/mem_<name>.py
```

For a leak, take **two** snapshots separated by the suspected workload and use `snap2.compare_to(snap1, "lineno")` — the lines that grew are the leak; absolute size alone does not distinguish a cache from a leak.

### 2.3 External tools — when installed

```bash
py-spy top --pid <PID>                          # live sampling of a running process, no restart needed
py-spy record -o profile.svg -- python script.py   # a flamegraph of one run
perf stat -e task-clock,context-switches,cpu-migrations -- python script.py   # native counters
hyperfine --warmup 2 --runs 10 'cmd-a' 'cmd-b'  # statistical comparison of two commands
```

`py-spy` and `perf` see time that `cProfile` attributes to opaque C extensions and system calls; `hyperfine` is the right tool when the thing being compared is a whole command. Each needs its own install; check first (§1).

### 2.4 Wall-clock timing of a single function

When the question is one function's latency, time it directly with repetitions — cheapest route, and enough when the profiler is overkill:

```bash
cat > /tmp/time_<name>.py <<'PY'
import sys, time, statistics
sys.path.insert(0, "/abs/path/to/project/src")
from yourpkg.work import the_entry_point
runs = []
for _ in range(7):
    t = time.perf_counter(); the_entry_point(); runs.append(time.perf_counter() - t)
print(f"n=7 min={min(runs)*1e3:.2f}ms median={statistics.median(runs)*1e3:.2f}ms max={max(runs)*1e3:.2f}ms")
PY
uv run python /tmp/time_<name>.py
```

## 3. Identify the bottleneck

Read the profile and name the bottleneck as a **specific line or call**, not an area.

1. **Rank, do not skim.** Take the top entries by the metric that matches the complaint (§1). The top one or two entries are the candidates; everything below is noise until they are fixed.
2. **Separate the three usual causes.**

| Cause | Signature in the profile | Typical fix shape |
|---|---|---|
| **Hot loop** | one function with dominant `tottime`, very high `ncalls` | algorithm, data structure, move work out of the loop |
| **Hidden I/O or blocking** | time in `read`/`recv`/`sleep`/`lock`, low CPU | batch, cache, parallelize, remove the round trip |
| **Allocation churn** | many small allocations, high `tracemalloc` counts with modest size | reuse buffers, stream instead of materializing |

3. **Check for the repeated-work smell.** The same function called thousands of times with identical arguments is the most common finding: it is usually a missing cache or a query inside a loop.
4. **State the bottleneck as a claim with evidence** before fixing it: "60% of wall time is `parse_row` (target.py:14), called 1.2M times — one per row, per column."

A profile that shows no dominant entry means the work is genuinely spread out; that is a finding too — report it rather than inventing a target.

## 4. Improve — one hypothesis at a time

1. **Write the hypothesis**: "Caching `parse_row` results by input will remove the 1.2M calls and cut wall time by ~55%."
2. **Change exactly one thing.** Two optimizations in one run make the re-measurement unattributable, and if one regresses you will not know which.
3. **Prefer the cheapest change that could plausibly hit the bottleneck.** Before rewriting an algorithm, try the one-line fix; before adding a cache, try removing the redundant call.
4. **Do not trade correctness for speed silently.** A change that alters observable behavior is a behavior change and goes through the confirm gate — a faster wrong answer is a regression.

If more than one candidate fix exists and the choice is not obvious, compare them in an isolated scratch environment before applying either — read the `experimentation` skill for that loop.

## 5. Re-measure — identical conditions

1. **Same metric, same input, same machine, same run count.** A re-measurement that differs in any of these is not comparable to the baseline, and a non-comparable number proves nothing.
2. **Re-run the baseline immediately before, on the same host**, when the machine may have changed state (other load, thermal). The honest comparison is baseline-now vs candidate-now.
3. **Compare against the target from §1**, not against the previous attempt: report "8.2 s → 3.1 s; target 2 s — not met" as plainly as a pass.
4. **Apply the significance test informally:** if the improvement is smaller than the run-to-run spread, it is not an improvement. Re-run with more repetitions or treat it as noise.
5. **Loop.** Target not met and the profile now shows a new top entry → back to §3 with the new bottleneck. Target met, or the remaining cost is below what the task justifies → stop.

## 6. Confirm no functional regression

A performance change is done only when the **behavior is unchanged** and the tests prove it.

1. **Run the project's real test command** against the change — the full relevant suite, not only the tests near the edit. Read `verification` for how to run it and record evidence.
2. **Diff the observable output** of the unmodified and modified code on the same input where that is possible — identical output is the strongest regression evidence for a pure speedup.
3. **Check the edges the optimization tends to break:** empty input, a single element, very large input, and the error path. An optimization that adds a cache usually breaks the error path first.
4. **Re-profile once at the end** to confirm the bottleneck actually moved, and keep the before/after profile lines in the report as the evidence.

## 7. Common traps

- **Optimizing before measuring.** The guessed bottleneck is frequently not the real one; the fix then costs a review and buys nothing.
- **Measuring once.** A single run is one sample. Timings need repetitions, and the spread decides what counts as an improvement.
- **Comparing across different conditions.** A re-measure after a reboot, on another machine, or on a different input file is a new baseline, not a comparison.
- **Trusting `cumtime` alone.** It attributes a callee's cost to every caller up the stack, so the top of a `cumtime` list is usually `main`. Read `tottime` to find where the time is really spent.
- **Micro-optimizing the 2%.** Fix the dominant entry first; a 2% win in a function that is not the bottleneck is not worth its diff.
- **Leaving profiling artifacts in the tree.** `/tmp/prof_<name>.py`, `time_<name>.py`, and `mem_<name>.py` are throwaway drivers — they live in `/tmp` and never appear in the diff. A profiler hook left in product code is a bug.
- **Skipping the regression check because "it is only a speedup".** Performance changes alter control flow — early returns, caches, batching — and those are where behavior changes hide.
