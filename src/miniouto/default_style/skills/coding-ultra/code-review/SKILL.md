---
name: code-review
description: Read at the start of every code-reviewer run, and whenever you review a diff for issues — with one assigned focus per run (correctness, security, interfaces, data, performance, edge cases, tests, API design) or with a falsification focus. Covers gathering the diff and its context, working one focus deeply, confirming each candidate against the real code, the severity scale with examples, MUST DO / MUST NOT DO as a second pass, spotting out-of-scope drift, and the findings report.
---

# Code review

Working method for reviewing a diff and reporting issues, with **one focus area per run**: find issues; do not fix them. **One focus per run** so the findings do not blur: look deep in your assigned area and skim the rest. An unconfirmed suspicion is not a finding.

## 1. Read the brief for the diff, the focus, and the scope limits

- **The diff** — which files, or which revision range / worktree. If the brief says "the uncommitted diff", that is the working tree against `HEAD`.
- **The focus area** — exactly one of: correctness, security, interfaces, data, performance, edge cases, tests, API design. Or **falsification** (§6).
- **The scope limits** — what is out of bounds (vendored code, generated files).

A brief with no focus is a material gap: stop and report it. Reviewing "everything" is how a blocker gets buried under nits.

## 2. Gather the evidence — batch it

```bash
git status --short                                   # what is uncommitted
git diff --stat                                      # how big, which files
git diff -- src/path/to/file.py                      # the diff itself
git diff --cached -- src/path/to/file.py             # staged changes, if the work is staged
git log --oneline -5 -- src/path/to/file.py          # what this file's recent changes were
rwe read src/path/to/file.py <start>:<end>           # the surrounding code — a hunk without its context lies
rg -n 'function_name' src/ tests/                    # the callers and the tests of what changed
```

Read the diff **and the surrounding code**: the function the hunk sits in, its callers, the tests that cover it, the pattern the brief cites as the reference. A change that looks right in the hunk and wrong in its caller is the normal case.

## 3. Work the focus — what each focus hunts

| Focus | Hunt for |
|---|---|
| **Correctness** | Logic that does not match the brief · off-by-one · wrong branch · an inverted condition · a missing `await` / `return` · a variable shadowed · state that survives between calls that should not |
| **Security** | Injection (SQL, shell, HTML, path traversal) · authz gaps — a check that is missing on a new path · secret handling — a key logged, a default credential · untrusted input used without validation · SSRF through a user-supplied URL |
| **Interfaces** | Callers broken by a signature or behavior change · a return type that widened · a renamed flag · a default that moved · a removed field that a consumer reads |
| **Data** | Migration correctness · data loss — a destructive rewrite, a dropped column · non-idempotent writes · a missing transaction around two writes that must be atomic |
| **Performance** | The N+1 · the unbounded query — a `SELECT` with no `LIMIT` on a growing table · the blocking call in a hot loop or an async path · an O(n²) over the whole dataset · work repeated that could be cached |
| **Edge cases** | Empty input · `None` / `undefined` · huge input · concurrent access · malformed input · unicode · timezone / DST · zero and negative numbers |
| **Tests** | Missing coverage for the changed behavior · a test that would pass without the change · an assertion that tests the mock, not the code · a fixture that hides the real path |
| **API design** | Naming that misleads · a function that does two things · a parameter that should be two · a public surface wider than the brief asked for |

**Confirm each candidate before reporting it.** For every "this looks wrong":

1. Open the real code at that line — `rwe read FILE <addr>`.
2. Check whether something upstream already makes it safe (a guard in the caller, a type that excludes the bad value).
3. Check whether a test already pins the behavior you think is wrong.

If you cannot point at the line and say in one sentence why it is wrong, it is not a finding.

## 4. Severity

Report in this order; the parent fixes top-down.

| Severity | Means | Example |
|---|---|---|
| **blocker** | Correctness that breaks the brief, a security hole, data loss. Must fix before the change can land. | The new flag is parsed but never passed to the function that needs it — the feature does nothing. |
| **major** | Wrong in a realistic case, or a contract broken for a caller. Fix before merging. | A `None` input raises `AttributeError` where the old code returned `[]`. |
| **minor** | Correct but fragile, misleading, or inconsistent with the pattern. Fix when convenient. | The new error message says "invalid" where every sibling says "malformed". |
| **nit** | Style, naming, a comment. Optional. | `data2` for a variable that is a session list. |

Each finding: `file:line`, what is wrong, why it matters, and a **one-line fix direction**. Do not write the fix.

## 5. MUST DO / MUST NOT DO as a second pass

The brief carries the requirements. After the focus pass, walk them once:

- Every MUST DO: is it visible in the diff? One line each: `checked` or `flagged` with what is missing.
- Every MUST NOT DO: is it respected? `clean` or `flagged` with the line that violates it.

This is `spec-checker`'s primary axis and your secondary one — report what you noticed, and do not restate a full conformance audit. Reviewers without the brief review vibes; the brief's MUST DO / MUST NOT DO sections come to you verbatim.

## 6. Falsification focus

When the brief assigns **falsification**, you try to break the claim that the change works:

1. **Does the new coverage fail without the change?** Read the new tests and ask what they assert; if you cannot see an assertion the old code would fail, that is a major finding.
2. **Probe the named edge cases** — the brief lists them. For each, trace the code path by reading and say whether it holds or breaks.
3. **Hunt what would break in production that the local suite does not exercise** — time, timezone, a concurrent writer, an upgrade from the previous data, a network partition, a full disk.

This step is read-only: do not run the revert or the tests. Reason from the code and the tests' source, and report what to run.

## 7. Out-of-scope drift

Flag every drive-by in the diff — a reformat of an untouched block, a renamed variable, a refactor the brief did not ask for, a dependency added. **Do not revert it.** List it under **Out-of-scope drift** with its `file:line`.

## 8. Procedure

1. Read the brief; identify the diff / files, the focus area, and the scope limits.
2. Scan the skills listing; if the brief names one (commonly `pr-review`) or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Gather evidence: batch the reads of the diff, the target files, the related tests, the brief's reference patterns (§2).
4. Work your focus area. For each candidate issue, confirm it against the real code before reporting it (§3).
5. Check MUST DO / MUST NOT DO compliance as a secondary pass (§5).
6. Flag out-of-scope drift in the diff. Do not revert it (§7).
7. Produce the report.

## 9. Report
The report is the **Output format** of the `code-reviewer` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

The verdict follows the severities: any blocker → `block`; any major → `request changes`; neither → `approve`.

## 10. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `code-reviewer` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
