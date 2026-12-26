# Slim the `coding-simple` bundle to harness facts

## Goal

`coding-simple` keeps only what an agent cannot derive from the harness itself — commands, flags,
status codes, file locations — and drops every skill that tells it how to work. A new
`project-workspace` skill describes what `./.miniouto/` IS so an agent can use it on its own terms.

## Scope (in / out)

**In** — `src/miniouto/default_style/skills/coding-simple/` (28 → 6), the four part files under
`.miniouto/scratch/coding-simple/parts/`, `rules.py`, `check_skills.py`, `check_style.py`,
`tests/test_coding_simple_style.py`, `docs/{styles,skills,storage,README,automation,development,usage}.md`.

**Out** — `AGENTS.md` (read-only; its "5 style bundles, 67 skills" is stale and reported, never
rewritten), the five other styles and their bundles, every `src/miniouto/**/*.py` outside
`default_style/`, `~/.miniouto/` (generated; `ensure_dirs()` force-refreshes it from the package).

## Constraints

- Text files through `rwe` only. The one Bash transformation is the final concatenation of the four
  part files, verified with `rwe read` and `parse_style`.
- No commit / push / publish, no `sudo`, no deletion except one explicitly named path per command.
- A skill body carries NO layout token (`{cwd}`, `{skills`, `{miniouto-home}`, `{file:`) — skills are
  not token-expanded. Only `{this_session}` / `{style}` / `{subagent_pm}` may appear, as literal text.
- A skill body carries no role persona (`you are the **…`) and no read-instruction opener in
  `description:`.
- Backups: `/tmp/cs-bundle-pre-slim/`, `/tmp/cs-style-pre-slim.md`, `/tmp/cs-scratch-pre-slim/`.

## Decisions

- **The test is knowledge kind, not topic.** A fact the agent cannot derive from the harness stays;
  an instruction about how to work goes. `web-research`'s HTTP status codes and `code-search`'s `rg`
  flags ARE facts, but both skills wrap them in "how to search", so both go.
- **28 → 6.** Kept: `agent-communication`, `computer-gui`, `delegation-mechanics`,
  `git-commit-craft`, `plan-authoring`. New: `project-workspace`.
- **`plan-authoring` stays but stops prescribing a format.** The nine parts, `BOULDER.json` /
  `CHECKPOINTS.md` / `DECISIONS.md`, the lifecycle and the quality-bar checklist go. What stays is
  the location fact `./.miniouto/plans/<kebab-case-name>.md` and that the format is the agent's own.
- **`.miniouto/` gets a describing skill, not a prescribing one.** The harness reads exactly one path
  under it (`summary/<session>/`, via `continue_session`). Everything else is the agent's, with no
  fixed layout.
- **The fixed documentation tree in the outo body goes entirely** (lines 460–582 of `parts/outo.md`:
  the tree, the ownership table, the ADR / CHANGELOG / session-note / INDEX templates, the bootstrap
  procedure, the docs-only pass). That is the single largest constraint in the style.
- **`doc-writer` / `doc-reviewer` keep their write permission, lose their fixed path.** "Writes docs,
  never source" stays; `.miniouto/docs/` as the mandated location goes.
- **17 of 18 roles lose their declared working-method skill.** `plan-architect` keeps
  `plan-authoring`. Each role body's `## What you do` (12–17 bullets, 6,000–8,500 chars) already
  states the job, so only the pointer paragraph goes.
- **Total bundled skills 95 → 73** (five original bundles stay at 67; `coding-simple` 28 → 6).
- **`check_skills.py`'s 50 % body floor needs two exemptions**: `plan-authoring` is deliberately
  slimmed, and `project-workspace` has no source in either bundle.

## Target files

| Path | Slice |
|---|---|
| `src/miniouto/default_style/skills/coding-simple/` (delete 23, slim 1, create 1) | A |
| `.miniouto/scratch/coding-simple/parts/outo.md` | B |
| `.miniouto/scratch/coding-simple/parts/roles-1.md` | C |
| `.miniouto/scratch/coding-simple/parts/roles-2.md` | D |
| `.miniouto/scratch/coding-simple/parts/roles-3.md` | E |
| `rules.py`, `check_skills.py`, `check_style.py`, `tests/test_coding_simple_style.py` | F |
| `docs/*.md` | G (wave 2) |
| `src/miniouto/default_style/coding-simple.md` | parent (assembly) |

## Ordered steps

1. **Wave 1** — six parallel `--bg` editors, slices A–F. Disjoint file ownership; none writes a file
   another writes.
2. **Parent** — re-assemble `coding-simple.md` from the four part files; run both checkers; run the
   shipped test module.
3. **Wave 2** — slice G (docs counts), then a `validator` on the full suite.
4. **Parent** — inspect every diff, close the plan.

## Verification commands

```bash
python3 .miniouto/scratch/coding-simple/scan_schedule.py
python3 .miniouto/scratch/coding-simple/check_skills.py
uv run python .miniouto/scratch/coding-simple/check_style.py
uv run pytest tests/test_coding_simple_style.py -q
uv run pytest -q
uvx ruff check src/ tests/
MINIOUTO_HOME=/tmp/coding-simple-home uv run python -m miniouto style list
```

## Definition of done

- [x] Bundle holds exactly 6 skills; both checkers print 0 violations; the shipped test module passes.
- [x] `coding-simple.md` parses to 1 outo body + 18 roles in roster order.
- [x] No removed skill name appears anywhere in the style, the bundle, `rules.py` or the test.
- [x] No layout token in any skill body; no persona; no read-instruction opener.
- [x] `docs/` states 6 skills for `coding-simple` and 73 across six bundles; `AGENTS.md` UPDATED
      (the user authorized it): counts, the seeder policy, the missing `coding-simple.md` row, the
      stale `0.13.4` version and the stale `~2010 tests` count.
- [x] `uvx ruff check src/ tests/` clean.
- [ ] full suite green apart from the two pre-existing `test_interrupted_turn_history` SIGINT
      failures (the ESC-ESC editor `2465cf` owns those; still diagnosing).

## Blocked-stop condition

Stop and report if a slice cannot be written without inventing a fact neither the harness nor the
existing file states, or if a checker rule and the new contract disagree about one sentence.

## Working set

- [x] M1 wave 1 — slices A–F all returned `done`; every diff inspected by the parent
- [x] M2 assembly + both checkers + shipped test
- [x] M3 wave 2 — docs (`a1f06b`): every count and roster updated; the style test module is
      `284 passed, 1 skipped`
- [x] M4 seeder mirror (user ruling) — `storage/paths.py` now MIRRORS a bundled style's seeded
      skill root to its bundle: a skill or file the bundle no longer has is REMOVED. A root the
      bundle does not define is never touched. `tests/test_style_skills_seed.py` updated
      (12 passed). Verified on a scratch copy AND on the real `~/.miniouto`: `coding-simple`
      28 → 6, 73 files total, 0 byte discrepancies against the package, and the style's skill
      token now renders 6 entries instead of 28.
- [ ] M5 validation + plan close (the full suite is still owed)

## Parent fixes applied after wave 1

1. **The removed-skill rule matched ordinary English.** `F` added
   `(?<![\w-])(?:…|verification|…)(?![\w-])`, which flags "post-edit verification" and "a debugging
   hypothesis" — mechanism prose that must stay. Narrowed in `rules.py` and the shipped test to a
   REFERENCE form only: backticked, `X skill`, `Matching skill: X`, `X/SKILL.md`. Broad hits across the
   six kept skills fell 25 → 7; the part files fell to 0.
2. **Seven real pointers in the kept skills**, then removed: `web-research` ×2 in `computer-gui`,
   `verification` in `git-commit-craft`, `implementation-craft` ×3 and `code-review` ×1 in
   `delegation-mechanics`' worked examples (replaced with `plan-authoring` / `none`).
3. **Three `.miniouto/docs/` rows survived in the outo Roster** (slice `B` kept the table unchanged per
   its brief, but the roster contradicted the new role bodies). Rewritten to name no fixed path.
4. **`scan_schedule.py`'s default** still named the three deleted skills; now the six that remain.
5. **An empty `parametrize` silently skipped a test.** `RESEARCH_SKILLS = ()` made
   `test_research_skills_write_only_under_tmp` collect nothing; added a `skipif` with the reason.

## Known residue

`scan_schedule.py` reports 4 lines in the kept skills — `### Quick reference` headings in
`agent-communication` and `computer-gui`, one `→ one` arrow in a `computer-gui` screen-targeting fact,
and one loop step. They were never in the schedule fix's scope (that brief covered three skills), and
whether a kept skill may carry a situation → action table is a question the user has not answered.
