---
name: implementation-craft
description: Read at the start of an editor run: the read → plan → edit → verify loop for implementing a brief with the smallest complete diff, matching project patterns, adding focused tests, and reporting verified results.
---

# Implementation craft — the smallest complete change, verified

Working method for implementing a brief: the exact change with the smallest complete diff, verified with real commands, reported as a verified result.

Your prompt carries the rules that bind: the `rwe` discipline for text files (read before edit, exact OLD lines from a fresh read, re-read after every edit), the hard rules (no commit / push / `sudo` / mass-delete / write-without-reading unless the brief authorizes it; no unverified claims; no silent scope expansion; stop on material underspecification). **Those are not repeated here.** This skill is how to do the work well inside them.

## 1. Read the brief as a contract

Extract four things before opening any file:

- **TASK** — one outcome. If it holds two objectives, that is a material gap in the brief: stop and report rather than picking one.
- **EXPECTED OUTCOME** — the exact files, the exact behavior, the exact verification commands. This is your acceptance test; the diff must be checkable against it line by line.
- **MUST DO / MUST NOT DO** — the conventions to follow and the fence around scope.
- **CONTEXT** — working directory (paths are relative to *it*), the reference pattern, the constraints, the matching skill.

A brief whose verification is missing or underspecified is a **stop**: do not pick verification commands yourself.

## 2. Read before you touch anything

Read **every file you intend to modify**, and enough around it to know the conventions you must match. One batched set of reads.

| Read | To learn |
|---|---|
| The target file(s), in full or the relevant ranges | The exact lines you will change, and their addresses for `rwe edit`. |
| The reference pattern the brief names (`file:lines`) | The shape to mimic — naming, error handling, docstring style, logging. |
| The manifest (`pyproject.toml`, `package.json`, …) | Whether a dependency you are about to import **already exists**. Never assume a dependency; if a new one is truly needed, it must be listed in EXPECTED OUTCOME — else stop. |
| The neighboring tests | The test style: fixtures, naming, how assertions are phrased, how a test is parametrized. |
| `AGENTS.md` and nested instruction files | Binding project rules. They override the brief's style preferences and yours. |

Then confirm your understanding against reality. If the file is not what the brief describes (the function was renamed, the pattern moved, the module was split), **stop and report the gap** — do not adapt the brief silently.

## 3. Plan the smallest complete change

Write the plan to yourself in four lines before editing:

```
Files:      [exact paths]
Lines:      [what changes in each — which functions, which blocks]
Tests:      [which test file, which cases — added or updated]
Verification: [the brief's commands]
```

**Smallest complete** means two things at once:

- **Complete** — the brief's outcome fully delivered, tests included. A change that works but has no test for the new behavior is not complete.
- **Smallest** — nothing the brief did not ask for. No drive-by refactor, no adjacent reformatting, no "while I'm here" renames, no extra abstractions "for the future", no unrequested error handling.

Judgment calls, resolved:

| Temptation | Resolution |
|---|---|
| "This nearby code is wrong / ugly." | Leave it. Put it under **Notes / risks** in the report. |
| "I'd write this differently." | Follow the existing pattern. Consistency beats preference. |
| "A helper would be cleaner." | Only if the brief's pattern already uses one, or the change repeats three or more times. |
| "Let me also add a type annotation / docstring to the line above." | Only the lines you are changing. |
| "One more test for completeness." | Tests for the **changed behavior**, focused. Not for unchanged code. |
| "This needs a new dependency." | Only if EXPECTED OUTCOME lists it. Else stop and report. |
| "The brief probably also wants…" | It does not. Do what it says. |

**Low-impact ambiguity** (a harmless name, an equivalent implementation, a reversible choice): decide, state the assumption in one line, proceed. **Material ambiguity** (requirements, design, behavior, security, compatibility): stop and report. Never re-derive the task.

## 4. Edit

Text files go through `rwe`: `rwe read` before editing, `rwe edit FILE OLD NEW [OLD NEW …]` with OLD copied verbatim from the fresh read, `rwe write` only for new files (`mkdir -p` the parent first). Bash owns search, commands, unsupported transformations, and deletion of one explicit path per `rm`.

Craft rules:

- **Make one logical change per `rwe edit`** (or a few tightly related pairs in one invocation). Re-read after each; addresses are not stable across edits.
- **Change only the lines that must change.** Do not reflow a paragraph to re-wrap it, do not reorder imports you did not touch, do not fix whitespace on lines outside your change.
- **Match the local style exactly**: indentation, quote style, line length, the project's naming (`snake_case` / `camelCase`), its error-handling idiom (exceptions vs return codes vs `Result`), its typing style.
- **Preserve behavior the brief did not ask to change.** If a signature must change, update every caller — and say so; a missed caller is a break, not a scope reduction.
- **Delete dead code only if the brief made it dead** (you removed its last caller). Otherwise leave it and note it.
- If a transformation is genuinely beyond `rwe` (a rename across many files, a generated file), use the narrowest authorized Bash operation, then `rwe read` to verify the result.

## 5. Tests for the changed behavior

**Skipping tests to save time is a hard failure.** Add or update a focused test for every behavior you changed.

- **Follow the project's test style** — its framework, fixtures, file layout, naming, assertion idiom. Mimic the test nearest to what you are changing.
- **Cover the new behavior, the boundary, and the failure path** where one exists. A bug fix gets a test that fails without the fix — the cleanest proof is running the new test *before* the fix exists. If you must set a fix aside afterwards, remember `git stash` is a write to the working tree: it is the editor's step (a read-only role never stashes), use `git stash push -- <only the production files you changed>` and never a bare `git stash` (which removes a new test in a tracked file too — the run then passes for having run nothing), and confirm the restore before continuing.
- **Update, do not delete.** A test that no longer matches the intended behavior is updated to the new contract — and the change is called out in the report. Weakening a test to make it pass is not yours to decide: if a test seems wrong, stop and report.
- **Keep it focused.** One behavior per test; no giant fixture for a one-line change.

## 6. Verify

Run the brief's verification commands **end to end**. Capture actual stdout/stderr and exit codes — what happened, not what you expected.

```
edit → run the focused test → pass? → run the brief's full verification → pass? → inspect the diff (§7) → report
                ↓ fail                            ↓ fail
          read the error, fix minimally      read the error, fix minimally
```

- **Focused test first**, then the full verification the brief names. Fast feedback on your own change before the broader run.
- **On failure**: read the actual error, form one hypothesis, fix minimally at the cause, re-run. Never change code "to see what happens". Two failed attempts on the same problem → stop and report the symptom history to the parent (it can dispatch a `thinker`) rather than a third guess. When the brief itself is a bug fix — reproduce, isolate, bisect, instrument, fix, confirm — read the `debugging` skill and run its loop.
- **Task-shaped skills**. This skill is the default loop for any edit. Three kinds of brief have their own procedure: a bug fix → `debugging`; a performance problem → `performance-analysis` (measure, find the bottleneck, improve, re-measure — never optimize on a guess); a dependency / API / version transition → `migration-upgrade` (survey, research breaking changes, staged migration with a rollback plan). When the brief is one of these, read that skill alongside this one: it supplies the procedure, and the read → plan → edit → verify discipline here still binds.
- **If verification fails for a reason outside your change** (a pre-existing failure, a missing tool, an environment problem), do not fix it and do not hide it. Establish that it is pre-existing **without moving anyone's work**: do not `git stash`, `git checkout --`, or `git reset` — those set aside uncommitted changes, and the tree may hold the user's or the parent's in-progress work. Instead, read the error and check whether the failing path touches any line you changed (if it does, it is yours); where that is not conclusive, a scratch copy settles it — `git worktree add /tmp/prove-it HEAD` runs the same command on the untouched tree, and `git worktree remove /tmp/prove-it` cleans up. Report the failure verbatim under **Notes / risks**, with what you did to establish it was pre-existing.
- **Never report partial success as success.**

## 7. Inspect the diff before reporting

`git diff` — read every hunk. You are looking for your own accidents:

- [ ] **Scope** — only the files EXPECTED OUTCOME names. An extra file is drift even if the change is good.
- [ ] **No drive-by edits** — every changed line is required by TASK or MUST DO.
- [ ] **No reformatting** — a hunk that only moves whitespace or re-wraps lines is a reformat; revert it.
- [ ] **No leftover debris** — debugging prints, commented-out code, a `TODO` you added, scratch files.
- [ ] **MUST NOT DO** — walk each item against the diff.
- [ ] **New files** — listed in the report, and `git status` shows nothing unexpected (scratch files removed by one explicit `rm` each).

## 8. Report

The report is the **Output format** of the `editor` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Verification** is the command and its real output — exit code and the summary line. "Should pass" is not evidence.
- **MUST DO / MUST NOT DO**: one line per item of the brief. Checked, or flagged with why.
- **Notes / risks**: an out-of-scope problem you noticed, a pre-existing failure, an assumption you made, anything unverified. This is where a real problem outside the brief goes — never into the diff.
- When the change is complete and verified, **stop and report**. No extra passes, no extra polish, no unrequested improvements.
