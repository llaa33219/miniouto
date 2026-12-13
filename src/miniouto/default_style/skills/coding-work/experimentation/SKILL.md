---
name: experimentation
description: Read when testing or prototyping multiple approaches in an isolated scratch environment before applying changes to the project tree.
---

# Experimentation — test hypotheses before touching the project

Working method for pre-application exploration: form a falsifiable hypothesis, design a controlled reproducible test, run it in an isolated environment without polluting the repository, record measured observations, decide whether to adopt/reject/revise, and validate cleanly if promoted into real code.

**How this differs from `verification`:** `experimentation` happens **before** editing project files — it compares options, probes unfamiliar APIs/tools, or tests an uncertain mechanism cheaply. `verification` (`~/.miniouto/skills/coding-work-skills/skills/verification/SKILL.md`) happens **after** editing project files — it proves the applied change passes build, lint, tests, and real-surface checks.

## 1. When to experiment vs. implement directly

| Situation | Action |
|---|---|
| Approach is clear and well-covered by existing project patterns | Implement directly (`implementation-craft`) |
| Multiple candidate designs/libraries/configs with unclear behavior or tradeoffs | **Experiment first** |
| Unfamiliar API edge case, OS/runtime quirk, or shell pipeline whose actual output is uncertain | **Experiment first** |
| Risky refactor or migration step where a small throwaway probe avoids hours of rework | **Experiment first** |

## 2. Form a falsifiable hypothesis

Never "poke around to see what happens." Write a one-sentence hypothesis and an explicit pass/fail criterion before writing a line of test code.

```
Hypothesis:  Switching JSON parsing from stdlib json to orjson cuts 50 MB payload load time by >50%
             while preserving UTF-8 surrogate error handling.
Success bar: Median load time drops ≥50% over 5 runs AND invalid-UTF8 input raises the expected exception.
Fallback:    If exception semantics differ or speedup <30%, reject and keep stdlib json.
```

If you are comparing alternatives (A vs. B vs. baseline), list the exact axes you will judge (correctness, latency, memory, ergonomics, dependency footprint, failure behavior) up front so you do not shift goalposts after seeing output.

## 3. Design a controlled, reproducible experiment

An uncontrolled test produces anecdotes, not evidence.

- **Control variables — change one factor per run.** Hold input data, environment variables, runtime version, and flags constant across runs; vary only the approach under test.
- **Include a baseline (control group).** Measure the current behavior on the exact same input and machine before testing candidates.
- **Make inputs deterministic and reusable.** Save the test input/script in the scratch directory so every candidate runs against identical data and any result can be re-run verbatim.
- **Check environment parity.** Record how the scratch setup differs from production (Python/Node version, installed packages, dataset size, concurrency, OS/container limits). An experiment that omits a production constraint (e.g., cold cache, auth headers, real payload shape) can pass in scratch and fail in the repo.

## 4. Isolate the environment — never pollute the project tree

All scratch code, data, throwaway venvs, and probes live outside the repository (under `/tmp/exp-<topic>-$$/` or `mktemp -d`). **Never leave experimental files, temporary dependencies, or trial edits inside the tracked tree.**

```bash
EXP_DIR=$(mktemp -d /tmp/exp-topic-XXXXXX)
printf 'Scratch dir: %s\n' "$EXP_DIR"
```

Isolation patterns by need:

| Need | Isolated command |
|---|---|
| Throwaway Python script using project's current venv | `uv run python "$EXP_DIR/probe.py"` (reads project without modifying it) |
| Testing a candidate dependency not in `pyproject.toml` | `uv run --no-project --with <pkg> python "$EXP_DIR/probe.py"` or `uv venv "$EXP_DIR/venv" && uv pip install --python "$EXP_DIR/venv/bin/python" <pkg>` |
| Testing edits against a copy of the repo without dirtying the working tree | `git worktree add --detach "$EXP_DIR/wt" HEAD` … and when done: `git worktree remove "$EXP_DIR/wt"` |
| Scratch SQLite / fixture files / HTTP server | Create files and sockets strictly inside `"$EXP_DIR"` |

Rules:
- Never `pip install` or `uv add` speculative packages into the project's environment or `pyproject.toml` during exploration.
- **Do not `git stash`**, `git checkout --`, or overwrite uncommitted user work to clear space for a trial — a stash is a write to the working tree; use a `git worktree` in `/tmp` instead.
- Clean up scratch worktrees (`git worktree remove "$EXP_DIR/wt"`) and explicit temporary files you created when the experiment concludes.

## 5. Run and record real observations

Capture exact commands, inputs, exit codes, timing, and raw output — never summarize from memory.

```bash
# Minimal repeatable harness: record environment, run baseline + candidate, log output
{
  printf 'date=%s python=%s\n' "$(date -Iseconds)" "$(python3 --version)"
  for mode in baseline candidate_a candidate_b; do
    printf '=== %s ===\n' "$mode"
    /usr/bin/time -f 'elapsed=%es maxrss=%MKB exit=%x' \
      uv run python "$EXP_DIR/probe.py" --mode "$mode" --input "$EXP_DIR/sample.json"
  done
} > "$EXP_DIR/results.log" 2>&1
rwe read "$EXP_DIR/results.log"
```

For each trial, log:
- **Setup**: exact command, runtime/package versions, input size/hash.
- **Outcome**: exit code, measured metric(s), stdout/stderr signal, and any failure/edge-case behavior.
- **Anomalies**: warnings, flakiness across repeated runs, resource spikes, or unexpected side effects.

Test **at least one failure or edge-case input** during the experiment (empty input, malformed data, timeout, missing permission). An approach that looks clean on a toy happy path often breaks on the real edge case.

## 6. Judge: adopt, reject, or revise

Evaluate the recorded log against the success bar written in §2:

| Outcome | Next step |
|---|---|
| **Hypothesis confirmed** (meets success bar, edge cases hold, parity gaps acceptable) | Promote to an implementation plan (§7) |
| **Hypothesis refuted** | Record what was ruled out and why; test the next single alternative or keep the baseline |
| **Inconclusive** (noisy measurements, hidden variable, parity gap too large) | Tighten the test — isolate the confounding variable, increase sample size, or mirror the missing production constraint — and re-run once |

Stop experimenting as soon as a decision is supported by data. Two to three targeted experiments beat ten aimless tweaks.

## 7. Promote findings to real implementation

Experimental code is **evidence, not production code**. Do not copy-paste a quick scratch script straight into the repository.

1. **Translate cleanly** into the project's architecture, naming, typing, error handling, and manifest rules (`implementation-craft` skill).
2. **Add real project tests** covering the behavior and edge cases the experiment proved matter.
3. **Re-verify in the real tree** using the `verification` skill (build, lint, typecheck, tests, and real-surface check) — scratch pass never substitutes for post-application verification.
4. **Report concisely**: state the hypothesis, the alternatives tested, the measured numbers/observations that drove the choice, and any remaining parity risk.

## 8. Pitfalls

- **Leaving experimental debris in the project tree** — stray probe scripts, unrequested lockfile bumps, commented-out trials, or dirty `git status`.
- **Changing multiple variables at once** — switching library, batch size, and serialization format in one trial makes it impossible to tell which change caused the effect.
- **Concluding without measurements** — "seemed faster" or "looks cleaner" without recorded output is guesswork.
- **Toy-input bias / environment mismatch** — testing with 10 rows when production sends 100,000, or testing with an unlocked local version that differs from the project's pinned runtime.
- **Promoting prototype code verbatim** — scratch scripts skip error handling, typing, cleanup, and project conventions.
- **Endless prototyping** — refining a throwaway probe past the point where the decision is already settled.

## Quick reference

| Step | Rule |
|---|---|
| Hypothesis | One falsifiable sentence + explicit pass/fail bar before coding |
| Control | Vary one factor at a time; always run the baseline on identical input |
| Isolation | `mktemp -d /tmp/exp-...`, `--no-project --with`, or `git worktree` — zero repo pollution |
| Observation | Log exact command, versions, exit code, measurements, and edge-case behavior |
| Decision | Adopt / reject / revise against the pre-stated bar |
| Promotion | Re-implement cleanly (`implementation-craft`) + verify in real tree (`verification`) |
