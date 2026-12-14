---
name: plan-authoring
description: Read this whenever you write or maintain a plan — before creating .miniouto/plans/<name>.md for a tier-M or tier-L task, when turning a goal plus gathered context into ordered steps, and each time you check a step off, log a decision, or revise the plan while the task runs. Covers the plan file format (goal, scope in / out, constraints, target files, ordered steps, decisions, verification commands, definition of done, blocked-stop condition), the working set kept inside the plan, the CHECKPOINTS.md and DECISIONS.md companions, the plan lifecycle (write before implementation, keep current, delete only when complete and verified, keep when work stops incomplete), and the checklist a plan must pass.
---

# Plan authoring

Working method for turning a goal plus gathered context into an ordered, verifiable plan — the steps, the files each step touches, the decision behind each step, and the command that proves it — and for keeping that plan true while the task runs. The plan is what you brief editors from and what a resumed session reads first. A step that is not independently checkable cannot be delegated; a verification command that is invented cannot be run.

Any tier-M or tier-L task keeps a plan at `./.miniouto/plans/<kebab-case-name>.md` (e.g. `add-rate-limiting.md`). `./.miniouto/` is project-local; create it on first use with `mkdir -p ./.miniouto/plans`. Tier-S work needs no plan file.

## 1. Read for goal, constraints, and "done"

Before drafting, read:

- **The request** — the user-visible behavior that must result, the MUST NOT DO list, the files out of scope, the compatibility floor, and what "done" means (or what you must derive as one).
- **Every file a step will modify** — enough to know the pattern to follow and the lines that change.
- **The tests that already cover that area** — they tell you the conventions and what must keep passing.
- **The sibling feature that already did the same thing** — the closest existing example is the pattern each step cites.

A request with no goal, or one whose scope contradicts its constraints, is a material gap: stop and report it. Batch the independent reads in one response.

## 2. Confirm the real verification commands

Never invent a verification command. Read them from the project:

```bash
rg -n '^\[tool\.pytest|^\[tool\.ruff|addopts|testpaths' pyproject.toml
jq '.scripts' package.json
rg -n '^[a-z][a-z-]*:' Makefile justfile
rg -n 'uv run pytest|uvx ruff' AGENTS.md docs/ .github/workflows/*.yml | head -10   # what the project documents
```

If the project has no command that proves a step, say so under **Open questions** — do not invent one and do not quietly drop the step's verification. The `verification` skill lists where to look by ecosystem.

## 3. The plan file

The plan carries **goal**, **scope (in / out)**, **constraints**, **target files**, **ordered steps**, **decisions**, **verification commands**, **definition of done**, **blocked-stop condition**. Every field is present; a missing one is a hole, not an omission to fill in later.

```
# <kebab-case-name>

## Goal
<the user-visible behavior that must result, one to three lines>

## Scope
- In: <what this task changes>
- Out: <what it explicitly does not touch>

## Constraints
- <the binding rules: MUST NOT DO, compatibility floor, performance budget>

## Target files
- `path/to/file.py` — <why>
- `path/to/new_file.py` [new] — <why>

## Steps
- [ ] S1 <step> — files: <paths> — verify: <command>
- [ ] S2 <step> — files: <paths> — verify: <command>

## Decisions
- <what was chosen, and why, one line each; log as they happen>

## Verification
- `<exact command>` → <what passing output looks like>

## Definition of done
- <a checklist a validator could run>

## Blocked-stop condition
- <the condition under which you stop and report instead of continuing>

## Working set
- [x] M1 <milestone>
- [ ] M2 <milestone>   ← in progress
- [ ] M3 <milestone>
```

### Ordered steps

Order the steps so that each one leaves the tree in a working state and can be verified alone:

1. **Smallest-first.** A schema or type addition before its first use; a function before its caller; the pure logic before the wiring.
2. **Each step names its files** — the exact paths it touches, `[new]` for creations. Every path exists or is marked `[new]`.
3. **Each step carries its decision** — what was chosen and why, in one line. These become the decisions log.
4. **Each step carries its verification** — the exact command, and what output proves it.

A step that needs "and then also…" is two steps.

### Parallel slices

When the work splits into independent sites, name the slices so parallel editors get **non-overlapping ownership**:

```
## Slices (if parallelizable)
- API types — files: src/api/types.py, src/api/types_test.py — no overlap with the others
- CLI flag — files: src/cli/main.py — no overlap with the others
```

Two slices that share a file are **not** parallel — merge them or sequence them. A shared interface is owned by exactly one slice; the dependent slice is sequenced after it.

### Risky steps

Mark each step with a risk and a mitigation — these are the ones that deserve a reviewer or a second strategy:

- A change to a public interface → callers break → list the callers, add a compatibility test.
- A migration or a data rewrite → data loss → test on a copy, write the rollback first.
- A concurrency change → races → add a test that exercises two writers.
- A behavior change with no test that fails without it → silent regression → write the test first.

## 4. The working set

Keep a compact **working set** inside the plan so the state is auditable without the transcript:

```
## Working set
- [x] M1 read auth middleware
- [ ] M2 add rate-limit table   ← in progress
- [ ] M3 wire middleware
```

One line per milestone, checked off when it is done, with the in-progress item marked. A resumed session reads this first and should learn where the task stopped without reading the transcript.

For long or research-style work, add:

- `./.miniouto/plans/<name>/CHECKPOINTS.md` — milestones, what was verified at each, open questions.
- `./.miniouto/plans/<name>/DECISIONS.md` — what was chosen, what was rejected, why.

## 5. Lifecycle

- **Write the plan before implementation.** A tier-M or tier-L task that starts editing without a plan is improvising.
- **Keep it current.** Check off steps as you complete them (`- [x]`), log decisions as they happen — not reconstructed afterwards — and revise the plan when reality diverges from it. A plan that no longer matches the work is not current.
- **Delete it only after the task is complete and verified.** Not when implementation ended: when the verification in the plan passed.
- **If work stops incomplete, keep it** with accurate progress and blockers. It is what the next run resumes from — never delete a plan just because implementation ended.

## 6. Check the plan before you rely on it

| Dimension | The plan asks |
|---|---|
| Correctness | Does a step implement each requirement in the request? |
| Interfaces | Is there a step for the callers of anything whose signature changes? |
| Security | Is untrusted input handled in a step, not left to the editor's judgment? |
| Data | Is there a migration step and a rollback step? |
| Performance | Is the hot path named, with a step that does not regress it? |
| Edge cases | Is there a step that adds the empty / null / huge / concurrent cases? |
| Tests | Does each behavioral step add a test that would fail without it? |
| Docs | Is there a doc-sync step at the end? |

A dimension with no step is either not applicable (say so) or a hole in the plan (fill it).

## 7. Checklist

Before you call a plan written, updated, or finished, confirm:

- The plan carries every field in §3.
- Every step is independently checkable, and its verification command is the project's real one.
- Every file path exists or is marked `[new]`.
- Parallel slices have no overlapping files.
- The risky steps are flagged with a mitigation.
- The definition of done is a checklist a validator could run.
- The working set is current: finished steps are checked off, the in-progress item is marked.
- Decisions are logged as made, and the plan was revised wherever reality diverged.
- A blocked task leaves the plan in place; a complete and verified task deletes it.
- It fits on one or two screens. The plan is a working document, not a design document; long reasoning belongs in a DECISIONS.md entry.

Write the plan file with `rwe` — `rwe write` for a new plan (create `./.miniouto/plans/` with `mkdir -p` first if needed), `rwe edit` after a fresh `rwe read` for an existing one.
