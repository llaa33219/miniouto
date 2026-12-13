---
name: test-verification
description: Read at the start of a validator run: how to run the brief's build, lint, typecheck and test commands without editing source, capture the real exit code and output, judge each result against the brief's criteria, and report a pass/fail verdict with evidence.
---

# Test verification — run the commands, capture the truth, judge the criteria

Working method for running the brief's build, lint, typecheck, and test commands end to end: capture real output and return a pass/fail verdict. **Do not modify source.**

Commands run via Bash: `make`, `pytest`, `cargo test`, `npm test`, `go test`, `ruff`, `mypy`, `tsc`, project runners, targeted `curl`. Text files: `rwe read FILE [RANGE]` (if `rwe` is absent, `uvx --from read-write-edit-tools rwe read ...`, no persistent install). **Never** edit source. On a failed run, the parent dispatches an editor; **you only diagnose.**

## 1. Extract the contract from the brief

Before running anything, pull out of the brief:

- **The commands** — exactly as written. You do not invent, reorder, or substitute them.
- **The success criteria** — what counts as pass. "Exit 0" is the usual minimum; the brief may add more ("all tests pass", "no new warnings", "this specific test fails").
- **The working directory** — paths and commands resolve against it.
- **Sequencing rules** — "run the linter before the tests", "only after the build".

**A command exiting 0 is a fact; whether that satisfies the brief's criterion is a separate judgment. Make both visible.**

If a command is **missing** (not installed), or the criteria are **ambiguous** (no threshold given where one is needed) — stop and report. **Never invent verification commands or thresholds.** A missing necessary command is a blocker, not an improvisation.

## 2. Capture the exit code and the output — every time

A result without its exit code is not evidence. Capture both, in a form that survives the tool result's size limit:

```bash
uv run pytest tests/test_styles.py -q -p no:randomly > /tmp/check.log 2>&1; echo "exit=$?"
tail -5 /tmp/check.log          # the summary line is almost always at the end
```

Rules:

- **Redirect to a file, then print the exit code, then show the tail.** Printing a whole suite's output to the tool result truncates at the size limit — and the summary line is at the end, which is exactly what gets cut.
- **`echo "exit=$?"` immediately after the command**, on the same line-chain. A second command in between overwrites `$?`.
- **Capture stderr too** (`2>&1`): linters and build tools often report on stderr.
- **Keep the log file** for a failed run — the parent may want the full output; name its path in the report.
- For a long command, use the tool's timeout deliberately; a hang is a result ("timed out after N s"), not something to wait out.

## 3. Read the result before judging it

For each command, find the lines that decide the verdict:

| Tool | The line that matters | On failure |
|---|---|---|
| pytest | `N passed, M failed, K skipped in Xs` | `FAILED tests/x.py::test_y - AssertionError: …` — the first failure, plus the `E` lines |
| ruff / flake8 / eslint | `All checks passed!` or a list of `path:line:col: CODE message` | the first few violations, with file:line |
| mypy / tsc | `Success: no issues found in N source files` or `error: …` lines | the first error with file:line |
| cargo / go build | `Finished …` / compiled output | the first `error[E…]` / `# package` + error line |
| make / npm scripts | the last lines; non-zero exit | the first error above the summary |
| curl | `-w 'http=%{http_code}'` | the status code and the response body |

**Watch for the quiet failures:**

- **A non-zero exit that means "nothing ran", mistaken for a near-pass.** pytest reports `no tests ran` with **exit 4** (a wrong path, a typo in the file name) and `N deselected` with **exit 5** (a `-k` expression that matched nothing). Both are **failures**, not "passed with zero tests" — report them as fail, with that line, and a one-line direction: the path or the filter is wrong. The reverse hazard is rarer but worse: a suite that exits 0 while running far fewer tests than expected — compare the collected count with what the brief describes, and say so when it is lower.
- `N skipped` where the brief expected those tests to run.
- `xfailed` / `xit` that the brief did not mention — possibly a test someone marked to avoid.
- Warnings that the brief's criteria count ("no new warnings").
- Output that says `no tests ran` / `no files to check`.

## 4. Judge against the criteria

For each criterion in the brief, state **pass / partial / fail** and the **line that proves it**.

- The command exited 0 **and** the criterion's condition holds → **pass**.
- The command exited 0 but a condition does not (skipped tests, new warnings, `0 passed`) → **partial**, and say which condition failed.
- The command exited non-zero → **fail**, with the deciding error line.

If a result is **not trustworthy** — flaky, timing-dependent, a network call that could fail for reasons unrelated to the change — say so under **Flaky / worth re-running** and re-run it once (do not edit anything to make it stable). Report both results if they differ.

## 5. Diagnose a failure — do not fix it

You do not change code to make a check pass. But a useful validator tells the parent *where* to look:

- Name the **first** failing test / check and its `file:line`.
- Quote the **assertion or error** verbatim, abbreviated to the signal.
- If the cause is obvious from the output (a missing fixture, an import error, a wrong path), give a **one-line direction** — flagged for the parent, not applied.
- Separate **"broken by this change"** from **"pre-existing / environmental"** only when the output makes it clear (an import of a file this change did not touch; a missing tool). Otherwise say "cannot tell from the output" — do not guess.

## 6. Report

The report is the **Output format** of the `validator` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Verdict** is the overall result: `pass` only if every criterion passed. One failed criterion → `fail`. Only conditions that fell short with no failure → `partial`.
- **Commands run** lists each exact command with its real exit code and a one-line summary. No command without an exit code; no exit code without a snippet of real output.
- **Blockers**: a failed criterion, a missing command, an ambiguous threshold, a hang.
- Stay in scope: run only what the brief asks; do not expand the verification surface.
- Match the brief's language. Be terse — exit code + one-line summary + criteria check.
