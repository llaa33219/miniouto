---
name: doc-review
description: Read at the start of every doc-reviewer run, and whenever you must read code and the .miniouto/docs/ tree side by side and report the inconsistencies between them. Covers the checklist of what drifts (signatures, paths, examples, behavior, commands, missing and dead docs, INDEX links), confirming each finding against both sides, severity, and the consistency report.
---

# Doc review

Working method for reading a doc and the code it describes and judging whether they still agree: report the inconsistencies; do not fix them.

**Every finding cites both sides** — the doc path and the code path. If you did not read the code, you cannot claim it drifted.

## 1. Read the brief for which docs, against what

- **The docs in scope** — the brief names them, or the changed source paths they describe.
- **The code to check them against** — the current working tree (including uncommitted changes), or a revision.
- **What kind of check** — a full consistency pass, or just the docs touched by a change.

A brief that names docs without saying which code is the truth is a material gap: stop and report it.

## 2. The checklist — what drifts

For each doc, check in this order. These are the ways documentation goes wrong, most damaging first:

| # | Check | How |
|---|---|---|
| 1 | **Signatures** — a function, class, or method's name, parameters, defaults, or return type changed | `rg -n 'def NAME' src/` and compare with the documented signature, token by token |
| 2 | **Paths** — a file or directory was moved, renamed, added, or deleted | `test -e <path>` for every path the doc names; `git status --short` / `git diff --name-only` for the change |
| 3 | **Runnable examples** — a snippet that no longer runs as written | Trace it against the code: does the import resolve, does the function take these arguments, does the flag exist (`rg -n -- '--flag' src/`)? |
| 4 | **Behavior descriptions** — what the code does changed (a default, an order of operations, an error case) | Read the code at the cited location and compare with the prose |
| 5 | **Commands** — a build / lint / typecheck / test command in `setup/build-and-test.md` no longer works or its expected output changed | Check the command against the manifest / scripts; compare the documented expected output with the real one if the brief or a validator's report gives it. You do not run the suite. |
| 6 | **Missing docs** — new code with no doc | For each new path in the change, which doc should mention it? (The responsibility table is in the `documentation-system` skill.) |
| 7 | **Dead docs** — docs for things that no longer exist | For each doc, does its subject still exist in the tree? |
| 8 | **INDEX links** — links that do not resolve | `cd .miniouto/docs && grep -o '](\([^)#]*\)' INDEX.md \| sed 's/](\(.*\)/\1/' \| while read -r l; do [ -e "$l" ] \|\| echo "BROKEN: $l"; done` |

## 3. Confirm each candidate — read both sides

A difference you *think* you see is not a finding. For each candidate:

1. **Read the doc line** — `rwe read .miniouto/docs/api/public.md <addr>`.
2. **Read the code line** it describes — `rwe read src/x.py <addr>`.
3. **Compare them explicitly.** Quote both.

Only then is it a finding (illustrative — the doc side is hypothetical; the code line is real):

```
**Major:** `.miniouto/docs/api/public.md:41` documents `parse_style(content) -> str`;
`src/miniouto/storage/styles.py:54` is `parse_style(content: str) -> tuple[str, list[SubagentSpec]]`.
Fix: update the signature and add one line on the returned spec list.
```

If the doc is right and your memory of the code was wrong, there is no finding — and you say nothing about it.

## 4. Severity

| Severity | Means | Example |
|---|---|---|
| **blocker** | The doc would send a reader to the wrong code, or to a command that fails | A documented signature that no longer exists; a build command that errors |
| **major** | The doc is wrong about behavior or missing a new thing a reader needs | A default changed and the doc states the old one; a new module with no doc |
| **minor** | Inaccurate but not misleading in practice | A stale date; a wording that is imprecise |

Each finding: the doc path, the code path, and a **one-line fix direction**. Do not apply the fix.

## 5. Missing and dead

Report these as their own lists, not as findings with severities:

- **Missing docs** — `src/new_module.py` → no entry in `architecture/modules.md`, no section in `api/public.md`.
- **Dead docs** — `.miniouto/docs/runbooks/old-deploy.md` describes the deployment that `git log` shows was removed in the change.

For a dead doc, say whether it should be deleted or rewritten to describe what replaced it.

## 6. Procedure

1. Read the brief; identify which docs to check and against what.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. For each doc in scope: read the doc, then read the code it names. Confirm the doc against the code, not against your memory of it (§3).
4. Walk the checklist (§2). Classify each mismatch with severity and a one-line fix direction (§4).
5. Flag missing docs for new code and dead docs for removed code (§5).
6. Produce the report.

## 7. Report
The report is the **Output format** of the `doc-reviewer` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

The verdict: nothing in any list → `consistent`; only minors → `partially inconsistent`; any blocker or major → `inconsistent`.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `doc-reviewer` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
