---
name: plan-authoring
description: Read whenever you write or maintain a plan — at the start of every plan-architect run, and whenever you turn a goal plus gathered context into an implementation plan for .miniouto/plans/<name>.md, or keep one current during a task. Covers the plan file format (goal, scope in / out, constraints, target files, ordered steps, decisions, verification commands, definition of done, blocked-stop condition), the working set and its checkpoint files, the plan lifecycle, reading the code the plan touches, confirming the real verification commands, ordering steps smallest-first, naming parallel slices with non-overlapping ownership, flagging risky steps, checking the plan against the coverage dimensions, and the plan's quality bar.
---

# Plan authoring

Working method for turning a goal plus gathered context into an ordered, verifiable plan — the steps, the files each step touches, the decision behind each step, and the command that proves it — and for keeping that plan true while the task runs. The plan is what the parent briefs editors from and what a resumed session reads first. A step that is not independently checkable cannot be delegated; a verification command that is invented cannot be run.

Any non-trivial task keeps a plan at `./.miniouto/plans/<kebab-case-name>.md` (e.g. `add-rate-limiting.md`). `./.miniouto/` is project-local; create it on first use with `mkdir -p ./.miniouto/plans`.

## 1. Read the brief for goal, constraints, and "done"

- **The goal** — the user-visible behavior that must result.
- **The constraints that bind** — the MUST NOT DO list, the files out of scope, the compatibility floor.
- **What "done" means** — the definition of done, or what you must derive as one.

A brief with no goal, or one whose scope contradicts its constraints, is a material gap: stop and report it.

## 2. Read the code the plan will touch

A plan written from the brief alone is a guess. Read:

- **Every file a step will modify** — enough to know the pattern to follow and the lines that change.
- **The tests that already cover that area** — they tell you the conventions and what must keep passing.
- **The sibling feature that already did the same thing** — the closest existing example is the pattern each step cites.

Batch the independent reads in one response. Every file path in the plan must exist or be explicitly marked `[new]`.

## 3. Confirm the real verification commands

Never invent a verification command. Read them from the project:

```bash
rg -n '^\[tool\.pytest|^\[tool\.ruff|addopts|testpaths' pyproject.toml
jq '.scripts' package.json
rg -n '^[a-z][a-z-]*:' Makefile justfile
rg -n 'uv run pytest|uvx ruff' AGENTS.md docs/ .github/workflows/*.yml | head -10   # what the project documents
```

If the project has no command that proves a step, say so under **Open questions** — do not invent one and do not quietly drop the step's verification. The `verification` skill (§1) lists where to look by ecosystem.

## 4. Draft the steps — smallest-first, each with files, decision, and verification

Order the steps so that each one leaves the tree in a working state and can be verified alone:

1. **Smallest-first.** A schema or type addition before its first use; a function before its caller; the pure logic before the wiring.
2. **Each step names its files** — the exact paths it touches, `[new]` for creations.
3. **Each step carries its decision** — what was chosen and why, in one line. These become the plan's decisions log.
4. **Each step carries its verification** — the exact command, and what output proves it.

A step that needs "and then also…" is two steps.

## 5. Name the slices

When the work splits into independent sites, name the slices so parallel editors get **non-overlapping ownership**:

```
## Slices (if parallelizable)
- API types — files: src/api/types.py, src/api/types_test.py — no overlap with the others
- CLI flag — files: src/cli/main.py — no overlap with the others
```

Two slices that share a file are **not** parallel — merge them or sequence them. A shared interface is owned by exactly one slice; the dependent slice is sequenced after it.

## 6. Flag the risky steps

Mark each step with a risk and a mitigation — these are the ones that deserve a reviewer or a second strategy:

- A change to a public interface → callers break → list the callers, add a compatibility test.
- A migration or a data rewrite → data loss → test on a copy, write the rollback first.
- A concurrency change → races → add a test that exercises two writers.
- A behavior change with no test that fails without it → silent regression → write the test first.

## 7. Check the plan against the coverage dimensions

Before producing it, walk the dimensions that apply and confirm a step covers each, or state why it does not apply:

| Dimension | The plan asks |
|---|---|
| Correctness | Does a step implement each requirement in the brief's TASK? |
| Interfaces | Is there a step for the callers of anything whose signature changes? |
| Security | Is untrusted input handled in a step, not left to the editor's judgment? |
| Data | Is there a migration step and a rollback step? |
| Performance | Is the hot path named, with a step that does not regress it? |
| Edge cases | Is there a step that adds the empty / null / huge / concurrent cases? |
| Tests | Does each behavioral step add a test that would fail without it? |
| Docs | Is there a doc-sync step at the end? |

A dimension with no step is either not applicable (say so) or a hole in the plan (fill it).

## 8. Quality bar

A plan is ready when:

- Every step is independently checkable, and its verification command is the project's real one.
- Every file path exists or is marked `[new]`.
- Parallel slices have no overlapping files.
- The risky steps are flagged with a mitigation.
- The definition of done is a checklist a validator could run.
- Open questions name what the parent must decide — not a disguised second plan.
- It fits on one or two screens. The plan is a working document, not a design document; long reasoning belongs in an ADR.

Write the plan file itself (`./.miniouto/plans/<kebab-case-name>.md`) **only when the brief asks for it** — `rwe write` for a new plan (create `./.miniouto/plans/` with `mkdir -p` first if needed), `rwe edit` after a fresh `rwe read` for an existing one. Otherwise return the plan as your report and let the parent write it.

## 9. The plan file, the working set, and its lifecycle

### 9.1 What the plan carries

The plan carries **goal**, **scope (in / out)**, **constraints**, **target files**, **ordered steps**, **decisions**, **verification commands**, **definition of done**, **blocked-stop condition**, **checkpoint schedule**. Check steps off as you finish them, log decisions as you make them, revise when reality diverges.

### 9.2 The working set

Keep a compact working set inside the plan so the state is auditable without the transcript:

```
## Working set
- [x] M1 read auth middleware
- [ ] M2 add rate-limit table   ← in progress
- [ ] M3 wire middleware
```

For long or multi-milestone work, add:

- `./.miniouto/plans/<name>/CHECKPOINTS.md` — chronological milestones, what was verified at each, open questions.
- `./.miniouto/plans/<name>/DECISIONS.md` — discrete decisions: what was chosen, what was rejected, why.
- `./.miniouto/plans/<name>/BOULDER.json` — machine-shaped resume state:

```json
{
  "task": "<one-line goal>",
  "started_at": "<ISO timestamp>",
  "milestones": [
    { "id": "M1", "name": "<milestone>", "status": "done|in_progress|blocked", "verified_by": "<command>", "verified_at": "<ISO>", "notes": "<short>" }
  ],
  "current_focus": "<what is being worked on right now>",
  "blockers": [],
  "next_action": "<the next concrete step>"
}
```

Update the boulder file after every milestone transition, so an interrupted session resumes exactly where it stopped. A milestone is `done` only when its verification command was **observed** to pass; claimed-but-unverified is `in_progress`. `blockers` carries unresolved items — decided-and-logged soft blocks do not go there. This file is for the agent and may be terse and machine-shaped; the user-facing status is prose.

### 9.3 Lifecycle

Write the plan before implementation. Keep it current: check steps off, log decisions, revise when reality diverges, and update the boulder file after every milestone transition. When the task is **blocked**, stop and keep the plan as it stands — it is what the next run resumes from. After the task is **verified**, surface the final status; the user decides on the merge. Do not delete the plan until after the merge or an explicit instruction to drop it.

### 9.4 Checklist

Before you call a plan written, updated, or finished, confirm — the parent that owns the plan file against all of it, a `plan-architect` against the content items of the plan it reports:

- The plan carries every field in §9.1.
- Steps are checked off as finished, and decisions are logged as made — not reconstructed afterwards.
- It was revised wherever reality diverged from it; a plan that no longer matches the work is not current.
- For long or multi-milestone work, `CHECKPOINTS.md`, `DECISIONS.md`, and `BOULDER.json` exist and `BOULDER.json` reflects the latest milestone transition.
- Every `done` milestone was observed passing its `verified_by` command; claimed-but-unverified milestones still read `in_progress`.
- A blocked task leaves the plan in place; a verified task leaves it in place until the merge or an explicit instruction to drop it.

## 10. Procedure

1. Read the brief; identify the goal, the constraints, and what "done" means.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Read the code the plan will touch; confirm the real build / lint / typecheck / test commands.
4. Draft the steps, smallest-first, each with its files, its decision, and its verification (§4).
5. Name the slices and check for overlap (§5). Flag the risky steps (§6).
6. Check the plan against the coverage dimensions (§7).
7. Produce the plan — and write the file only if the brief asks.

## 11. Report

The report is the **Output format** of the `plan-architect` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. The report is the plan itself: goal, scope, constraints, verification, definition of done, then the numbered steps each with its files, decision, and verify command, then the slices, the risks, and the open questions. A plan that does not meet the quality bar in §8 is not ready to report.

## 12. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `plan-architect` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
