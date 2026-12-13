---
name: debugging
description: Read when a test, build, or command fails and the cause is not yet known — before editing to fix it. Covers reproducing the symptom narrowly, forming one hypothesis and verifying it before any edit, isolating by bisection (git bisect, comment-out halves, dependency pin), instrumenting with prints/asserts/tracing instead of a debugger, fixing one thing at a time, confirming no regression, and escalating to a deep-thinker after two failed attempts. Read at L4 or L5 the moment a bug surfaces, and whenever verification fails and the fix is not obvious.
---

# Debugging — a hypothesis-driven loop for a failure whose cause is unknown

Working method for the moment something that should work does not: reproduce the symptom at its smallest, turn it into **one** hypothesis about the mechanism, verify that hypothesis with an observation **before** editing, change one thing, and confirm both that the symptom is gone and that nothing else broke. The loop is strict because its failure mode is specific: an unverified change that happens to make a test pass has hidden the bug, and nobody can say why the code now works.

## 0. Where this sits, and what it is not

This is the **execution loop** for a failure: the editor's own procedure from "it fails" to "it passes, and I know why". It is distinct from three neighbors:

| Skill | What it is for | What it does |
|---|---|---|
| **`debugging`** (this) | A failure with an unknown cause, **now**, in code you can run | Run the loop: reproduce → hypothesize → verify → fix → confirm |
| `verification` §4 | The same discipline, summarized for the validation step | States the rule; this skill is the expanded procedure |
| `design-analysis` §3 | A symptom history to **reason** about — a `thinker`'s job when the cause resists | Enumerates candidate mechanisms from supplied evidence; runs nothing |
| `experimentation` | Proving an approach **before** applying it | Confirms an assumption; nothing is broken |

Who runs it: the **owning `editor`** — the role that wrote the change is the role that debugs it, because it has the context. After **two failed fix attempts on the same bug**, stop editing and hand the symptom history to a `deep-thinker` (§6). A `validator` or `commander` that finds a failure reports it; it never starts this loop, because it never edits.

## 1. Reproduce — narrowly, then smaller

Nothing proceeds until the failure can be produced on demand. A bug you cannot reproduce is a bug you cannot prove fixed.

1. **Read the whole error.** The full traceback, not the last line. The failing `file:line` and the assertion message are the evidence; the exception type is the mechanism's name.
2. **Find the smallest input that fails.** One test. One request. One file. If only the full suite fails, the failure is an **interaction** — find which test pollutes which by running the failing test alone, then in pairs.
3. **Reduce it.** Strip the input until the failure disappears, then put the last thing back. What remains is the trigger. A repro that is a 10-line script beats one that is a 3-minute suite run, because the loop below runs it many times.
4. **Write the repro down** — the exact command and input. It becomes the regression test (§5) and the evidence in the report.

```bash
# Narrow: the one test, then the one case, then prove the isolation
uv run pytest tests/test_x.py::test_name -q -p no:randomly            # alone
uv run pytest tests/test_x.py::test_name tests/test_y.py -q -p no:randomly   # with a suspect — still fails ⇒ interaction
# Flaky? Count — there is no --count flag (that is pytest-repeat, not a dependency); loop instead.
f=0; for i in 1 2 3 4 5; do uv run pytest tests/test_x.py::test_name -q -p no:randomly >/dev/null 2>&1 || f=$((f+1)); done; echo "failed=$f of 5"
```

A failure that is intermittent is reported as flaky with its count, never as a pass. A failure that cannot be reproduced at all is reported as such — do not fix what you cannot see.

## 2. One hypothesis, about a mechanism

A hypothesis names **how** the failure is produced, specifically enough that an observation could refute it.

- Not a mechanism: "something is wrong with the timeout." "The cache is flaky."
- A mechanism: "`load()` returns `None` when the file is empty, and `parse()` then indexes `[0]` — the `IndexError` at `parser.py:41` is that index."
- A mechanism: "the mock patches `httpx.get` but the code calls `httpx.Client().get`, so the real network is hit in tests."

Enumerate candidates when the cause is genuinely open, then **rank by fit**: which one explains *all* the symptoms with the fewest assumptions. Two symptoms that one mechanism explains is strong evidence; two mechanisms that each explain half is usually wrong.

## 3. Verify before you edit

**This is the step that is always skipped and that always costs the most.** Confirm the mechanism with an observation. Until then it is a guess, and a fix applied to a guess is a guess with a diff.

| The question is | Observe it with |
|---|---|
| What value does this variable hold here? | A `print(repr(x))` or an `assert` with the value in the message, at that line |
| Is this branch taken? | A print at the top of the branch |
| Is this function even called, and from where? | `sys.settrace` line tracer, or a print in the caller |
| What did the call actually return? | Print `type(r), repr(r)` right after it |
| What did the request and response look like? | `logging.basicConfig(level=logging.DEBUG)` before the call — libraries that log through `logging` (httpx does) then print each request and connection; the stdlib `http.client` needs one line more: `http.client.HTTPConnection.debuglevel = 1` |
| Where does it hang? | `faulthandler.dump_traceback_later(2, exit=True)` at the top — it prints every thread's stack after 2 s |
| When did this start? | `git bisect run` (§4) |

```bash
# Instrument, run, read, then REMOVE the instrumentation before reporting.
python3 - <<'PY'
import sys
def f(x):
    y = x * 2
    return y + 1
hits = []
def tracer(frame, event, arg):
    if frame.f_code.co_name == 'f' and event == 'line':
        hits.append((frame.f_lineno, frame.f_locals.get('y')))
    return tracer
sys.settrace(tracer); f(3); sys.settrace(None)
print("lines hit in f:", hits)        # → [(2, None), (3, 6)]
PY
```

**The debugger is the second choice, not the first.** `pdb` wants a terminal, and a tool-driven shell has none — a piped `pdb` runs its commands *before* the breakpoint is reached, so `p x` answers `NameError` from the wrong frame. An `assert` with the value in its message is faster, leaves a record, and cannot be answered by the wrong frame. When `pdb` is genuinely needed, drive it with `-c` so each command runs in order:

```bash
printf 'c\np x\np y\n' | python3 -m pdb -c 'b script.py:3' script.py   # → stops at line 3, prints 3 and 6
```

A verified hypothesis is stated in one line with its observation: *"`y` is `None` at line 41 because `parse()` returns early on an empty file (print at line 38: `raw=''`)."*

## 4. Isolate — when the hypothesis is "somewhere in here"

When the failure's location is unknown, narrow it by **halves**, never by wandering:

**In time — which commit introduced it.** Give git a command that exits non-zero on the bad state:

```bash
git bisect start HEAD <last-known-good-rev>
git bisect run ./repro.sh          # exits 0 on good, 1 on bad; prints "bisect found first 'bad' commit"
git bisect reset                   # always — it leaves the tree detached until you do
```

The script must be **deterministic and fast** — a flaky script sends bisect to a random commit. Run the repro alone, not the suite.

**In code — which half.** Comment out half of the suspect region; does the failure persist? Keep the half that contains it; halve again. Log2(n) steps, not n.

**In dependencies — which package or version.** A failure that began without a code change is a dependency change. Find the move:

```bash
git log --oneline -- uv.lock | head -5                           # which commit touched the lock
git diff <rev-before> <rev-after> -- uv.lock | grep -E '^[-+]version' | head -20   # what moved
uv run --with 'httpx==0.27.2' --no-project python repro.py      # does the old version still pass?
```

**In environment.** Passes locally, fails in CI — the variables are versions, env vars, locale, timezone, file ordering, and network. Diff them; do not guess one.

## 5. Fix one thing, then prove two things

**Fix minimally** — the one place the mechanism lives. No refactor while debugging, no "while I am here", no second fix bundled with the first. Two changes at once and a pass tells you nothing about which one mattered.

Then prove **both**:

1. **The symptom is gone.** The exact repro command from §1 now passes. Not the suite — the repro.
2. **Nothing else broke.** The narrow module's tests, then the real build, lint, typecheck, and the wide suite (`verification` §1). A fix that moves the failure is not a fix.
3. **The test tests something.** Turn the repro into a regression test, and prove it **fails without the fix** — the owning `editor` stashes only the production files (`git stash push -- <file>`, never a bare stash), runs the new test, sees it fail, restores, and confirms the restore with a `git diff | sha256sum` fingerprint before and after (`verification` §5). A regression test that passes both ways is decoration.

Remove every piece of instrumentation before the fix is reported. A leftover print is a diff hunk nobody asked for.

## 6. The escalation rule

**Two failed fix attempts on the same bug → stop editing.** The third attempt made from the same mental model will fail the same way, and each attempt adds a change that has to be unwound.

Hand it to a `deep-thinker` with the **full symptom history**, in one brief:

- The exact repro command and input.
- The full error, verbatim.
- What each attempt changed, and **what changed in the output** as a result — "the `IndexError` became a `KeyError` at line 52" is information; "still broken" is not.
- Your current best hypothesis, and the observation that refuted the previous one.
- What you have ruled out, and how.

The `deep-thinker` reasons over the history (`design-analysis` §3, `deep-analysis`) and returns candidate mechanisms ranked by fit. You execute the next attempt from its top candidate — you are still the only role that edits.

## 7. Traps

- **Editing to see what happens.** Every change is a hypothesis; make it one, and verify it first. "Try X" is not a hypothesis.
- **Reading only the last line.** `AssertionError` at line 90 is where it was caught; the cause is three frames up.
- **Fixing the symptom.** A `try/except` around the failing line, a `time.sleep` before the race, a wider timeout. The mechanism is still there, waiting.
- **Two fixes in one run.** It passes; you do not know why; the wrong one stays in the codebase forever.
- **The irreproducible fix.** It passed once, flakily, and is reported as fixed. Run it again and count (§1).
- **The fix that is a test change.** The test was right; the code was wrong. Weakening an assertion to make it pass hides the bug. Change a test only when the test itself encodes a wrong expectation — and say so.
- **A bisect left running.** `git bisect reset` always. A tree left in bisect state is a detached HEAD the next editor does not expect.
- **A stash that took the test with it.** Use `git stash push -- <file>`, never a bare `git stash`: with no paths it removes a new test that sits in a tracked file, and the "fails without the fix" run passes for having run nothing.
- **The debugger in a pipe.** `pdb` reads stdin before reaching the breakpoint. Use `-c`, or an `assert`.
- **Patching around the environment.** Missing tool, port in use, permission denied: fix the environment or report the blocker. A code change that compensates for a broken machine is a bug in waiting.
- **The environmental nondeterminism.** Locale, timezone, dictionary order, `TMPDIR`, a hardcoded `/tmp`. Reproduce under the *failing* environment's values before trusting a local pass.

## 8. Procedure

1. Read the whole error. Reproduce at the smallest input; reduce; write the repro command down (§1).
2. Form **one** hypothesis about the mechanism (§2).
3. **Verify it with an observation before editing** — print, assert, trace, log, or `faulthandler` (§3).
4. If the location is unknown: isolate by halves — `git bisect run`, comment-out halves, dependency pin (§4). Then back to step 2.
5. Fix one thing, minimally (§5).
6. Prove both: the repro passes, and the narrow-then-wide checks pass (§5).
7. Make the repro a regression test and prove it fails without the fix (§5; `verification` §5). Remove the instrumentation.
8. **Two failed attempts → stop.** Dispatch a `deep-thinker` with the full symptom history (§6).
9. Report: the repro command, the mechanism with its observing line, the one-line fix, and the two proofs.

## 9. Report

The report is the **Output format** of the `editor` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. A debugging run adds four lines under **Behavior delivered**:

```
Repro:      <the exact command and input that failed>
Mechanism:  <one sentence> — observed at <file:line>: <the printed value>
Fix:        <the one place changed, in one line>
Proof:      repro passes · narrow + wide checks pass · regression test fails without the fix (observed)
```

A **Mechanism** with no observing line is a guess the parent cannot audit.

## 10. Rules

The rules that bind the `editor` — the only writer of source files, no commit without authorization, no fabrication, stay in scope, surface errors verbatim — are the **What you do** and **Hard rules** sections of the `editor` body in the system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins. Three follow from them and are restated because this skill is where they bite: instrumentation is **removed** before the fix is reported; a stash is **the owning editor's** step and is **path-scoped**; and a fix is never reported until the repro has been **observed** to pass.
