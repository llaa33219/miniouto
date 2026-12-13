---
name: documentation-system
description: Read at L8 (sync the documentation), at the end of every task that touched code or made a decision, when the user says docs / documentation / document this / update docs / sync docs / 문서화 / 문서 정리 / 문서 갱신 / 문서 동기화, and before dispatching doc-writer or doc-reviewer. Covers the .miniouto/docs/ tree, what each file owns, the ADR / CHANGELOG / session-note formats, the bootstrap of a missing tree, the sync procedure, and the self-check.
---

# The documentation system

Working method for keeping `.miniouto/docs/` current: every task that touches code, makes a decision, or changes a project rule updates the relevant docs as part of finishing (the rule itself is in the style body at L8). This skill is the how — the tree, what each file owns, the formats, the bootstrap, the sync procedure, and the self-check.

## 1. Structure

```
.miniouto/
├── docs/
│   ├── INDEX.md                 # table of contents, dated, links to everything
│   ├── AGENTS.md                # mirror / pointer to the project root AGENTS.md
│   ├── architecture/
│   │   ├── overview.md          # what the project is, in one page
│   │   ├── modules.md           # module / folder map, one line per file
│   │   └── data-flow.md         # how data moves through the system
│   ├── decisions/
│   │   └── YYYY-MM-DD-<topic>.md  # Architecture Decision Records
│   ├── api/
│   │   ├── public.md            # every public API surface
│   │   └── internal.md          # internal contracts worth knowing
│   ├── setup/
│   │   ├── dev-environment.md   # how to set up a dev machine
│   │   └── build-and-test.md    # build, lint, typecheck, test commands
│   ├── runbooks/
│   │   ├── deploy.md
│   │   └── troubleshoot.md
│   ├── changelog/
│   │   └── CHANGELOG.md         # dated, one paragraph per change
│   ├── session-notes/
│   │   └── YYYY-MM-DD-<topic>.md  # per-session audit trail
│   ├── plans/                   # long-term mirror of ../plans/
│   │   └── YYYY-MM-DD-<name>.md
│   └── reports/
│       └── <task-name>.md       # post-mortems, audit reports, perf reports
├── plans/                       # active plans (per task)
└── worktrees/                   # per-task worktrees
```

## 2. What each file owns

| File | Responsibility | Updated when |
|---|---|---|
| `INDEX.md` | Table of contents, last-updated date, link to every other file | Every sync |
| `AGENTS.md` (in docs) | The project root `AGENTS.md` mirrored / expanded, with rules and the full build+verify surface | Project rules change |
| `architecture/overview.md` | One page: what the project is, who uses it, how | Purpose or user-visible surface changes |
| `architecture/modules.md` | Every folder / file in the source tree, one line each | Files added, removed, repackaged |
| `architecture/data-flow.md` | How data enters, moves, and exits | The data pipeline changes |
| `decisions/YYYY-MM-DD-<topic>.md` | One ADR per decision | A meaningful design choice is made |
| `api/public.md` | Every public API surface: name, signature, purpose, minimal example | Public API changes |
| `api/internal.md` | Internal contracts, cross-module interfaces, important types | Internal contracts change |
| `setup/dev-environment.md` | Dev machine setup from zero, with versions | The dev setup changes |
| `setup/build-and-test.md` | The full build / lint / typecheck / test surface, with expected outputs | Commands or expected outputs change |
| `runbooks/deploy.md` | How to deploy, in numbered steps | Deployment changes |
| `runbooks/troubleshoot.md` | Common failure modes and their fixes | A failure mode is observed or fixed |
| `changelog/CHANGELOG.md` | Dated, one paragraph per change | Every sync |
| `session-notes/YYYY-MM-DD-<topic>.md` | Per-session audit log: done, decided, remaining, blockers | Every session end |
| `plans/YYYY-MM-DD-<name>.md` | Long-term mirror of an active plan | A plan is finished and signed off |
| `reports/<task-name>.md` | Post-mortems, audit reports, perf reports | A substantial report is produced |

One file, one responsibility. `architecture/` describes structure, `api/` describes surfaces, `setup/` describes how to build and run, `runbooks/` describes operational procedures. Do not put content where it does not belong.

## 3. Formats

**ADR** — `decisions/YYYY-MM-DD-<topic>.md`:

```markdown
# <Topic>

**Date:** YYYY-MM-DD
**Status:** Accepted | Superseded by YYYY-MM-DD-<other> | Deprecated
**Context:** <the situation that forced the decision, 1-2 paragraphs>
**Decision:** <what was chosen, in one sentence>
**Alternatives considered:** <other options, with one-line tradeoffs each>
**Consequences:** <what this enables, what it costs, what it forecloses>
**Related:** <links to relevant files, plans, or other ADRs>
```

Write the Context before the Decision: it is the part a future reader needs most. An ADR records a decision that was *actually made* and why — not a wish list. When a later ADR replaces it, set the old one's Status to `Superseded by <date>-<topic>`; never delete it.

**CHANGELOG** — `changelog/CHANGELOG.md`:

```markdown
## YYYY-MM-DD — <one-line title>

<one paragraph: what changed and why>
```

Newest entry at the top. One paragraph; link to the ADR or the plan for detail.

**Session note** — `session-notes/YYYY-MM-DD-<topic>.md`:

```markdown
# Session YYYY-MM-DD — <topic>

**Goal:** <the objective>
**Done:** <what landed, with paths>
**Decisions:** <what was chosen and why>
**Open:** <what remains>
**Blockers hit:** <what went wrong and how it was resolved>
```

**INDEX.md**:

```markdown
# Project docs — INDEX

Last updated: YYYY-MM-DD

- [Architecture overview](architecture/overview.md) — one page on what the project is
- [Modules](architecture/modules.md) — one line per source file
- …one line per document, grouped as the tree is grouped…
```

## 4. Bootstrap — when the tree does not exist

1. `ls .miniouto/docs/` — if it does not exist, create the skeleton exactly as §1: `mkdir -p .miniouto/docs/{architecture,decisions,api,setup,runbooks,changelog,session-notes,plans,reports}`.
2. **Confirm the repo's real module layout with a `directory-lister` before generating the tree**, so the docs mirror the code rather than an imagined version of it. Brief it for: the source tree's top two levels, the entry points, where the tests and the config live.
3. Write in this order, each from code you (or `doc-writer`) actually read: `architecture/overview.md` → `architecture/modules.md` → `setup/build-and-test.md` (the real commands) → `setup/dev-environment.md` → `api/public.md` → `INDEX.md`.
4. Create `AGENTS.md` in docs as a pointer to the project root `AGENTS.md`, expanded only if the root file lacks the build+verify surface.
5. Leave `runbooks/`, `decisions/`, `reports/`, `session-notes/` to be created when they have content, except for today's session note and the CHANGELOG's first entry.

Bootstrap is normally delegated: dispatch a `directory-lister` first, then a `doc-writer` with the layout in its brief.

## 5. The doc keyword trigger

Say `docs`, `/docs`, `doc`, `documentation`, `문서화`, `문서 정리`, `문서 갱신`, `문서 동기화`, `update docs`, `sync docs`, `fix docs`, or `document this` and the turn becomes **docs-only**:

1. Walk the code (in parallel).
2. Compare every doc under `.miniouto/docs/` against the current code.
3. Update every doc that disagrees.
4. Write a doc for every new thing in code that has none.
5. Delete or rewrite every dead doc.
6. Refresh `INDEX.md`.
7. Append today's entry to `CHANGELOG.md`.
8. Append a session note.
9. Report one sentence: what was updated, how many files, the INDEX diff.

This is a soft mode switch — normal requests still work; the keyword just biases the turn. Step 5 deletes documents: name each dead doc's path explicitly, one path per `rm`, and list them in the report.

## 6. Sync rules

- A file changed in the diff → the doc describing it is updated or explicitly confirmed current. No "I think the doc is fine" — read both and confirm they agree.
- A new module / folder / file → a doc exists for it before the task is reported done. If you do not know what it should say, write a stub marked `TODO: flesh out in next session`.
- A new public function / class / route → it is in `api/public.md` with a signature and a one-line purpose.
- A new dependency → `setup/dev-environment.md` and `setup/build-and-test.md` reflect the install step.
- A new build / lint / typecheck / test command → `setup/build-and-test.md` gets the exact command and the expected output.
- A new runbook step or fix → `runbooks/` updates.
- A new design decision → an ADR is created.

If you cannot tell which doc to update, use `INDEX.md` and the file-responsibility table (§2) to choose the closest defensible location, record that choice, and proceed without asking.

## 7. The sync procedure (L8)

1. **List the diff.** `git diff --stat` and `git status --short` (against the worktree). Every path in the diff is a row to resolve.
2. **Map each path to its doc** using §2. A path with no obvious doc is either new (needs one) or belongs to a module doc that must mention it.
3. **Collect the decisions** made this session — from the plan's decisions section and the ADRs already drafted.
4. **Dispatch `doc-writer`** with a brief that lists: the changed paths, the docs to touch, the decisions to record, and the formats (§3). It writes only under `.miniouto/docs/`.
5. **Dispatch `doc-reviewer`** over the changed docs against the code. Read its findings.
6. **Resolve every blocker** the reviewer reported; list minors in the session note.
7. **Self-check** (§8).

The doc files are written by `doc-writer` by default. Writing them yourself is acceptable only as the direct-completion exception allows, and is reported as such.

## 8. Self-check after the sync

- Every file in the diff has its doc updated or confirmed current.
- Every decision made this session has an ADR.
- `CHANGELOG.md` has today's entry. `session-notes/` has today's entry.
- `INDEX.md` is updated, dated, and its links resolve — check them mechanically:

  ```bash
  cd .miniouto/docs && grep -o '](\([^)#]*\)' INDEX.md | sed 's/](\(.*\)/\1/' | while read -r l; do [ -e "$l" ] || echo "BROKEN: $l"; done
  ```

- `AGENTS.md` is updated if a project rule changed.
- The `doc-reviewer` reported no blockers; minors are listed in the session note.

If any of these is missing, the sync is not done.
