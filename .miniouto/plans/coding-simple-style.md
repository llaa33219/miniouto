# coding-simple — a manual, not a schedule

## Goal

A sixth bundled style, `coding-simple`: every capability and mechanism of `coding-work` and
`coding-ultra`, and none of their scheduling policy. The prompt and its 28-skill bundle say what each
thing is and how to operate it, never when to use it. Huge and tiny tasks are equally workable.

Deliverables: `src/miniouto/default_style/coding-simple.md` (one `<outo>` body plus 18 role tags),
`src/miniouto/default_style/skills/coding-simple/<skill>/SKILL.md` × 28,
`tests/test_coding_simple_style.py`, and the docs that enumerate bundles and counts.

## Scope (in / out)

**In** — the style, its bundle, the new test module, the docs that enumerate bundled styles and skill
counts, the scratch tooling under `.miniouto/scratch/coding-simple/`.

**Out** — `AGENTS.md` (read-only by default; its "5 style bundles, 67 skills" and its file table
become stale: report, never rewrite), the five existing styles and their bundles, every
`src/miniouto/**/*.py` file.

## Constraints

- Text files through `rwe`. The one Bash transformation is the final concatenation of the four part
  files (`cat` with explicit paths), verified with `rwe read` and `parse_style`.
- No commit / push / publish, no `sudo`, no deletion except one explicitly named path.
- The binding contract is `.miniouto/scratch/coding-simple/CONTRACT.md`; the enforced rules are
  `.miniouto/scratch/coding-simple/rules.py`; the checkers are `check_skills.py` and
  `check_style.py` beside them.
- The commit-trailer bot id is fixed: `Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>` (the `miniouto-coding-simple[bot]` GitHub user id, supplied by the user and read back from the API).

## Target files

| Path | Owner |
|---|---|
| `src/miniouto/default_style/skills/coding-simple/<skill>/SKILL.md` × 28 | skills-1 … skills-9 |
| `.miniouto/scratch/coding-simple/parts/outo.md` | outo |
| `.miniouto/scratch/coding-simple/parts/roles-{1,2,3}.md` | roles-1 … roles-3 |
| `src/miniouto/default_style/coding-simple.md` | parent (assembly) |
| `tests/test_coding_simple_style.py` | tests |
| `docs/{styles,skills,storage,README,automation,development}.md` | docs |

## Ordered steps

1. **Wave A** — 13 parallel `--bg` editors: nine skill slices, the outo body, three role parts.
2. **Parent** — assemble `coding-simple.md` from the four part files; run both checkers.
3. **Wave B** — four parallel `--bg` runs: the test module, the docs, a reviewer (schedule-language
   leak hunt over the style and the bundle), a validator (full suite, lint, real surface).
4. **Parent** — fix what review and validation return, re-verify, close the plan.

## Decisions

- Union roster (18 roles) and union bundle (28 skills); ultra is the base, work-only material is
  folded in, nothing is dropped for being duplicated in the other style.
- `layer-procedures` survives as a menu of nine procedures; the L1–L9 order goes.
- Mechanisms stay: the alarm, the turn boundary, the inbox, result handling, the hard blocks, the
  role channel fact. Every statement of when to use any of them goes.
- The outo body carries no question policy at all.
- Docs keep the pinned five-bundle total (67) and add the sixth bundle (28; 95 across six).
- `coding-simple` has its own commit trailer, given by the user: `Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>`. `git-commit-craft` spells it exactly; the outo hard-blocks row and the `editor` role body name it.

## Verification commands

```bash
python3 .miniouto/scratch/coding-simple/check_skills.py
uv run python .miniouto/scratch/coding-simple/check_style.py
uv run pytest tests/test_coding_simple_style.py -q
uv run pytest -q
uvx ruff check src/ tests/
MINIOUTO_HOME=/tmp/coding-simple-home uv run python -m miniouto style list
```

## Definition of done

- [ ] `coding-simple.md` parses to 1 outo body + 18 roles in roster order; both checkers print
      0 violations.
- [ ] 28 skill directories, valid frontmatter, no persona, no read-trigger, no layout token.
- [ ] `uv run pytest -q` green; `uvx ruff check src/ tests/` clean.
- [ ] Docs list the sixth bundle; `AGENTS.md` untouched and its staleness reported.

## Blocked-stop condition

Stop and report if a slice cannot be written without inventing a fact neither source states, or if a
checker rule and the contract disagree about whether a sentence is schedule or mechanism.

## Working set

- [x] M1 contract, rules, checkers, briefs
- [x] M2 wave A — 14 slices done: 28 skills, outo + 18 roles, test module
- [x] M3 assembly + checkers — `coding-simple.md` 221,551 B after the review fixes (re-assembled from the parts); outo + 18 roles; both checkers 0 violations; 411/411 new tests pass
- [x] M4 wave B — docs, review and validation done; every review finding either fixed or judged a mechanics fact (reasons in the report)
- [x] M5 fixes — applied and verified. Trailer `Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>` added (outo hard-blocks row, editor role body, git-commit-craft §4–§6). Full suite after the trailer change: 2480 passed / 5 skipped / 0 failed.
- [x] M6 schedule fix (user ruling on the finished style) — `layer-procedures`, `delegation-mechanics` and `deep-research` rewritten from directives to facts by three parallel `--bg` editors (`38b056`, `aecaf3`, `16068c`), then inspected and corrected by the parent. `plan-authoring` and `repo-mapping` left unchanged by ruling. Verified: `scan_schedule.py` 0 directive lines (was 46), `check_skills.py` 28 skills 0 violations, `check_style.py` 19 bodies 0 violations, 418/418 style tests, ruff clean. Details: `.miniouto/summary/tui-20261225-150821-168bee/01-schedule-fix.md`.
