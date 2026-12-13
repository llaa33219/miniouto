---
name: experimentation
description: Read before applying an unverified approach, API usage, library behavior, or design to the real codebase — when the brief says "test whether X works", when you are about to rely on behavior you have not observed, or when L4 is about to build on an assumption. Covers forming one falsifiable hypothesis, designing a controlled experiment, isolating it under /tmp so the project stays clean, running and observing, judging against a stated criterion, and deciding whether to apply. Read at L4 before the editor brief, and at L7 when a claim still rests on an assumption.
---

# Experimentation — proving an approach before applying it

Working method for the gap between "I believe X works" and "I have watched X work": form one falsifiable hypothesis, design the smallest experiment that could prove it wrong, run it in an isolated environment that leaves the project untouched, observe what actually happens, and let the observation decide whether the approach is applied. The deliverable is not code — it is a **decision with evidence**: apply, apply with changes, or reject.

## 0. Where this sits, and what it is not

This skill runs **before** L4 builds on an assumption. It is the step that keeps an editor from building three slices on top of an API call that does not do what the brief assumed.

| Skill | Runs | Question it answers |
|---|---|---|
| **`experimentation`** (this) | **Before** the change is applied | *Would this approach work?* |
| `verification` | After the change exists | *Does the change I made work?* |
| `debugging` | When something that should work does not | *Why does it fail, and which line?* |
| `design-analysis` / `deep-analysis` | When the open question is a reasoning problem | *Which option is right, on the repository's evidence?* |

An experiment is warranted when **a load-bearing assumption has never been observed** — a library's default, a runtime behavior under a specific input, whether two components compose, the shape of a third-party response. It is not warranted for a fact the official documentation states plainly (that is `docs-research`), nor for a choice the repository's own code already answers by precedent.

Who runs it: the **owning `editor`**, inside its slice, before it edits — or a `thinker` when the experiment decides between two designs (name this skill in the brief either way). The result goes in the brief's **Notes / risks** and the plan's **decisions**, so the next layer builds on an observation, not on the editor's memory of one.

## 1. One hypothesis, falsifiable

Write the hypothesis as a sentence that an observation can prove **wrong**:

- Not "the retry library should work" — nothing can falsify "should".
- But: "`Retry(max=3)` in library X retries on a `ReadTimeout` but not on a `ConnectTimeout`, at version 0.28.1."

Then write what a **refutation** looks like, before you run anything. An experiment whose every outcome confirms the hypothesis is not an experiment.

| Hypothesis | Confirmed if | Refuted if |
|---|---|---|
| X retries on `ReadTimeout` | the handler logs 3 attempts, then raises | it raises on the first attempt |
| The cache survives a process restart | a second process reads the key | the second process misses |

## 2. Design the experiment

Five properties separate an experiment from "I ran something once":

- **One variable.** Change exactly one thing between the control and the trial. If two differ, a result cannot be attributed.
- **A control.** Run the known-good case next to the trial, in the same session, so that a difference is the variable and not the environment. The control for "does the new flag help?" is the same workload without the flag.
- **Reproduction.** A result seen once is an anecdote. For anything timing- or randomness-dependent, run it several times and report the count — `5/5` or `3/5` is evidence; "it happened" is not.
- **The real input.** Feed the shape the project actually handles — the real payload, the real header, the real error class — not a sanitized stand-in. An experiment on `{"a": 1}` proves little about a 4 MB body with nested unicode.
- **A stated pass criterion.** Decide before the run what observation means "apply". Deciding after seeing the result is rationalization.

Write the design in three lines before running it:

```
Hypothesis: X retries ReadTimeout but not ConnectTimeout, at 0.28.1
Control:    the same call with no retry wrapper — expect 1 attempt, immediate raise
Pass if:    ReadTimeout → 3 attempts logged; ConnectTimeout → 1 attempt. Both must hold.
```

## 3. Isolate — the project stays clean

An experiment is disposable. Nothing it produces may land in the project tree, because a probe left behind is a file the parent has to find and a diff hunk nobody meant to write.

| Need | Where it goes | Command |
|---|---|---|
| Scratch scripts, captured output | `/tmp/<task>/` | `mkdir -p /tmp/<task>` |
| A dependency the project does not have | An ephemeral environment | `uv run --with '<pkg>==<ver>' --no-project python script.py` |
| A whole throwaway environment | `/tmp/<task>/venv` | `uv venv /tmp/<task>/venv && uv pip install --python /tmp/<task>/venv/bin/python '<pkg>'` |
| A different version of a dependency the project pins | The ephemeral route, with the version pinned in the command | `uv run --with 'httpx==0.27.2' --no-project python -c 'import httpx; print(httpx.__version__)'` |
| The project's own code at another commit | A detached worktree under `/tmp` | `git worktree add --detach /tmp/<task>/wt <rev>` |
| A file-level throwaway copy | `cp path /tmp/<task>/` — never edit in place | then edit the copy |

```bash
mkdir -p /tmp/retry-probe
# The project's environment is untouched: --with layers a package over an ephemeral one.
uv run --with 'httpx==0.27.2' --no-project python -c 'import httpx; print(httpx.__version__)'   # → 0.27.2
# Confirm the project itself did not move:
python -c 'import httpx; print(httpx.__version__)'                                                # → the project's own version
```

**Never** experiment by installing into the project's environment, editing a project file "just to see", or running a one-off script from the project root — a script saved there is an untracked file in the next `git status`. Confirm cleanliness at the end with `git status --short`: an experiment that shows up there failed the isolation rule.

Clean up by explicit path — `rm /tmp/<task>/probe.py` — and remove a worktree with `git worktree remove /tmp/<task>/wt`. Never a wildcard.

## 4. Run and observe

Capture what the program **did**, not what you expected it to do:

- **Print the values, not the conclusion.** `print(type(err), repr(err), attempts)` beats `print("failed")`.
- **Let the exception speak.** Catch it to record it, then re-raise or print the full traceback — `traceback.print_exc()`. The last line alone hides the frame that matters.
- **Assert the hypothesis as code**, so that a wrong assumption fails loudly with the offending value in the message:

```python
attempts = run_with_retry(ReadTimeout)
assert attempts == 3, f"expected 3 attempts on ReadTimeout, saw {attempts}"
```

- **Record the environment alongside the result** — the version, the interpreter, the OS. An observation without its version is not reusable next month.

## 5. Judge against the criterion

Lay the observation next to the pass criterion written in §2 and take exactly one verdict:

| Observation | Verdict | What happens next |
|---|---|---|
| Every clause of the pass criterion holds | **Apply** | The approach goes into the editor's brief, with the evidence quoted |
| It works, but not as assumed — a different default, an extra step, an edge that fails | **Apply with changes** | The brief carries the corrected model of the behavior and the working configuration |
| The refutation happened | **Reject** | The approach is dropped. Report it with the evidence, so nobody re-proposes it blind |
| The result is noisy — it differs between runs | **Inconclusive** | Say so. Either raise the run count, or choose the option that does not depend on the uncertain behavior |

An inconclusive result is a legitimate outcome; presenting a noisy one as a pass is not. Record the verdict, the criterion, and the deciding observation in one or two lines.

## 6. Traps

- **The unfalsifiable hypothesis.** If no observation could refute it, it is a belief. Rewrite it until something can.
- **Two variables.** A new library *and* a new input shape changed at once. The result belongs to neither.
- **No control.** The trial passes — and so would the unchanged code have. Without the baseline you cannot attribute the outcome.
- **The sanitized input.** It works on the toy payload and fails on the real one. Use the real one.
- **Deciding the criterion afterwards.** The result is in view, and the criterion drifts to meet it. Write it first.
- **n = 1 on a timing claim.** One fast run is noise. Repeat and report a count.
- **Leaking into the project.** A probe script, a stray install, a debug flag left on. `git status --short` is the check.
- **Experimenting on what the docs already state.** Read `docs-research` first; it is faster than an experiment and equally binding.
- **Carrying a result across versions.** It held at 0.27 and the brief is for 0.28. Re-run at the version the project pins.
- **Treating an experiment as a fix.** The probe proved the approach; it did not implement it. The real change still goes through the editor's normal edit, test, and verify.

## 7. Procedure

1. Name the assumption the build is about to rest on. If it is documented plainly, route to `docs-research` and stop.
2. Write the hypothesis as one falsifiable sentence, with what confirms and what refutes it (§1).
3. Design: one variable, a control, a run count, the real input, and a pass criterion written down first (§2).
4. Isolate under `/tmp` or an ephemeral `uv run --with` — never the project tree or its environment (§3).
5. Run and capture values, exceptions in full, and the environment (§4).
6. Judge against the criterion: apply, apply with changes, reject, or inconclusive (§5).
7. Confirm `git status --short` shows nothing from the experiment; clean up by explicit path (§3).
8. Report the verdict with the criterion and the deciding observation, in the brief's **Notes / risks** and the plan's **decisions**.

## 8. Report

An experiment's report is three lines, wherever the owning role's template has room for it (an `editor`'s **Notes / risks**; a `thinker`'s **Why** bullets):

```
Hypothesis: <one sentence>
Observed:   <the values, with run counts and the environment> — control: <its result>
Verdict:    apply | apply with changes | reject | inconclusive — because <the deciding observation>
```

A verdict with no observation beside it is an opinion.

## 9. Rules

The rules that bind the role running the experiment — write scope, what it never runs, no fabrication, stay in scope, surface errors verbatim — are the **What you do** and **Hard rules** sections of that role's body in the system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins. Two rules follow from them and are stated here because this skill is where they bite: an experiment **never writes inside the project tree**, and an observation **never replaces** the change going through the owning `editor`'s normal edit, test, and verify.
