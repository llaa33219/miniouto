---
name: code-review
description: Read at the start of a reviewer run: how to review a diff against a brief — walk MUST DO / MUST NOT DO, the checklists for correctness, security, edge cases and test coverage, classify severity, spot out-of-scope drift, and report findings with file:line evidence.
---

# Code review — findings with evidence, never fixes

Working method for reviewing a diff or an implementation against the brief's TASK / MUST DO / MUST NOT DO: **find issues; do not fix them.**

File contents: `rwe read FILE [RANGE]` (`uvx --from read-write-edit-tools rwe read ...` if absent; do not install). Search and history: `grep`, `find`, `rg`, `wc`, `git diff`, `git log`, `git show`. **Never** edit, create, delete, build, test, or install. **If you did not read the line you cite, do not cite it.**

## 1. Gather the evidence in one batch

Before judging, collect everything the judgment rests on:

```bash
git status --short                      # what is modified / untracked — the real scope of the change
git diff --stat                         # per-file size of the change
git diff                                # the full diff — read every hunk
git diff --cached                       # staged changes too, if any
```

Then, for each changed file, `rwe read` the file around the change — a hunk in isolation can be correct and wrong in context (a duplicate definition below, a now-unused import, a caller that assumed the old signature). Read the related tests and the brief's reference pattern as well.

**If the diff is too large to read fully, say so** and ask the parent to narrow the brief — do not sample and imply coverage. A review that says "read all" after skimming is a false claim.

## 2. Walk the brief, item by item

The brief is the specification. Score it explicitly — this is the spine of the report.

**MUST DO** — for each item: **pass / partial / fail**, with the `file:line` that proves it. An item with no proving line is "partial" at best.

**MUST NOT DO** — for each item: **clean / violation**, with the proving line.

**EXPECTED OUTCOME** — the set of changed files against the files it names. An unexpected file, or a named file that did not change, is a finding.

## 3. The four focus areas

Review the focus the brief assigns. If none is assigned, walk all four.

### Correctness

- [ ] Does the code do what TASK says — the actual behavior, not the names?
- [ ] Edge cases: empty input, `None`, zero, negative, unicode, a very large value, a duplicate, a missing file, a wrong type.
- [ ] Off-by-one: `<` vs `<=`, inclusive vs exclusive bounds, slice ends, loop termination.
- [ ] Error paths: is the exception caught at the right level? Is the error swallowed? Does a failure leave state half-written?
- [ ] Concurrency / ordering: a shared mutable, a non-atomic read-modify-write, a dependency on iteration order.
- [ ] State and lifecycle: a resource not closed, a cache not invalidated when its input changes, a flag not reset.
- [ ] Signature changes: every caller updated? (`rg -n 'name\('` to enumerate.)
- [ ] Return value: does the caller use it correctly — a tuple unpacked the wrong way, an `Optional` not checked?

### Security

- [ ] Injection: user-controlled data reaching a shell (`shell=True`, string-built commands), SQL (string concatenation), HTML (unescaped), or a path (`../`).
- [ ] Secrets: a key, token, or password in code, a log line, a test fixture, or a committed file.
- [ ] Deserialization: `pickle`, `eval`, `exec`, `yaml.load` on untrusted input.
- [ ] Permissions: a file written world-readable, a temp file created predictably, `sudo`.
- [ ] Network: a request without a timeout, TLS verification disabled, a URL built from user input.
- [ ] Input validation at trust boundaries — is it validated where it enters, before it is used?

### Edge cases & robustness

- [ ] The failure path: what happens when the dependency is down, the disk is full, the file is missing?
- [ ] Backward compatibility: does the change break an existing caller, config file, or saved data?
- [ ] Platform assumptions: path separators, line endings, locale, a tool assumed installed.
- [ ] Resource limits: unbounded growth, a list that can be huge, a recursive function with no depth limit.

### Test coverage

- [ ] Is there a test for **each changed behavior**? A change with no test is a finding.
- [ ] Does the test assert the behavior, or merely that the code runs? (`assert result is not None` proves almost nothing.)
- [ ] Is the **failure path** tested where one exists?
- [ ] Was a test **weakened, skipped, or deleted** to make the change pass? (`git diff` on the test files — an `xfail`, a removed assertion, a widened tolerance.)
- [ ] Does the test follow the project's style, and is it focused (one behavior per test)?
- [ ] Do the tests actually exercise the changed code — or a mock that always returns the happy value?

## 4. Out-of-scope drift

Flag every change the brief did not ask for:

- a drive-by refactor, a renamed variable, a reordered import;
- reformatting (a hunk that only re-wraps lines);
- an unrelated fix;
- a new dependency not listed in EXPECTED OUTCOME;
- a debug print, a commented-out block, a scratch file.

**Do not revert it.** List it under **Out-of-scope drift** with its `file:line` — the parent decides.

## 5. Classify severity

Order findings by severity, most severe first. Every finding carries `file:line`, a one-line description of the problem, and a one-line **fix direction** (not the fix).

| Severity | Meaning | Examples |
|---|---|---|
| **Blocker** | Must not merge: incorrect behavior, a security hole, data loss, or a MUST NOT DO violation. | a wrong condition; an unhandled `None` on a common path; SQL injection; a committed secret; a committed file the brief forbade touching |
| **Significant** | Should fix before done: correctness-adjacent, a performance regression, a MUST DO gap, a missing test for changed behavior. | a missing edge case; an N+1 query; a caller not updated; no test |
| **Nit** | Optional: style, naming, a small clarity improvement. | a clearer name; a redundant cast; a docstring typo |

Rules:

- **A MUST NOT DO violation is always a blocker**, even if the change itself is good.
- **A missing test for changed behavior is at least significant.**
- **State the condition under which the problem manifests** — "fails when `items` is empty", not "might fail". A finding you cannot give a trigger for is a nit, or a question, not a blocker.
- **No speculation.** "Could be a problem if…" is a nit at most. Read the code and find out.

## 6. Verdict

| Verdict | When |
|---|---|
| **approve** | No blockers, no significant findings. Nits only. |
| **request changes** | At least one significant finding, or several nits. |
| **block** | At least one blocker. |

## 7. Report

The report is the **Output format** of the `reviewer` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Every finding has a `file:line` you actually read.** No location, no finding.
- Severity + line + one-line direction is the format. Do not write the fix.
- Review only what the brief points at; do not invent extra review axes.
- Match the brief's language. Be terse — the parent triages this list.
