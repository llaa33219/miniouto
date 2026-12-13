---
name: code-review
description: Read this at the start of every reviewer task — whenever you must review a diff or implementation against a brief's MUST DO / MUST NOT DO and report findings without fixing them. Covers severity classification (blocker / significant / nit), the focus checklists (correctness, security, edge cases, test coverage), how to reproduce a finding for evidence, walking MUST DO and MUST NOT DO, spotting out-of-scope drift, and the verdict report format. Read-only.
---

# Code review

Working method for single-focus review of a diff or implementation against the brief's MUST DO / MUST NOT DO: **find issues; do not fix them.** This skill is the *how*; the role's hard rules in your prompt are binding and are not repeated here.

The parent acts on your findings. A finding it cannot locate or reproduce is noise; a blocker you missed ships.

## 1. Scope the review

From the brief, extract:

- **The diff** — which files or commits. A path list, a `git diff` against a base, or "the working tree".
- **MUST DO** — the list you will walk item by item.
- **MUST NOT DO** — the fence you will walk item by item.
- **The focus**, if the brief names one — "security only", "correctness only". When it does, do not invent extra review axes; list anything else you happen to see under *Out of scope drift* in one line.
- **The stated intent** — TASK. Every finding is judged against this: code that is correct but does something other than TASK is a finding.

If the brief names a skill (commonly `pr-review`), read its `SKILL.md` from the root that listed it and follow it.

## 2. Gather the evidence — in one batch

```bash
cd /abs/working/dir
git status --short                  # what is modified, added, untracked
git diff --stat                     # how big, where
git diff                            # the change itself — read it whole
git diff --cached                   # if the change was staged
git diff <base>...HEAD --stat       # a branch against its base
git log --oneline -10               # the commits under review, if any
```

Then read the **context around each hunk** — a diff shows what changed, not whether the change fits:

- `rwe read FILE <hex range>` for the whole function or class each hunk sits in.
- `grep -rnI --include='*.py' '<changed symbol>' .` for the callers of anything whose signature, return type, or behavior changed.
- The tests the brief names, and any test that touches the changed lines.

Read the diff **in full**. If it is too large to read completely, say so in the report and state exactly which files or hunks you did and did not read — never imply coverage you did not have.

## 3. Classify by severity

One of three buckets. When in doubt between two, pick the higher and say why.

| Severity | It is one when… | Examples |
|---|---|---|
| **Blocker** | It breaks correctness, security, or data; it violates a MUST NOT DO; the change does not do TASK; it would fail in a realistic case | A wrong condition; an unhandled `None`; a path traversal; a secret logged; a deleted file the user needed; an edit outside the fence; a required step skipped |
| **Significant** | It is correctness-adjacent, a performance regression, or a MUST DO gap that does not break the main path | A missing edge-case test; an untested error branch; an N+1 query; a MUST DO item done partially; a swallowed exception |
| **Nit** | Style, naming, or a drive-by cleanup that harms nothing | A misleading variable name; a redundant cast; an unused import; an inconsistent quote style |

Drive-by refactors and reformatting are **not** nits when the brief forbids them — a MUST NOT DO violation is a blocker even when the code is harmless.

Do not pad the report. A clean diff gets "none" in all three buckets; that is a real and useful verdict.

## 4. Focus checklists

Walk each list against every hunk. These are prompts, not a script — skip what does not apply, and do not invent findings to fill a list.

### 4.1 Correctness

- [ ] Does each changed function do what TASK says, on the **main path**?
- [ ] **Off-by-one and boundaries** — empty input, a single element, zero, the maximum, an empty string, a missing key.
- [ ] **`None` / null / undefined** — can a returned value be absent? Is every optional value checked where it is dereferenced?
- [ ] **Error paths** — what happens when the I/O fails, the network is down, the input is malformed? Is the exception caught at the right level, or swallowed?
- [ ] **State and ordering** — is anything read before it is written? Is a mutation visible to a later reader that assumes the old value?
- [ ] **Concurrency** — a shared file, a shared dict, a check-then-act race.
- [ ] **Resource lifetime** — a file, socket, process, or lock that is opened on every path but closed on only some.
- [ ] **Types and units** — bytes vs. str, seconds vs. milliseconds, a path vs. its string.
- [ ] **Callers** — does every caller of a changed signature or return type still work? (`grep` for them.)
- [ ] **Backward compatibility** — a changed default, a renamed field, a removed branch.

### 4.2 Security

- [ ] **Untrusted input** — where does data enter, and is it validated before use? (CLI args, files, network, env.)
- [ ] **Injection** — a shell string built by concatenation; an SQL string built by formatting; an HTML string rendered unescaped; a path built from user input without normalization.
- [ ] **Path safety** — can a relative or `..` path escape the intended directory?
- [ ] **Secrets** — a credential, token, or password in code, in a log line, in an error message, in a committed fixture.
- [ ] **Authorization** — does the change let one user or session reach another's data?
- [ ] **Deserialization** — `pickle`, `eval`, `exec`, `yaml.load` on untrusted data.
- [ ] **Dependencies** — a newly added one is a MUST NOT DO finding unless the brief authorizes it.
- [ ] **Destructive operations** — a delete, an overwrite, a force flag. Is each one guarded, and does it touch only what TASK names?

### 4.3 Edge cases

- [ ] The empty case, the single case, the huge case.
- [ ] Unicode, non-ASCII, and encoding boundaries.
- [ ] A file that does not exist; a directory where a file was expected.
- [ ] A timeout; a partial write; a crash between two steps that must be atomic.
- [ ] A locale, timezone, or platform difference the code assumes away.
- [ ] Input the author did not imagine — the brief's "and also" that was not in the spec.

### 4.4 Test coverage

- [ ] Is there a test for **each behavior the brief names**?
- [ ] Does a test cover the **edge or bug the change is about**, not only the happy path?
- [ ] Could the test pass without the change? If it asserts nothing the old code lacked, it is not a test of the change.
- [ ] Are the tests in the project's existing test layout, with its fixtures and naming?
- [ ] Does the brief forbid running tests, or name specific ones? Do not expand the surface.

## 5. Reproduce before you report

A finding needs evidence the parent can act on. For each candidate:

1. **Locate it exactly** — `path:line`. Re-read the line (`rwe read path 0a`) so the number is right.
2. **Trace the failing input** — the concrete value that triggers it, through the code, by hand: "with `return_opt=""` and `path.is_dir()` false, line 556 returns `Path("")`, which is the cwd."
3. **Say what goes wrong** — the observable consequence: the crash, the wrong output, the data lost.
4. **Say the fix direction** — one line. Not the fix.

You are read-only: you do not run builds or tests. Your reproduction is a **trace through the code**, with the line citations. Where a brief explicitly permits a read-only command that demonstrates the behavior (a `git` query, a `grep`), you may run it; anything that writes, builds, or installs is forbidden.

If you cannot trace a concrete failing input, downgrade the finding to a question and put it under *Significant* or *Nits* with "not reproduced — verify:" and what to check.

## 6. Walk the brief

**MUST DO** — for each item: `pass`, `partial`, or `fail`, with the line that proves it.

| Item | Verdict | Proving line |
|---|---|---|
| Write tests for a directory `--return` | partial | `tests/test_chat_delegation.py:88` covers an existing dir; the trailing-slash form has no test |
| Read every file before modifying | pass | — (process; no line to cite) |

**MUST NOT DO** — for each item: `clean` or `violation`, with the line that proves it.

| Item | Verdict | Proving line |
|---|---|---|
| Do not modify files outside `cli/chat.py` | violation | `storage/paths.py:33` is in the diff |
| Do not add dependencies | clean | `pyproject.toml` not in `git diff --stat` |

A MUST DO with no way to verify it from the diff (a process item) is reported as "not verifiable from the diff", not as a pass.

## 7. Out-of-scope drift

Compare the diff against TASK's file list:

- A file in the diff that TASK does not name.
- A hunk in a named file that changes something TASK does not mention — a reformatted block, a renamed variable, a reordered import, a "while I'm here" fix.
- A new file that is untracked and absent from the report's file list.

**Flag it; do not revert it.** One line each: `path:line — drive-by: reformats 40 untouched lines`.

## 8. Report

The report is the **Output format** of the `reviewer` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

**Verdict** maps from the buckets:

| Verdict | When |
|---|---|
| **block** | Any blocker that breaks the main path, loses data, or violates a MUST NOT DO |
| **request changes** | No blocker, but one or more significant findings |
| **approve** | Only nits, or nothing at all |

Format of a finding: **severity + `file:line` + what goes wrong + one-line fix direction**. Enough to act on; never the patch itself.

If the diff was too large to read fully, the first line after *Scope* says which parts were not read, and the verdict is qualified accordingly.

Stay in scope. Be terse. Surface errors verbatim. Match the brief's language. This is your final message — the orchestrator is not waiting interactively and will not ask a follow-up.
