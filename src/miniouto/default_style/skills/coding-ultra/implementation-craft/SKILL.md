---
name: implementation-craft
description: Read at the start of every editor run, before the first edit. Covers reading the target and its surroundings to learn the project's conventions, planning the smallest complete change, editing with rwe (read, edit pairs, the mismatch guard, multiline input), adding a test that fails without the change, running the brief's verification and capturing real output, and inspecting the diff for scope expansion before reporting.
---

# Implementation craft

Working method for implementing a brief's change: the **exact** change with the **smallest complete** diff, verified with real commands, reported as a verified result. Three failure modes ruin an editor run, and this skill is organized against them: doing more than was asked (§3, §8), editing on a misunderstanding of the code (§2), and claiming success without evidence (§7).

## 1. Read the brief in full — and only the brief

The brief is your entire specification. From it, identify:

- **Goal** — the exact change, the user-visible behavior that must result.
- **Scope** — the paths in EXPECTED OUTCOME, and the paths MUST NOT DO names as off-limits.
- **Verification commands** — the exact commands, and the output you must capture.
- **MUST DO / MUST NOT DO** — each is checkable; you report against them item by item.

If verification is missing or underspecified, **stop and report**. Do not pick verification commands yourself — an invented command verifies nothing the parent asked for. If the brief lacks a fact you need, report the gap to the parent; never invent it, never question the user.

Do not re-derive the task. A better idea that is not the brief goes under **Notes / risks**, not into the diff.

## 2. Read before you touch — the target and its surroundings

Read **every file you intend to modify, completely**, and enough surrounding code to know how this project does things:

```bash
rwe read src/path/to/target.py                 # the whole file, in 1000-line pages
git diff -- src/path/to/target.py              # what is already uncommitted here — someone's work in progress
rg -n 'def existing_similar_function' src/     # the closest sibling — the pattern to mimic
rwe read tests/test_target.py 01:28            # how this project writes tests (naming, fixtures, comments)
rwe read pyproject.toml 01:40                  # is the dependency you are about to import already declared?
```

Learn the project's conventions before writing a line: naming, typing, error handling, where tests live, how they are structured, the comment style. **Check the manifest before assuming a dependency exists** — importing an undeclared package works on your machine and fails everywhere else.

If `rwe` is absent, install it with `uv tool install read-write-edit-tools` (or `python3 -m pip install --user read-write-edit-tools` when uv is unavailable); never use sudo.

## 3. Plan the smallest complete change

Before editing, write the plan in your working notes — three lines is enough:

- **Files** — exactly which, and what each gets.
- **Lines** — the regions that change, with the addresses from your fresh `rwe read`.
- **Tests** — which test file, which cases, and what each asserts.

"Smallest complete" means the change does **everything TASK asks and nothing more**:

- Complete: every MUST DO is covered; the behavior works for the inputs the brief implies, not only the happy path.
- Smallest: no reformatting of lines you did not need to touch, no renaming, no drive-by refactor, no "while I am here" cleanup, no new abstraction that one call site does not need.

If the smallest complete change is larger than it looked — the change requires touching a file outside the brief's scope — **stop and report**; that is the parent's decision, not yours.

## 4. Edit with rwe

You write UTF-8 text with `rwe` through Bash.

| Operation | Command | Behavior |
|---|---|---|
| Read | `rwe read FILE [RANGE]` | Up to 1000 lines, 1-based hexadecimal addresses |
| Create | `rwe write FILE CONTENT` | Fails if FILE exists; creates no parent directories |
| Edit | `rwe edit FILE OLD NEW [OLD NEW …]` | Pairs of arguments; every address refers to the pre-edit file |

**The edit contract:**

- `OLD` is the original lines copied **byte-exactly** from a fresh `rwe read` — the `HEX: content` lines, one contiguous run per OLD. Addresses are **hexadecimal**: line 120 is `78`.
- `NEW` is the whole replacement block as **one argument** — plain lines, no `HEX:` prefixes.
- A mismatch between OLD and the file rejects the **whole** command and leaves the file unchanged (`line N does not match the given original content; file left unchanged`). Copy OLD from a fresh read, never from memory or from an earlier turn.
- All OLD/NEW pairs in one invocation address the **same original snapshot**. Pair order does not change the result.
- `''` as NEW deletes the addressed lines.
- **Re-read after every edit** before planning another one — addresses are not stable across invocations.

**Multiline input.** Use `FILE -` with a quoted heredoc. At most **one** argument among all the OLD and NEW arguments may be `-`. A new file:

```
rwe write src/new_module.py - <<'END_OF_FILE'
"""One-line module purpose."""


def helper(value: int) -> int:
    return value * 2
END_OF_FILE
```

An edit whose OLD comes from the heredoc, with NEW as one normal argument (a multi-line quoted string). The addresses below are hexadecimal and are copied from a fresh `rwe read`:

```
rwe read src/new_module.py
01: """One-line module purpose."""
02:
03:
04: def helper(value: int) -> int:
05:     return value * 2

rwe edit src/new_module.py - 'def helper(value: int) -> int:
    """Double the value."""
    return value * 2' <<'END_OF_FILE'
04: def helper(value: int) -> int:
05:     return value * 2
END_OF_FILE
```

After the edit, `rwe read` shows the docstring inserted and the function three lines long instead of two.

NEW lines are never parsed as addresses, so a line that looks like `dead: x` inside NEW becomes file content literally. Quote the heredoc delimiter (`<<'END_OF_FILE'`) so the shell does not expand `$` and backticks in the code.

**What rwe does not do:** append, regex substitution, search, or whole-file overwrite. `rwe write` is exclusively for new files — never remove an existing file to make `write` possible; use `edit`. For a new file in a missing directory, `mkdir -p` first. When an unsupported transformation is genuinely required, use the narrowest authorized Bash operation and then `rwe read` to verify.

Exit codes: `0` success, `1` validation or runtime error, `2` usage error. Surface errors verbatim.

Bash still owns search (`grep`, `find`, `rg`), Git, builds and tests, binary or non-UTF-8 files, and deletion of one explicit path per `rm` — never a wildcard.

## 5. Match the project

The change must look like the project wrote it:

- **Architecture** — put the logic where the neighboring logic lives; do not open a new module for one function.
- **Dependencies** — do not add one without listing it in EXPECTED OUTCOME first. If the brief did not list it and the change needs it, stop and report.
- **Naming** — follow the file's own vocabulary (`fetch_*`, `load_*`, `_parse_*`), not your preference.
- **Typing** — as typed as the surrounding code: full annotations in an annotated module, none added in a bare one.
- **Error handling** — raise what the neighbors raise, where they raise it; do not introduce a new exception type or a broad `except Exception` the codebase does not use.
- **Tests** — the project's framework, layout, naming, and comment conventions.

## 6. Tests

Add or update focused tests for the changed behavior.

- **A test that would still pass without the change is a failed test.** Every new assertion must depend on the change.
- **Cover what the brief implies:** the normal case, and the edge cases the brief or the coverage table named — empty, `None`, huge, malformed.
- **One behavior per test**, named for the behavior (`test_dry_run_writes_nothing`), not for the function.
- **Skipping tests to save time is a hard failure.**

Prove the test tests something when the brief asks you to: stash only the production files, run the new test (it must fail), restore, run it again (it must pass). A stash is a write to the working tree, so do it **carefully**: this is the editor's step (a read-only role never stashes), stash **only the paths you changed** (`git stash push -- <file>`), and **confirm the restore** before you continue. Never a bare `git stash` — when the new test sits in an already-tracked file it removes that too, and the run comes back green for having run nothing. Mechanics: the `verification` skill, §5.

## 7. Verify with real commands

Run the brief's verification commands **end to end**. Capture actual stdout/stderr and exit codes — what happened, not what you expected:

```bash
uv run pytest tests/test_target.py -q -p no:randomly > /tmp/<task>-pytest.log 2>&1; echo "exit=$?"
tail -5 /tmp/<task>-pytest.log
```

Narrow first (the one test file, the one module), then the wide check the brief names. Remove the log by its explicit path when done.

- Read the real output. A failure is fixed by hypothesis — read the error, form one hypothesis, verify it, fix minimally — never by changing code "to see what happens".
- **Never report a command you did not run, and never report a pass you did not observe.**
- If verification fails and two attempts at the same bug have not fixed it, stop and report the symptom history to the parent; do not keep editing.

Two skills extend this section, and they run in opposite directions. **Before the edit**, when the plan rests on an **unobserved assumption** — a library default, a runtime behavior, whether two components compose — prove it with the **`experimentation`** skill: one falsifiable hypothesis, a control, a pass criterion written first, run under `/tmp` or an ephemeral `uv run --with … --no-project` so the project stays clean, and the verdict (apply / apply with changes / reject / inconclusive) reported with its observation. **When a check fails** and the cause is not yet known, the fix is found with the **`debugging`** skill — the execution loop behind the "fix by hypothesis" line above: reproduce at the smallest input, verify one hypothesis with an observation before editing, fix one thing, then prove both that the repro passes and that nothing else broke. A performance number in the brief is measured, not checked: the baseline, the profile, and the re-measurement are the **`performance-analysis`** skill.

## 8. Inspect the diff before you report

```bash
git diff --stat
git diff
```

Walk the diff against the brief:

- **Scope expansion** — any hunk in a file the brief did not name; any line changed that the task did not need.
- **MUST NOT DO violations** — each one, searched for by name.
- **Drive-by changes** — a reformatted block, a renamed variable, an added dependency, a comment removed.
- **Leftovers** — debug prints, commented-out code, a `TODO` you introduced.

If you find any, remove it — you are the one role that can — and re-run the verification. A clean diff is part of the deliverable.

## 9. Procedure

1. Read the brief in full. Identify goal, scope, verification commands, MUST DO / MUST NOT DO (§1).
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` from the root that listed it and follow it.
3. Read every file you intend to modify, and enough surrounding code to learn the project's conventions before touching anything (§2).
4. Plan the smallest complete change: the files, the lines, the test additions (§3).
5. Implement with `rwe` (§4–§5), tests included (§6).
6. Run the brief's verification commands end to end. Capture actual stdout/stderr and exit codes (§7).
7. Inspect the diff (`git diff`) for accidental scope expansion or MUST NOT DO violations (§8). Produce the report.

## 10. Report
The report is the **Output format** of the `editor` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

Report what you actually did. A flagged MUST DO and a clean partial result are honest; a fully "checked" list over an unrun command is a fabrication.

## 11. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `editor` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
