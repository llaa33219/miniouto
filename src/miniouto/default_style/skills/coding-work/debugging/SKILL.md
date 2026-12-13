---
name: debugging
description: Read when running a debugging loop on a bug — reproducing it minimally, isolating the cause hypothesis by hypothesis, applying a minimal fix, and confirming no regression.
---

# Debugging — the reproduce → isolate → fix loop

Working method for the editor's execution loop when a change is a bug fix: reproduce the symptom with a minimal case, isolate the cause one hypothesis at a time, bisect when lost, instrument to observe real values, fix minimally at the cause, and confirm the fix holds without regressions.

**Division of labor.** This skill is the *execution* loop — read it when the brief says "fix this bug". It is written for the role that can edit files. For the *analysis* side — reasoning about a symptom history, weighing alternative root causes without touching files — follow the `design-analysis` skill (`~/.miniouto/skills/coding-work-skills/skills/design-analysis/SKILL.md`), the `thinker`'s working method. When the brief names both, read both. The rules that bind any edit are in the `implementation-craft` skill (`~/.miniouto/skills/coding-work-skills/skills/implementation-craft/SKILL.md`) — read → plan → edit → verify, minimal diff, tests for changed behavior.

**Division of labor (verification).** The `verification` skill's §3 carries the hypothesis-driven debugging rules that bind every fix — never change code "to see what happens", one hypothesis at a time, cheapest test first, fix at the cause, and the two-failed-attempts stop rule. **Those rules are not repeated here as rules.** This skill is the execution procedure behind them: what to do, in order, with real commands, when those rules say to reproduce, isolate, instrument, and bisect.

## 1. Reproduce first — the minimal case

A bug you cannot reproduce is a bug you cannot prove fixed. Before forming any hypothesis, produce **the smallest reliable trigger**.

- **Read the actual error.** Full text: the last line names the exception; the first frame inside the project names where it surfaced. `rwe read` the log file if the trace is in one.
- **Reduce the trigger.** Strip input, config, and steps until removing one more makes the bug disappear. A 3-line reproducer beats a 20-step script: it is faster to iterate on and becomes the regression test.
- **Make it deterministic.** If the bug is timing-, order-, or state-dependent, pin the variable that makes it flaky: fix the seed, serialize with `sleep`/`time.sleep(0)` points only to prove the mechanism (never as a fix), run N times in a loop until you can trigger it on demand. A loop that reproduces it 1-in-50 is still a reproducer — record the rate.

```bash
# Reproducer: a throwaway driver that triggers the bug — keep it out of the project tree
mkdir -p /tmp/debug-<topic> && cd /tmp/debug-<topic>
uv run --project /path/to/project python - <<'PY'
import sys; sys.path.insert(0, '/path/to/project/src')
from pkg.mod import func
func("the input that fails")           # expect: ValueError: ...
PY
```

Write the reproducer where the project's tests live only if it will become the regression test (§5); otherwise keep it in `/tmp`.

Write down the **symptom history** from the start — what triggers it, what you observe, what each hypothesis and observation ruled out. The two-attempt rule (§3) hands exactly this history to a `thinker`, and the parent's report needs it too.

## 2. Isolate — one hypothesis at a time

Every edit is the test of a stated hypothesis: "X because Y", specific enough to be wrong.

```
1. STATE     → "X because Y" — one sentence, falsifiable
2. PREDICT   → what you will see at the suspect point if it is true
3. TEST      → the cheapest observation that discriminates it (instrument, §4)
4. OBSERVE   → read the real value; compare with the prediction
5. CONCLUDE  → confirmed: fix at the cause (§5) · refuted: new data, back to 1
```

- **Start where the wrong value first exists, not where it is noticed.** A traceback names where the error surfaced; the cause is usually upstream. Walk the value backwards: where was it last correct?
- **Cheapest discriminating test first**: a `grep` of the call sites, a print at the boundary, `python -c` on the suspect function with the failing input — before a debugger, before a rewrite.
- **One hypothesis, one observation, one edit.** Two hypotheses tested at once teach nothing: a changed result cannot be attributed.
- **Account for the whole history.** A hypothesis that explains three of four prior observations is probably wrong — find the one that explains all four.

## 3. When lost — bisect

When no hypothesis survives, stop guessing and start halving the search space. Narrowing is progress even before you understand the cause.

| What regressed | Command |
|---|---|
| Behavior changed across commits | `git bisect start <bad> <good>` → test → `git bisect good` / `git bisect bad` → repeat → `git bisect reset` |
| A regression with a known automated check | `git bisect run uv run pytest tests/test_x.py -q -p no:randomly` |
| Which of several inputs/steps causes it | Comment out half the path; halve the input; disable half the middleware/plugins |
| Which layer (client / network / server / DB) | Observe at each boundary in turn (§4): log the request, the response, the query |
| A dependency update | `uv lock --upgrade-package <pkg>` back to the prior version in a scratch env (`experimentation` §4) rather than in the project |

Bisect discipline:
- **Use a fixed check.** The same command decides good/bad every step — a flaky check corrupts the whole bisect.
- **Do not bisect a dirty tree.** `git bisect` moves HEAD; stash nothing — instead run the bisect in a scratch worktree: `git worktree add /tmp/bisect-wt <good>` and bisect there, `git worktree remove /tmp/bisect-wt` when done.
- **The first bad commit is data, not the answer.** `git show <commit> --stat` then read the diff; it names the path to read closely.

## 4. Instrument — observe the real value

"Print debugging" is legitimate when it is a measurement, not a guess. Confirm a hypothesis by reading the actual value at the suspect point.

- **Add temporary logging or a print** at the suspect point, printing the value **with a label** and enough context to be meaningful: `print(f"DBG before parse: type={type(x)!r} len={len(x) if hasattr(x,'__len__') else '?'} {x!r}", file=sys.stderr)`.
- **Assertions as probes**: `assert isinstance(x, bytes), f"got {type(x)}"` fails loudly at the exact point where the invariant breaks.
- **A debugger when prints are not enough** — conditional breakpoints, stepping, stack inspection:
  - Python: `breakpoint()` in source, `pytest --pdb` / `pytest -x --pdbcls=IPython.terminal.debugger.Pdb` (if IPython is installed), `python -m pdb script.py`, or `python -i -m pdb -c 'b pkg/mod.py:42' -c c script.py`
  - Node: `node --inspect-brk script.js` then attach Chrome DevTools or `node inspect script.js`; `node --inspect-brk node_modules/.bin/jest --runInBand`
  - JavaScript in a browser: DevTools breakpoints; from automation, the `computer-gui` skill for a real browser
  - Go: `dlv test ./pkg/...` or `dlv exec ./bin/app` (Delve) when installed
  - Rust: `rust-gdb` / `rust-lldb`, or `RUST_BACKTRACE=1` for a full backtrace
- **Watch a live value without a debugger**: `watch -n1 'cat /tmp/state.json'`, `tail -f app.log | grep --line-buffered pattern`, `strace -f -e trace=openat,write -p <pid>` (own processes only), `lsof -p <pid>`, `curl -v` to see the actual HTTP exchange.
- **Remove every instrument before the fix is done** — a debug print is leftover debris in the final diff. Check with `git diff | grep -n 'DBG\|breakpoint()\|pdb'`.

## 5. Fix minimally, at the cause

- **Fix the cause, not the symptom.** Do not wrap the symptom in `try/except` unless the error is genuinely expected there — say so if you do. Catching to silence hides the real defect and moves the failure somewhere harder to debug.
- **Minimal, local, pattern-conforming** — the `implementation-craft` skill's §4 craft rules apply in full.
- **Add or update a test for the fixed behavior** — see §6; a fix without one is incomplete.

## 6. Confirm the fix and check for regressions

1. **The original reproducer passes** — the same command that failed before now exits 0.
2. **The minimal reproducer becomes a regression test** — a test that fails without the fix and passes with it. The cleanest proof is running it before the fix exists — **never a bare `git stash`** to set the fix aside, because that takes a new test in a tracked file with it (`implementation-craft` §5 has the path-scoped form).
3. **Run layers 1–3 of `verification`**: focused tests → the suite the project runs → the real surface, including the failure path.
4. **Re-read the diff** — instruments removed, only the lines that must change, no debris.

## 7. Pitfalls

- **Fixing without a reproducer.** Without a trigger you cannot tell a fix from a coincidence.
- **Testing several hypotheses at once.** Two edits at once mean you learn nothing from the result.
- **Masking the symptom.** A bare `except: pass`, a retry that hides the error, a "temporary" workaround left in place — the cause stays and resurfaces elsewhere.
- **Guessing in a loop.** Three consecutive edits without an observation between them is trial and error; stop and instrument (§4) or bisect (§3).
- **Leaving instruments in the diff.** Debug prints and `breakpoint()` in committed code are debris; `git diff | grep` for them before reporting.
- **Bisecting a dirty tree.** `git bisect` moves HEAD; run it in a scratch worktree.

## Quick reference

| Situation | Do |
|---|---|
| A bug report | Read the error → reduce to a minimal trigger → record the rate if flaky |
| No hypothesis survives | Bisect: `git bisect` in a scratch worktree, or halve the path/input |
| Need the real value | Labeled print at the boundary → `breakpoint()` / `pytest --pdb` → `strace`/`lsof`/`curl -v` |
| Two failed fix attempts on the same bug | Stop. Hand the symptom history to a `thinker` (`design-analysis`). |
| Fix in place | Reproducer passes → regression test → layers 1–3 (`verification`) → instruments removed |
