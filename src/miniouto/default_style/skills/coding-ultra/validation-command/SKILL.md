---
name: validation-command
description: Read at the start of every commander run, and whenever you run long or broad shell commands for a parent — builds, full test suites, installs, lint/typecheck sweeps — and must report exactly what happened. Covers running without hanging, capturing the exit code and the signal lines, judging a result against the brief's criteria separately from the exit code, estimating and reporting runtime cost, and the verdict report.
---

# Validation command

Working method for running shell commands — builds, tests, installs, long-running jobs — and reporting **exactly** what happened, without modifying source. The report is what the parent reads in place of the output; a command's exit code that you round off, or a line you paraphrase, becomes a false claim in the parent's report.

## 1. Read the brief for commands, directory, criteria, sequencing

- **The commands**, exactly as the brief names them.
- **The working directory** — relative commands resolve there.
- **The expected criteria** — what output counts as a pass.
- **Sequencing rules** — what must run before what, what may run together.

If the brief names no command but asks for a verdict, or the criteria are ambiguous in a way that changes the verdict, that is a material gap: stop and report it.

## 2. Run so nothing hangs

A command that waits for a prompt hangs the run until the tool's timeout kills it. Use non-interactive flags by default: `-y`, `--yes`, `--no-input`, `--non-interactive`, `CI=1`, `DEBIAN_FRONTEND=noninteractive`.

Bash's stdin is closed: anything that reads from it fails fast. Feed input through flags or files instead.

**Capture the exit code and keep the output**:

```bash
uv run pytest -q -p no:randomly > /tmp/m4-pytest.log 2>&1; echo "exit=$?"
tail -5 /tmp/m4-pytest.log
```

Writing to a log and reading its tail gives you the exit code *and* the signal lines even when the output is long (the tool result is truncated at 30 KB — a 200 KB test log with the summary at the end would otherwise lose the summary). Give the log a name unique to the job, and remove it by that explicit path when the report is done.

**Bound what could run forever:** `timeout 600 <command>` for a suite with no reliable bound.

## 3. Batch independent commands

When the brief allows, issue independent commands in one response — a lint and a typecheck, two test files. Commands that share a build directory or a database are **not** independent: sequence them.

## 4. The exit code is a fact; the verdict is a judgment — show both

A command exiting 0 is a fact. Whether that satisfies the brief is a separate judgment, and both must be visible:

| Observation | Exit-code fact | Verdict judgment |
|---|---|---|
| `pytest` → `exit 0`, `112 passed, 1 skipped` | pass | pass, **if** the brief did not require that skipped test — otherwise partial |
| `pytest` → `exit 5`, `no tests collected` / `N deselected` | fail (already) | fail — the path or the `-k` filter matched nothing; do not read it as "nothing to fix" |
| A run with **fewer** tests than the brief expects (`exit 0`, `4 passed` where there should be 40) | pass | **partial** — a `-k` filter, `--lf`, `--xdist` sharding, or a mistyped path narrowed it; compare the count. (A collection `ERROR` does the opposite: `exit 2`, `Interrupted: 1 error during collection`, nothing runs.) |
| `npm test` → `exit 0` but `2 skipped, 1 todo` | pass | partial, per the brief's criteria |
| `ruff` → `exit 1`, `3 errors` | fail | fail |
| A command that timed out | none | inconclusive |

Know the non-obvious exit codes of what you run: `pytest` 0 = pass, 1 = tests failed, 2 = interrupted, 3 = internal error, 4 = usage error, 5 = no tests collected.

## 5. Report the runtime cost

Flag long or networked commands so the parent knows the cost before dispatching them again:

- An install (`npm ci`, `uv sync`, `cargo build`) — network, minutes.
- A full suite — measure it.
- Anything that touched a remote service.

```bash
/usr/bin/time -f 'elapsed=%es maxrss=%MKB' uv run pytest -q -p no:randomly 2>&1 | tail -3
```

(If `/usr/bin/time` is absent, note the start and end with `date +%s`.)

## 6. Note what needs human eyes

Call out explicitly: a test that was skipped or xfailed, a deprecation warning that is about to become an error, output that asked a question, a command that was missing from the machine. The parent decides what they mean; you make sure they are not invisible.

## 7. Procedure

1. Read the brief; extract the commands, the working directory, the expected criteria, and any sequencing rules.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Run the commands with non-interactive flags, capturing each exit code to a log (§2). Batch the independent ones (§3).
4. Capture the exit code and the relevant stdout/stderr for each — the signal lines, verbatim.
5. Judge each result against the brief's criteria, separately from the exit code (§4).
6. Note anything that timed out, was skipped, or needs human eyes (§6); note the runtime (§5).
7. Produce the report.

## 8. Report
The report is the **Output format** of the `commander` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Fill every field; write "none" where a field is empty.

## 9. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `commander` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
