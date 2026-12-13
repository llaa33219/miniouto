---
name: performance-analysis
description: Read when something is slow, hangs, or uses too much memory and the cause is not yet known — before optimizing anything. Covers establishing a baseline with a repeated, statistical timing, profiling to find the bottleneck rather than guessing it, forming one improvement hypothesis at a time, re-measuring under identical conditions, and proving the gain is real and the behavior unchanged. Tools: timeit, cProfile/pstats, py-spy, hyperfine, -X importtime. Read when the brief names latency, throughput, startup time, or memory, and at L7 when a performance claim still rests on a feeling.
---

# Performance analysis — measure, find the bottleneck, prove the gain

Working method for "it is slow": establish a **baseline** that is repeated and reported as numbers, **profile** to find where the time actually goes, change **one** thing on a stated hypothesis, **re-measure** under identical conditions, and prove both that the gain is real and that the behavior did not change. Optimizing before measuring is the failure this skill exists to prevent: the slow part is almost never the part that looks slow, and an "optimization" with no before-and-after is a refactor with a performance story attached.

## 0. Where this sits

This skill is the procedure for a performance task; who runs which step follows the style's roles:

| Step | Who | Why |
|---|---|---|
| Baseline, profile, re-measure | The **owning `editor`**, or a `commander` for a long benchmark | Measurement is read-only on the source; the editor owns the fix |
| Choosing **which** bottleneck to attack, when two compete | A `thinker` (`design-analysis`) | A tradeoff between latency, memory, and complexity is a design question |
| An independent confirmation of the claimed gain | A `validator` | The claim "2× faster" is a claim until someone else runs the same command |

A performance change without a baseline number in the brief is underspecified: **stop and report**. "Make it faster" has no pass criterion; "p95 under 200 ms, measured by X" does.

## 1. Baseline — before touching anything

A single run is an anecdote. The baseline is **repeated, reported as a distribution, and recorded** — because after the change you will run exactly the same command and compare.

```bash
# Python code: timeit repeats and reports; the min is the least-noised estimate, the median the honest one
python3 - <<'PY'
import timeit, statistics
t = timeit.repeat("sum(i * i for i in range(20000))", number=200, repeat=5)
print("runs:", [round(x, 3) for x in t])
print(f"min={min(t):.3f} median={statistics.median(t):.3f} mean={statistics.mean(t):.3f} stdev={statistics.stdev(t):.3f}")
PY
```

| Timing tool | Use it when | Command |
|---|---|---|
| `timeit` (stdlib) | A Python function or snippet | `python3 -m timeit -s 'from mod import f' 'f()'` — or the `repeat` form above for a distribution |
| `bash`'s `time` | A whole command, once, roughly | `bash -c 'TIMEFORMAT="%R"; time ./cmd'` — prints the real seconds. (GNU `/usr/bin/time` is often not installed; the builtin is.) |
| **`hyperfine`** | Two commands to compare, or one command's distribution with outlier handling | See §1.1 |
| A stopwatch in the code | Only the region of interest inside a long run | `t0 = time.perf_counter()` … `time.perf_counter() - t0` |

**Record the baseline in the plan**: the command, the numbers, the machine state. A baseline you cannot re-run identically is not a baseline.

### 1.1 hyperfine — and the trap in installing it

`hyperfine` is the Rust command-line benchmarker. It is **not on PyPI as that tool**: the PyPI package named `hyperfine` is an unrelated project (0.1.3, no executable), so `uvx hyperfine` fails with `Package hyperfine does not provide any executables`. Get the real one from its GitHub release, into `/tmp`, with no install and no root:

```bash
curl -sL -m 60 -A 'Mozilla/5.0' \
  'https://github.com/sharkdp/hyperfine/releases/download/v2.0.0/hyperfine-v2.0.0-x86_64-unknown-linux-musl.tar.gz' \
  -o /tmp/hyperfine.tgz
tar -xzf /tmp/hyperfine.tgz -C /tmp
/tmp/hyperfine-v2.0.0-x86_64-unknown-linux-musl/hyperfine --version        # → hyperfine 2.0.0
```

```bash
HF=/tmp/hyperfine-v2.0.0-x86_64-unknown-linux-musl/hyperfine
$HF --warmup 1 --min-runs 5 'python3 before.py'                             # one command: mean ± σ, min … max
$HF --warmup 1 --min-runs 5 'python3 before.py' 'python3 after.py'         # two: adds "Summary: … faster" with the ratio
```

It reports `mean ± σ` and min…max, which is why it beats a hand-rolled loop: the σ tells you whether a 3% difference means anything. (It prints per-command and, for two commands, a `Summary` line such as `-91.9%  (12.3x faster)`.) When it is not available and downloading is not appropriate, fall back to `timeit.repeat` or a shell loop with `date +%s%N` — and say which you used, because the two are not comparable.

## 2. Profile — find where the time goes

A profiler answers *where*, with numbers. Guessing answers where it *feels* like it goes.

| Tool | Answers | Overhead | Works on |
|---|---|---|---|
| `cProfile` | Which **Python** functions, by call count and cumulative time | High (2–10×) — it distorts the very thing it measures, and says nothing about time inside C extensions except as one block | Any Python process |
| `py-spy` | **Sampling** — where the interpreter is at each tick; low overhead; sees native frames with `--native` | Low — it can run on a live process | Any Python process, own child or by PID |
| `-X importtime` | Startup cost: which **imports** are slow | None worth noting | Startup only |
| `perf` | **Everything** the kernel sees — native code, syscalls, cache misses | Sampling | Linux; needs the `perf` binary and often `perf_event_paranoid` lowered — frequently absent and root-gated. Check first; do not install it with sudo |

```bash
# cProfile: text table, sorted by cumulative time — read the top few rows
python3 -m cProfile -s cumtime script.py | head -20

# cProfile to a file, then query it — sort by tottime to find the SELF time (the real cost), not the call tree
python3 -m cProfile -o /tmp/prof.out script.py
python3 -c 'import pstats; pstats.Stats("/tmp/prof.out").sort_stats("tottime").print_stats(10)'
python3 -c 'import pstats; pstats.Stats("/tmp/prof.out").sort_stats("cumtime").print_callers("hot_function")'   # who calls it

# py-spy via uvx (no install): record for N seconds and write a text-readable raw profile
uvx py-spy record -o /tmp/spy.txt -f raw -d 5 -- python script.py
# Raw lines are "<stack;frames;separated;by;semicolons> <sample-count>" — aggregate by any frame with awk:
awk '{n=$NF; sub(/ [0-9]+$/,""); split($0,a,";"); for(i=1;i<=length(a);i++) s[a[i]]+=n; tot+=n} END{for(k in s) printf "%5.1f%%  %s\n", 100*s[k]/tot, k}' /tmp/spy.txt | sort -rn | head
# A flamegraph (needs a browser to read): -f flamegraph → /tmp/spy.svg; -f speedscope → /tmp/spy.json

# Startup: which import costs the most (self time, cumulative time, name) — the last column's tree is the call order
python3 -X importtime -c 'import mypackage' 2>&1 | sort -t'|' -k2 -nr | head -15
```

**`py-spy top` needs a terminal.** Under a tool-driven shell it exits with `Error: Not a tty (os error 25)`. Use `record -f raw` and the awk above instead — same data, text form.

**Read a profile correctly:**

- `tottime` is the time **in** the function; `cumtime` includes everything it calls. A function with high `cumtime` and low `tottime` is just the top of a tree — the cost is below it. Sort by `tottime` to find the leaves that burn the time.
- `ncalls` is a diagnosis on its own. A cheap function called 4 million times is the bottleneck (`<genexpr> 4000200 calls` in the run above) — and the fix is to call it fewer times, not to make it faster.
- A profile run is **not** a timing. `cProfile`'s overhead inflates everything; use it to find the ratio between functions, then go back to `timeit`/`hyperfine` to measure the fix.
- One profile is one workload. Profile the workload that is actually slow in the complaint, with its real input size.

## 3. One improvement at a time

From the profile, pick the **top** item by self-time — or the top by call count when a leaf dominates — and form one hypothesis in the form *change → expected effect*:

- "Replace the generator in `hot()` with a list comprehension → fewer bytecode ops per element → ~30% off `hot`'s self time."
- "The same row is fetched 200 times per request (N+1) → batch it into one query → 199 fewer round-trips."

Then **change exactly that one thing** and re-measure. Two optimizations in one measurement and you know the total but not which one paid — and the useless one stays in the codebase.

Before optimizing, state **what the code must still do**. A performance change is a behavior-preserving change by definition; write the behavior down so the regression check (§5) has something to check against.

## 4. Re-measure — identical conditions

The comparison is only valid when everything but the change is the same:

- **Same command, same input, same run count.** Copy the baseline command verbatim.
- **Same machine state.** No other heavy process; no compile cache warm on one side and cold on the other (`--warmup 1` exists for this).
- **Same definition of the statistic.** Compare median to median, or min to min — not the best of five after to the worst of five before.
- **Interleave when the machine is noisy.** Run before, after, before, after — a drift then shows up as drift, not as a gain.

| Result | Reading |
|---|---|
| Gain ≫ the baseline's σ | Real. Report it with both numbers and the σ. |
| Gain is within the σ | **Noise.** Not a result. Either raise the run count until the σ shrinks, or revert the change — an "optimization" that does nothing is complexity. |
| Faster, but the profile moved the cost elsewhere | Progress only if the total moved. Report the new bottleneck. |
| Slower | The hypothesis was wrong. Revert; that is a result too — record it so nobody retries it. |

## 5. Prove the behavior is unchanged

A faster program that computes the wrong answer is not faster. For a performance change:

1. **The existing tests pass** — narrow, then wide (`verification` §1).
2. **The output is identical on the real input.** Run before and after on the same input and `diff` the outputs — for anything deterministic, this is the strongest possible regression check and it takes one command:

```bash
python3 before.py --input sample.json > /tmp/before.out
python3 after.py  --input sample.json > /tmp/after.out
diff /tmp/before.out /tmp/after.out && echo "identical"
```

3. **The edges still hold** — empty input, the largest input, the malformed input. Optimizations love to break on the empty case (an empty `range`, a zero-length batch, a missing fast path).

## 6. Traps

- **Optimizing before measuring.** The expensive-looking loop is 2% of the time; the unnoticed serialization is 60%.
- **n = 1.** One run before and one after, and a 5% difference celebrated. Report a distribution with its σ, or report nothing.
- **Trusting `cumtime`.** The function at the top of every stack has the highest `cumtime` and may cost nothing itself. Sort by `tottime`.
- **Timing under the profiler.** `cProfile` inflates absolute numbers. Profile to locate; time without it.
- **A cold/warm mismatch.** The first run pays for imports, JIT warm-up, page cache. `--warmup`.
- **Cherry-picking the statistic.** Best-of-5 after vs mean-of-5 before. Same statistic on both sides.
- **The benchmark that is not the workload.** It got 3× faster on 10 items and the complaint is about 10 million.
- **Measuring on a machine under load.** A concurrent build, a browser, another benchmark. Interleave, or wait.
- **The silent behavior change.** Faster because it skipped a validation, dropped a row, or changed float summation order. The `diff` of outputs (§5) is the check.
- **Micro-optimizing past the need.** The target was p95 < 200 ms and it is at 120 ms. Stop. The remaining 40% is not worth its complexity.
- **`uvx hyperfine`.** It is not the benchmarker (§1.1). And `perf` is often absent — check `command -v perf` before planning around it.
- **`py-spy top` without a terminal.** It fails; `record -f raw` does not.

## 7. Procedure

1. Read the brief for the **target**: a number and a measuring command. No target → stop and report.
2. Baseline: repeat the measurement, record the distribution and the exact command (§1).
3. Profile the real workload: `cProfile`/`pstats` for Python functions, `py-spy` for sampling or a live process, `-X importtime` for startup (§2). Read by `tottime` and `ncalls`.
4. Write down the behavior that must not change (§3).
5. One hypothesis, one change (§3).
6. Re-measure with the identical command and statistic; a gain within the σ is noise and is reverted (§4).
7. Prove the behavior unchanged: tests, and `diff` of outputs on the real input (§5).
8. Repeat from step 5 for the next bottleneck, **until the target is met** — then stop.
9. Report: target, baseline, after, the command, and the behavior check.

## 8. Report

The report is the **Output format** of the owning role's body in your system prompt — that template is the contract the parent reads, and it is not repeated here. A performance change adds four lines under **Behavior delivered**:

```
Target:     <the number from the brief> — measured by <command>
Baseline:   median X ms ± σ (n=<runs>)   →   After: median Y ms ± σ (n=<runs>)   (<ratio>×, same command)
Bottleneck: <function / query / import> at <file:line> — <tottime | ncalls | %> of the profile
Behavior:   tests pass (narrow + wide) · output diff on <input>: identical · edges hold
```

A **Baseline** with no σ and no run count is not a baseline. An **After** measured with a different command than the baseline is not a comparison.

## 9. Rules

The rules that bind the role taking the measurement — write scope, no commit without authorization, no fabrication, stay in scope, surface errors verbatim — are the **What you do** and **Hard rules** sections of that role's body in the system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins. Three follow from them and are restated because this skill is where they bite: profiling artifacts go under **`/tmp`**, never into the project tree; a performance tool is **never installed with sudo**; and a gain is never reported **without the baseline it was measured against**.
