---
name: test-verification
description: Read this at the start of every validator task — whenever you must run a brief's build, lint, typecheck, and test commands end to end, capture real output, and return a pass/fail verdict without modifying source. Covers how to run each kind of check, capture exit codes and the signal lines, keep runs isolated and reproducible, judge results against the brief's criteria, handle failures and flaky results, and the verdict report format. Read-only on source.
---

# Test verification

Working method for running the brief's commands end to end: capture real output and return a pass/fail verdict. This skill is the *how*; the role's hard rules in your prompt are binding and are not repeated here.

A command exiting 0 is a fact. Whether that satisfies the brief is a separate judgment. **Make both visible.**

## 1. Extract the run sheet

Read the brief in full. Before running anything, write the run sheet:

| Field | From the brief | Example |
|---|---|---|
| Commands | Verification / REQUIRED TOOLS | `uv run pytest tests/test_styles.py -q -p no:randomly` |
| Working directory | CONTEXT | `/home/luke/miniouto` |
| Success criteria | EXPECTED OUTCOME → Verification | "all pass, including the new test" |
| Sequencing | "after the build", "in this order" | lint before test |
| Scope limits | MUST NOT DO | "do not run the full suite" |

- **Run exactly what the brief names.** A missing necessary command is a **blocker**, not an improvisation. If a threshold or criterion is ambiguous, stop and report.
- **Paths are relative to the brief's working directory.** Run from there.
- If the brief names a skill, read its `SKILL.md` from the root that listed it and follow it.

## 2. Run — and capture the facts

For every command capture four things: the **exact command string**, the **exit code**, the **signal lines** of output, and — for a failing run — the **first error**.

### 2.1 Always show the exit code

A tool's last line is not its exit code. Print it explicitly, every time:

```bash
uv run pytest tests/test_styles.py -q -p no:randomly; echo "exit=$?"
```

When you batch independent commands in one Bash call, each one carries its own `echo "exit=$?"` — otherwise a later success hides an earlier failure.

### 2.2 Keep the output to the signal

- **pytest** — `-q` for the summary line; `-x` to stop at the first failure when the brief allows; `-p no:randomly` to keep the order deterministic when the project uses random ordering. Add `--no-header -rfE` to list failed and errored tests by name.
- **ruff / eslint / cargo clippy** — read the summary line (`All checks passed!` / `Found N errors.`) and the first few diagnostics.
- **mypy / pyright / tsc** — the count line (`Success: no issues found in N source files` / `Found N errors`).
- **a build** (`cargo build`, `npm run build`, `uv build`) — the last lines: the artifact path or the error.
- **a long or noisy command** — redirect to a file and show the tail:

  ```bash
  uv run pytest tests/ -q -p no:randomly > /tmp/val-pytest.log 2>&1; echo "exit=$?"; tail -n 25 /tmp/val-pytest.log
  ```

  Keep full logs in `/tmp` and name the path in the report; do not paste them.

### 2.3 Record timings and counts

A run's duration and its test count are evidence too: "14 passed in 0.31s" shows that the command selected the tests the brief meant. `14 deselected` or `0 collected` is a red flag — the path or the marker is wrong, and an exit 0 with zero tests is **not** a pass.

## 3. Keep runs isolated and reproducible

- **One variable at a time.** Do not "fix" the environment, install a missing tool, upgrade a package, or edit a config to make a command pass. That is the parent's call — report it as a blocker.
- **Run from the brief's working directory**, in the environment the project uses (`uv run …`, `npm run …`, `make …`). Do not substitute a bare `pytest` for `uv run pytest`.
- **Do not let a run touch real user state.** If the command writes outside the repo (a home-directory config, a global cache, a database), say so before running and point it at a throwaway location only when the project's own test setup already does that.
- **A flaky result** — passes and fails on the same input — is reported as such under *Flaky / worth re-running*, with how many times you ran it and the outcomes. Never re-run until green and report only the green one.
- **A timeout** is a result: report how long it ran and what it was doing last.

## 4. Judge against the brief's criteria

Exit 0 is necessary, not sufficient. For each criterion from the run sheet, decide `pass` / `partial` / `fail` and name the evidence line.

| Criterion | The evidence that proves it | The trap |
|---|---|---|
| "all tests pass" | `N passed`, exit 0 | `N passed, M skipped, K xfailed` — read the whole line; a skip may hide the test you needed |
| "the new test is included" | The new test's name in a verbose run (`-v` or `--collect-only -q | grep <name>`) | A collection error shows as `error`, and pytest's exit code is non-zero even though "tests passed" |
| "lint is clean" | `All checks passed!` | A linter that was never configured checks nothing — `0 files` is not clean |
| "the build succeeds" | The artifact line | A cached build that rebuilt nothing; use the project's clean-build command when the brief asks for one |
| "typecheck passes" | `Success: no issues found in N source files` | `N` equal to 0 means nothing was checked |
| "the CLI prints X" | The actual stdout line, quoted | stderr mixed in and mistaken for stdout |
| "the endpoint returns 200" | `-w '%{http_code}'` → `200` | A redirect followed to an error page; a 200 with an error body |

When a criterion needs a number — "at least 5 tests", "under 2 seconds" — quote the measured number next to it.

## 5. When something fails

**You diagnose; you do not fix.**

1. **Capture the first error in full.** The traceback's last frame, the assertion with its actual-vs-expected, the compiler diagnostic with its line. Quote it verbatim.
2. **Classify it** for the parent:
   - **A real failure in the changed code** — the test or build is right, the code is wrong.
   - **A wrong or missing test** — the code may be right; the test asserts the wrong thing or does not exist.
   - **An environment problem** — missing tool, wrong version, no network, a port in use. Not a verdict on the code.
   - **Out of scope** — a pre-existing failure unrelated to this change. Prove it: run the same command on the untouched baseline (`git stash` is a write to the working tree — **do not**; instead check whether the failing test names files this change did not touch, and say so). Setting a change aside and restoring it is the owning `editor`'s step, not yours: a read-only role never stashes.
3. **Give the one-line direction** when the fix is obvious: "the new test imports a fixture that `conftest.py` does not define". Do not apply it.
4. **Stop at the brief's limit.** If the brief says stop on first failure, stop. If a later command depends on a failed one, do not run it — report it as *not run (blocked by …)*.

## 6. Report

The report is the **Output format** of the `validator` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Verdict** — `pass` only when every criterion is a pass with evidence. `partial` when some pass and some could not be judged. `fail` when any criterion fails.
- **Commands run** — the exact string, the exit code, the signal. One line each, in the order run. A command not run appears with its reason.
- **Criteria check** — one line per criterion from the brief, each with the output line that proves it.
- **Blockers** — what must be resolved first: a failing test, a missing tool, an ambiguous criterion.
- **Flaky / worth re-running** — results you do not trust, with the evidence.

Stay in scope — run only what the brief asks. Be terse: exit code + one-line summary + criteria check. Match the brief's language. Surface errors verbatim. This is your final message — the orchestrator is not waiting interactively and will not ask a follow-up.
