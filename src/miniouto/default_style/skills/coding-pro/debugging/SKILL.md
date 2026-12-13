---
name: debugging
description: Read this when a bug, test failure, crash, or wrong behavior must actually be fixed — at the first failed verification, when an error appears after a change, or when something worked before and does not now. Covers the editor's execution loop: reproducing the symptom with a minimal case, hypothesis → isolate → fix one thing at a time, bisection with git bisect when a regression has a known-good commit, instrumentation to confirm a hypothesis, confirming no regression after the fix, and when to hand off to a thinker after two failed fixes. Analysis-only root-cause reasoning is `design-analysis`; this skill is the loop that changes code.
---

# Debugging

Working method for fixing a bug in the editor's loop: **reproduce it on demand, form one hypothesis, isolate, change one thing, confirm the reproduction now passes, then prove nothing else broke.** It is a loop because the first hypothesis is often wrong; the discipline is in changing exactly one thing per turn so each result tells you something.

Division of labor with the neighboring skills: `verification` owns the proof that the fix works on the real surface and carries the general hypothesis loop; `design-analysis` owns read-only root-cause reasoning when you must return a judgment rather than a change. **This skill is the execution loop for the editor who will edit the code** — reproduce, bisect, instrument, fix, and confirm no regression.

## 1. Reproduce first — with a minimal case

A bug you cannot reproduce on demand is a bug you cannot prove fixed.

1. **Read the actual error, whole.** The complete message, the full traceback, the first frame in the project's own code. Copy it verbatim — do not paraphrase it and do not skim it.
2. **Reduce to one command** that shows the failure in a few seconds. A failing test, a ten-line driver, a single `curl`. Save it — this is the reproduction you will re-run after every change.

```bash
uv run pytest tests/test_retry.py::test_backoff -q -p no:randomly   # the smallest failing unit
echo "exit=$?"                                                          # non-zero is the symptom
```

3. **Minimize the input.** Strip everything not needed to trigger it: fewer rows, shorter strings, no network. Each thing you remove and the bug still fires is one thing it is **not** caused by.
4. **Distinguish the classes before going further**, because they take different routes:

| Class | Signature | First move |
|---|---|---|
| **Regression** — worked at a known commit | fails now, passed at `<good>` | `git bisect` (§2) before reading any code |
| **Deterministic logic bug** | same input, same wrong output, every run | hypothesis → isolate (§3) |
| **Flaky / intermittent** | passes sometimes on identical input | look for shared state, ordering, time, randomness, a race — run with `-p no:randomly` and many repetitions |
| **Environment-dependent** | fails on one machine or interpreter only | compare versions and env; reproduce in an isolated environment (`experimentation` §4) |
| **Out of memory / hang** | grows, then dies; or never returns | profile it (`performance-analysis` §2.2) instead of guessing |

## 2. Regression with a known-good commit — `git bisect`

When it worked before and you know a commit where it did, do not read code — let git find the change. Bisect halves the remaining commits at each step, so a range of hundreds takes a handful of runs.

1. **Write the test script first.** It takes no arguments, runs the reproduction, and exits `0` when behavior is **good**, `1` when **bad**. (Exit codes above 127 abort the bisect.)

```bash
cat > /tmp/bisect_test.sh <<'SH'
#!/bin/sh
uv run --project /abs/path/to/project pytest tests/test_retry.py::test_backoff -q -p no:randomly >/dev/null 2>&1
SH
chmod +x /tmp/bisect_test.sh
```

2. **Mark the endpoints and run.** `<bad>` is a commit with the symptom (often `HEAD`), `<good>` one without.

```bash
git bisect start HEAD <good>
git bisect run /tmp/bisect_test.sh
```

3. **Read the result.** The run ends with `<sha> is the first bad commit`; `git bisect log` repeats it as `# first 'bad' commit: [<sha>] <subject>`. That commit is the change that introduced the bug — read its diff: `git show <sha>`.

```bash
git bisect log | grep "first 'bad' commit"
git show <sha>                       # the change that introduced the bug
```

4. **Leave the bisect state** when done, before any further work — a bisect in progress has the tree on a detached commit:

```bash
git bisect reset
```

A bisect that lands on a merge commit or a skip-worthy commit: `git bisect skip` moves past it. If the test script cannot decide for some commits, bisect manually — `git bisect good` / `git bisect bad` after checking each — rather than returning a misleading code.

## 3. Hypothesize, isolate, fix — one thing at a time

For a bug without a known-good commit, or after bisect has named a commit that is too large to read whole:

1. **Form one hypothesis** — a falsifiable sentence: "The alarm names a missing file because `_deliver_alarm` runs before `_write_answer_file`." Say what observation would confirm or refute it.
2. **Verify the hypothesis before fixing** (§4). Never change code "to see what happens": a change that happens to pass leaves you not knowing why, and the bug comes back.
3. **Narrow the location.** Walk the path with the real input. Name the file and the line where the value first becomes wrong — not the line where the symptom appears.

| To narrow from | Use |
|---|---|
| "somewhere in this module" | `grep -rnI --include='*.py' '<symbol>' src/` — every definition and caller of the suspect |
| "since some recent change" | `git log --oneline -10 -- <path>`, `git log -S'<symbol>' --oneline`, `git blame -L <start>,<end> -- <path>` |
| "the value is wrong somewhere" | a print or assertion at each boundary between the layers, moving toward the source |
| "it used to be right" | `git diff` against the last commit where it was |

4. **Fix minimally** — the one change the confirmed hypothesis calls for. No refactor, no "while I am here", no second edit in the same run. If the fix requires two changes, they are two turns: apply the first, re-run the reproduction, then the second.
5. **Re-run the reproduction.** Failing → passing means the hypothesis was right. Still failing means the hypothesis was wrong or incomplete — that is a result, not a setback: it rules one cause out. Form the next hypothesis from what this run told you.

## 4. Instrument to confirm — then remove it

When the hypothesis is about a runtime value, do not reason about it — look at it.

```bash
# a driver outside the tree that stops at the suspect point
cat > /tmp/dbg_<name>.py <<'PY'
import sys
sys.path.insert(0, "/abs/path/to/project/src")
from yourpkg.work import the_function
breakpoint()                      # drops into pdb at the call; n = next, s = step into, c = continue, p var = print
the_function(realistic_input)
PY
uv run python /tmp/dbg_<name>.py
```

- **`breakpoint()` over scattered prints** when you need to look around; **one targeted print** when you need one value: `print(repr(x), file=sys.stderr)`.
- **`repr()`, not `str()`** — `str()` hides the difference between `"1"` and `1`, and between an empty string and `None`.
- **Print at boundaries** — the moment a value crosses a function, a process, a serialization — rather than everywhere.
- **Instrumentation is temporary.** Every print, assertion, and `breakpoint()` added to find the bug is removed before the fix is reported. A `breakpoint()` left in product code stops a production run. Keep drivers in `/tmp` so they never reach the diff.
- **For a running process rather than a script:** a log line at the boundary is the same instrument; read the real log (`grep -n -C2 '<marker>' <logfile>`), do not reconstruct it from memory.

## 5. After the fix — confirm no regression

A fix is not done when the reproduction passes. It is done when the reproduction passes **and** nothing else changed.

1. **Run the reproduction** — passes.
2. **Add the test that was missing.** The bug existed because no test covered it; a fix without that test is a fix that will be undone. Add the focused test and prove it fails without the fix (`verification` §5).
3. **Run the project's real test command** — the relevant suite, not only the tests near the edit. Read `verification` for the done checklist.
4. **Search for the same shape elsewhere.** A copy-pasted version of the bug lives in a sibling: `grep -rnI --include='*.py' '<the fixed pattern>' src/`. Fix the one the brief names; report the others rather than widening the diff.
5. **Re-read the diff** — exactly the change the hypothesis called for, plus its test, and nothing else.

## 6. After two failed fix attempts — stop and delegate

**After two failed fix attempts on the same bug, stop editing.** A third guess by the same author repeats the same blind spot. Dispatch a `thinker` with the **full symptom history** before any third attempt:

- the original error, verbatim, and the reproduction command;
- each hypothesis, the fix that was tried for it, and the exact result of each;
- what each failure ruled out;
- the bisect result, if one was run.

The thinker is read-only and returns a judgment (`design-analysis`); it does not fix. Read its recommendation, form the next fix from it, and re-enter this loop at §3.

## 7. Common traps

- **Fixing the symptom site, not the cause site.** A `try/except` around the crash hides it; the wrong value is still produced upstream.
- **Changing two things at once.** When both change and the test passes, you do not know which one mattered — and the unnecessary one stays in the codebase.
- **A reproduction that is not minimal.** A failing integration suite is not a reproduction; it takes minutes per turn and hides which part matters.
- **Declaring victory on the reproduction alone.** The reproduction proves the symptom is gone; the full test command proves nothing else broke.
- **Trusting a passing flaky test.** Re-run an intermittently failing test many times before and after — a fix that "works" on a flaky test may just have gotten lucky.
- **Leaving instrumentation in.** A debug print or `breakpoint()` in committed code is a new bug.
- **Widening the fix.** The neighboring code that "should really also be cleaned up" is out of scope; it goes in the report, not the diff.
