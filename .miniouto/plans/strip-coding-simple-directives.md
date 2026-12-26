# Strip the remaining directives from `coding-simple.md`

## Goal

`coding-simple` is a manual, not a schedule. The bundle was slimmed to 6 skills, but the style
**body** still carries the work procedures the deleted skills used to hold: 18 role bodies whose
`## What you do` is 45,958 chars of "do this, then this, with this tool", plus outo sections that
teach verification order, retry triage and the brief-writing procedure.

The user ruled: remove the work procedures and the `## Output format` blocks; keep the harness facts
(commands, flags, paths, formats the agent cannot derive from the harness).

## Scope (in / out)

**In** — `.miniouto/scratch/coding-simple/parts/{outo,roles-1,roles-2,roles-3}.md`,
`src/miniouto/default_style/coding-simple.md` (re-assembled by the parent),
`.miniouto/scratch/coding-simple/rules.py`, `tests/test_coding_simple_style.py`,
`docs/styles.md` (the outo character count and the role/section description).

**Out** — the 6-skill bundle (already correct), the five other styles, `AGENTS.md`, every
`src/miniouto/**/*.py` outside `default_style/`.

## Constraints

- Text files through `rwe`. The one Bash transformation is the final concatenation of the four part
  files, verified with `rwe read` and `parse_style`.
- No commit / push / publish, no `sudo`, no deletion except one explicitly named path.
- The four `{skills…}` tokens and `{cwd}` stay exactly once per body, in order.
- The literal delegation command stays in every body.
- Backups: `/tmp/cs-parts-pre-strip/`.

## Decisions

- **A role body becomes exactly four parts**, because deleting `## What you do` wholesale would take
  the harness facts inside it with it (measured: `Text-file access` carries `rwe read`, the install
  routes and the ephemeral route; `## The brief` carries the no-user-channel fact; `## Hard rules`
  carries the write permission and the editor's trailer). So the facts are lifted into a compact
  `## Text-file access` block and the procedures are dropped.
  1. the intro — the role's job in one sentence, plus its write permission
  2. `## Text-file access` — `rwe read` for every role; the install route for a writer role, the
     ephemeral route for a read-only role
  3. `## Delegation and messages` — unchanged (inbox, alarm, notifier, `agent-communication`)
  4. `## Context hand-off` — unchanged (`continue_session`)
  Plus, for `plan-architect` only, the plan-file location fact; for `editor` only, the trailer fact.
- **`## Output format` is removed from all 18 roles** (user ruling).
- **`## The brief` shrinks to its two harness facts**: the brief is the entire specification, and a
  subagent has no user channel.
- **`## Hard rules` shrinks to the permission boundary** — read-only, or "the only role that changes
  project files". The behavioural lines (stay in scope, be terse, match the brief's language) go.
- **outo loses its procedure sections**: `## Verification`, `## Web search and fetching`,
  `## The evidence ledger`, `## Loop behavior and communication`, and under `## Delegation` the
  subsections `### The 6-section brief`, `### Handling a returned result`,
  `### Retry triage and re-delegation`, `### Review briefs, falsification, and task-shaped skills`,
  `### Concurrency and data dependencies`.
- **outo keeps every harness fact**: Environment, Project rules — AGENTS.md, Tool surface (the full
  `rwe` and `Computer` references), `## Delegation`'s flag anatomy / five-line acknowledgement /
  what a subagent sees and returns, `## How delivery works`, `## Roster`, `## The working set`,
  `## Project workspace`, `## Authorization and hard blocks`, `## Context exhaustion`.
- **Pins that must be relaxed** because their subject is removed: `| Claim | Evidence | Status |`,
  `**Checkpoint:**`, `TASK`, `EXPECTED OUTCOME`, `REQUIRED TOOLS`, `CONTEXT` (the last three survive
  in `## Roster` for `MUST DO` / `MUST NOT DO`; check before relaxing).

## Target files

| Path | Slice |
|---|---|
| `.miniouto/scratch/coding-simple/parts/outo.md` | A |
| `.miniouto/scratch/coding-simple/parts/roles-1.md` | B |
| `.miniouto/scratch/coding-simple/parts/roles-2.md` | C |
| `.miniouto/scratch/coding-simple/parts/roles-3.md` | D |
| `rules.py`, `tests/test_coding_simple_style.py` | E |
| `src/miniouto/default_style/coding-simple.md` | parent (assembly) |
| `docs/styles.md` | parent (the two numbers) |

## Ordered steps

1. **Wave 1** — five parallel `--bg` editors, slices A–E. Disjoint file ownership.
2. **Parent** — re-assemble, run both checkers, run the shipped test module, fix `docs/styles.md`.

## Verification commands

```bash
python3 .miniouto/scratch/coding-simple/check_skills.py
uv run python .miniouto/scratch/coding-simple/check_style.py
uv run pytest tests/test_coding_simple_style.py -q
uvx ruff check src/ tests/
```

## Definition of done

- [ ] No role body carries a `## What you do` procedure or an `## Output format` block.
- [ ] Every body still names `rwe read`, the no-user-channel fact, the literal delegation command,
      its write permission, and its `rwe` route (install for writers, ephemeral for read-only).
- [ ] `editor` still carries the trailer line; `plan-architect` still carries the plan-file location.
- [ ] outo carries no procedure section; every harness fact above survives.
- [ ] Both checkers print 0 violations; the shipped test module passes; ruff clean.
- [ ] `docs/styles.md` states the new outo character count and the new body shape.

## Blocked-stop condition

Stop and report if a fact that must stay cannot be separated from a procedure that must go.

## Working set

- [ ] M1 wave 1 — slices A–E
- [ ] M2 assembly + checkers + shipped test + docs
