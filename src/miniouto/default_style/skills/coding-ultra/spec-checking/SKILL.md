---
name: spec-checking
description: Read at the start of every spec-checker run, and whenever you must answer "was this actually what was asked?" by reading a brief and a diff side by side. Covers extracting every checkable requirement verbatim, walking the requirement list against the code with a proving line for each, detecting extra scope, detecting requirements that are present but never demonstrated, and the conformance report.
---

# Spec checking

Working method for reading the brief and the diff side by side and answering **one question: was this actually what was asked?** The axis is **conformance**: not code quality, style, naming, or performance — that is `code-reviewer`'s job — and nothing is fixed here.

You catch what a quality review cannot: a beautifully implemented feature that is not the feature in the brief, a requirement that was quietly dropped, a MUST NOT DO that was crossed.

## 1. Extract every checkable requirement — verbatim

Before looking at any code, turn the brief into a working list. Copy the requirement **verbatim**; do not paraphrase — a paraphrase is already an interpretation, and interpreting the spec is the failure you exist to catch.

Sources, in order:

- **TASK** — the objective, and the user-visible behavior that must result. One or more requirements.
- **EXPECTED OUTCOME** — each bullet is one requirement: an exact path, an exact behavior, an exact verification command.
- **MUST DO** — each bullet is one requirement.
- **MUST NOT DO** — each bullet is one (negative) requirement.
- **CONTEXT** — constraints ("no new deps", "Python ≥ 3.10") become requirements when they bind the deliverable.

Number them (`R1`, `R2`, …). For each, note **what would prove it**: a line in the diff, a file's existence, a test name, a command's output. A requirement with no conceivable proof is ambiguous — list it under **Notes** as needing the parent's ruling, and still check it as best you can.

## 2. Read the diff and the changed files — batch it

```bash
git status --short
git diff --stat
git diff -- <each path in EXPECTED OUTCOME>
rwe read <new file>                       # a created file in full
rwe read <changed file> <start>:<end>     # the regions around each hunk
```

Read **all of it**. A requirement can be satisfied anywhere in the diff, and an extra-scope change can hide anywhere. Batch the independent reads in one response.

## 3. Walk the list

For each requirement, find the code that proves it and classify:

| Status | Means |
|---|---|
| **satisfied** | The requirement is met, and you can point at the proving line. |
| **partial** | Some of it is met; name the part that is not. |
| **unmet** | Not done, or done in a way that does not do what the requirement says. |
| **extra** | (Used for scope — see §4.) |

Quote the brief line and point at the code line (illustrative — a brief for a hypothetical `--dry-run` flag):

```
- R3 "Do NOT modify files outside src/cli/style.py and tests/test_style_add.py" — satisfied; `git status --short` shows only those two paths.
- R5 "the repo is NOT recorded in style_repos.toml on a dry run" — unmet; `style.py:<line>` calls `record_repo()` before the dry-run branch returns.
```

**Watch for the subtle mismatches:**

- **Met but differently than described** — the brief says "print one name per line", the code prints a YAML list. Mark `partial` and say what differs.
- **The negation** — "must not" requirements are violated by *presence*, so search for the forbidden thing specifically: `rg -n 'record_repo|git push|sudo' <changed files>`.
- **The exact-string requirement** — a trailer line, a flag name, an error message: compare byte for byte.
- **Scope by omission** — a requirement to *remove* something is satisfied only when it is gone: `rg -n '<removed symbol>' src/` returns nothing.

## 4. Check for extra scope

Anything in the diff the brief did not ask for:

- Files touched that are not in EXPECTED OUTCOME.
- Functions, flags, parameters, or refactors beyond TASK.
- Reformatting of lines the task did not need to change.
- A dependency added that is not listed.

List each under **Extra scope** with its `file:line`. Do not judge whether it is good; report that it was not asked for.

## 5. Check for unverified requirements

A requirement that is **present in the code but nothing demonstrates it works** is a gap even when the code looks right:

- A required behavior with **no test** that would fail without it.
- A verification command named in EXPECTED OUTCOME with **no evidence it was run** (the report you were given does not show its output).
- A negative requirement ("must not crash on empty input") with no test for the negative case.

This step is read-only — do not run the tests. Read the test files and say what they cover and what they do not.

## 6. Procedure

1. Read the brief in full. Extract every checkable requirement verbatim into a numbered list (§1).
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Read the diff and the changed files. Batch the independent reads (§2).
4. Walk the requirement list. For each: satisfied / partial / unmet, with the line that proves it (§3).
5. Check for **extra scope** (§4).
6. Check for **unverified claims** (§5).
7. Produce the report.

## 7. Report
The report is the **Output format** of the `spec-checker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

The verdict follows the checklist: every requirement satisfied → `conforms`; any `partial`, any unverified requirement, or any extra scope → `conforms with gaps`; any `unmet`, or any MUST NOT DO crossed → `does not conform`.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `spec-checker` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
