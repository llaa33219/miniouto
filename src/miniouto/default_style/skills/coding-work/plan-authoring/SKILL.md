---
name: plan-authoring
description: Read when you write or maintain a plan — creating, updating, or closing ./.miniouto/plans/<name>.md for a T2 or T3 task: the plan's format (goal, scope in / out, constraints, target files, ordered steps, decisions, verification commands, definition of done, blocked-stop condition), the working set and its checkpoint files, the lifecycle (write → keep current → delete when done, keep when stopped), and the checklist.
---

# Plan authoring — a plan a resumed session can act on

Working method for the plan file a T2 or T3 task keeps at `./.miniouto/plans/<kebab-case-name>.md`. The plan is what you brief `editor`s from and what a resumed session reads first: it carries the decisions and the state so that neither depends on the transcript. A step nobody can check is not a step; a verification command that is not the project's real one cannot prove anything.

Your prompt carries the rules that bind: the rung decides whether a plan exists at all (T2 or T3 yes, T0 no, T1 only when the change spans more than two files), the `rwe` discipline for text files, and the hard rules. **Those are not repeated here.** This skill is how to write and keep the plan well inside them.

## 1. Read before you write

A plan written from the request alone is a guess. Before the first line:

- **Every file a step will modify** — enough to know the pattern to follow and the lines that change.
- **The tests that already cover that area** — they show the conventions and what must keep passing.
- **The closest existing example** — the sibling that already did the same thing is the pattern each step cites.

Batch the independent reads in one response. Every path in the plan must exist or be marked `[new]`.

## 2. The plan's format

Each plan carries these nine parts. Write them as short headings, in this order:

| Part | Holds |
|---|---|
| **Goal** | The user-visible behavior that must result — one or two sentences. |
| **Scope (in / out)** | What the change touches, and what it deliberately leaves alone. |
| **Constraints** | The binding MUST NOT DOs, the files out of bounds, the compatibility floor. |
| **Target files** | The exact paths, `[new]` for creations. |
| **Ordered steps** | What is done, in what order — each checkable on its own. |
| **Decisions** | What was chosen, what was rejected, and why — one line each. |
| **Verification commands** | The project's real commands that prove each step and the whole. |
| **Definition of done** | A checklist a `validator` could run. |
| **Blocked-stop condition** | What makes you stop and report rather than push on. |

### Ordered steps — smallest-first, each checkable alone

1. **Smallest first.** A type or schema before its first use; a function before its caller; the pure logic before the wiring. Each step leaves the tree in a working state.
2. **Each step names its files** — the exact paths it touches.
3. **Each step carries its verification** — the command, and what output proves it.
4. **Name the slice owner** when steps run in parallel. One `editor` per independent slice, and never two editors on the same file. Two slices that share a file are **not** parallel — merge them or sequence them.

A step that needs "and then also…" is two steps.

### Verification commands — the project's real ones

Never invent a command. Read it from the project:

```bash
rg -n '^\[tool\.pytest|^\[tool\.ruff|addopts|testpaths' pyproject.toml
jq '.scripts' package.json
rg -n '^[a-z][a-z-]*:' Makefile justfile
rg -n 'uv run pytest|uvx ruff' AGENTS.md docs/ .github/workflows/*.yml | head -10   # what the project documents
```

If the project has no command that proves a step, say so in the plan — do not invent one and do not quietly drop the step's verification. The `verification` skill lists where to look by ecosystem.

### Flag the risky steps

Mark each risky step with its risk and its mitigation — these are the ones that deserve a `reviewer` or a second strategy:

- A change to a public interface → callers break → list the callers, add a compatibility test.
- A migration or a data rewrite → data loss → test on a copy, write the rollback first.
- A concurrency change → races → add a test that exercises two writers.
- A behavior change with no test that fails without it → silent regression → write the test first.

## 3. The working set

Keep a compact working set inside the plan so the state is auditable without the transcript. Check steps off as you finish them:

```
## Working set
- [x] M1 read auth middleware
- [ ] M2 add rate-limit table   ← in progress
- [ ] M3 wire middleware
```

For long or research-style work, add two files beside it:

- `./.miniouto/plans/<name>/CHECKPOINTS.md` — milestones, and what was verified at each.
- `./.miniouto/plans/<name>/DECISIONS.md` — what was chosen, what was rejected, why.

## 4. Lifecycle

- **Write it before implementation.** Create the directory on first use: `mkdir -p ./.miniouto/plans`. `./.miniouto/` is project-local.
- **Keep it current.** Check steps off as you finish them, log decisions as you make them, revise the plan when reality diverges from it — a plan that no longer matches the code is worse than none.
- **After every `editor` delegation, read the plan** alongside the returned diff: tick what landed, and record what did not.
- **When the task is complete and verified, delete it.** One explicitly named path per delete command.
- **If work stops incomplete, keep it** with accurate progress and blockers. Never delete a plan just because implementation ended — a resumed session reads it first.

## 5. Checklist

A plan is ready to brief from when:

- [ ] Every part in §2 is present.
- [ ] Every step is independently checkable, and its verification command is the project's real one.
- [ ] Every file path exists or is marked `[new]`.
- [ ] Parallel slices have no overlapping files, and each has exactly one owner.
- [ ] The risky steps are flagged with a mitigation.
- [ ] The definition of done is a checklist a `validator` could run.
- [ ] The blocked-stop condition names what makes you stop, not merely "if it is hard".
- [ ] It fits on one or two screens. The plan is a working document, not a design document; long reasoning belongs in a `DECISIONS.md` or an ADR.

## 6. Procedure

1. Read the code the plan will touch; confirm the real verification commands (§1).
2. Write the nine parts, smallest-first steps, the working set (§2, §3).
3. Flag the risky steps, and name the owner of each parallel slice.
4. Check it against §5.
5. Through the task: keep it current, delete it when done, keep it when stopped (§4).
