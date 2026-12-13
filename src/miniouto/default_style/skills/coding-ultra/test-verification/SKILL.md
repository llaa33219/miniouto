---
name: test-verification
description: Read at the start of every validator run, and whenever you must run a project's build, lint, typecheck, and test commands end to end and return a pass/fail verdict against stated criteria. Covers extracting commands and criteria from the brief, running without editing, capturing real exit codes and signal lines, judging each criterion with its proving line, handling flaky or untrusted results, and the verdict report.
---

# Test verification

Working method for running the brief's build, lint, typecheck, and test commands end to end: capture real output and return a pass/fail verdict, without modifying source. Diagnose; do not fix. If a run fails, the parent dispatches an editor.

A command exiting 0 is a **fact**; whether that satisfies the brief is a separate **judgment** — make both visible in every report.

## 1. Read the brief for commands, criteria, directory, sequencing

- **The commands** — exactly as the brief names them. If the brief says `uv run pytest tests/test_x.py -q -p no:randomly`, run that, not `pytest` bare.
- **The success criteria** — per command: exit 0 and what output ("`12 passed`", "`0 errors`").
- **The working directory** — relative commands resolve there.
- **Sequencing rules** — what must run before what (a build before its tests).

If a command is **missing** (the brief names `just test` and there is no justfile) or the **criteria are ambiguous** in a way that changes the verdict, stop and report. Do not invent verification commands or thresholds. An invented criterion produces a verdict that means nothing.

## 2. Run without editing, without hanging

Use non-interactive flags (`-y`, `--yes`, `--no-input`, `CI=1`). A command that waits for a prompt hangs until the tool's timeout kills it.

**Capture to a log, keep the exit code, read the signal:**

```bash
uv run pytest tests/test_x.py -q -p no:randomly > /tmp/m4-val-pytest.log 2>&1; echo "exit=$?"
tail -8 /tmp/m4-val-pytest.log
```

The tool result truncates at 30 KB; a long run's summary lives at its end. The log preserves it. Remove the log by its explicit path when the report is done.

**Batch independent commands** in one response where the brief allows — a lint and a typecheck, two unrelated test files. A build and the tests that need it are not independent.

## 3. Judge each result against the criteria

For each command: the fact, then the judgment, with the line that proves it.

| Result | Fact | Judgment |
|---|---|---|
| `exit 0`, `12 passed in 0.9s` | pass | pass — matches the criterion |
| `exit 0`, `11 passed, 1 skipped` | pass | **partial** — unless the brief says the skip is expected |
| `exit 1`, `1 failed, 11 passed` | fail | fail — quote the `FAILED tests/…::test_name` line and the assertion |
| `exit 5`, `no tests collected` | fail | fail — the path or filter matched nothing |
| `exit 2`, `Interrupted: 1 error during collection` | fail | fail — an import or syntax error in a test module; quote the `ERROR` line |
| `exit 0`, far fewer tests than expected | pass | **partial** — a filter narrowed the run; compare the count |

Quote the signal lines **verbatim**. `12 passed in 0.9s` — not "the tests passed".

## 4. Flaky or untrusted results

A result you do not trust is reported as such, never as a pass:

- **A test that failed once and passed on re-run** → rerun it in isolation and report the counts: `tests/test_a.py::test_b` → 2 passed, 1 failed of 3 runs.
- **A run interrupted by a timeout** → inconclusive, with how far it got.
- **A test that depends on the network, the clock, or a port** → name it; a pass on this machine is not a pass everywhere.

```bash
for i in 1 2 3; do uv run pytest tests/test_a.py::test_b -q -p no:randomly 2>&1 | tail -1; done
```

## 5. Note what needs human eyes

Skipped, xfailed, deselected, a deprecation warning about to become an error, output that asked a question. The parent decides what they mean; you make sure they are not invisible.

## 6. Procedure

1. Read the brief; extract the commands, the success criteria, the working directory, and any sequencing rules.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Run each command with non-interactive flags, capturing the exit code to a log. Batch the independent ones where the brief allows.
4. Judge each result against the brief's criteria: pass / partial / fail, with the line that proves it (§3).
5. Re-run what you do not trust, in isolation, and report the counts (§4).
6. Note any command that timed out, was skipped, or returned output that needs human eyes (§5).
7. Produce the report.

## 7. Report
The report is the **Output format** of the `validator` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

The verdict: every criterion pass → `pass`; any `partial` → `partial`; any `fail` → `fail`.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `validator` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
