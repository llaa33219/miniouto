# coding-simple style — session tui-20261225-150821-168bee summary
(2026-12-26, status: the three-skill schedule fix is APPLIED and verified; full suite 2478 passed / 5 skipped / 2 failures that a clean HEAD baseline reproduces — pre-existing, not caused by this work)

## 1. Background & Goal (Why)

The user asked (in Korean) for a new bundled miniouto style **`coding-simple`**: it carries **every**
capability and mechanism of the bundled styles `coding-work` and `coding-ultra`, and **none of their
scheduling policy**. The prompt and its skill bundle are a *manual*: what each thing is, what it does,
how to operate it — never *when* to use it. The model decides that itself; a huge task and a one-line
task are equally workable. "사람으로 치면 모든 도구와 그 설명서를 다 가지고 있으면서 그걸 언제 쓸지를
안 알려주는 것."

Required deliverables: the style file (one `<outo>` body + role tags), a skill bundle translating
work ∪ ultra skills, docs, tests. No commit/push unless asked.

## 2. Current State (What)

### Done and verified (before the current in-flight step)
- `src/miniouto/default_style/coding-simple.md` — 221,567 B; outo 72,126 chars + **18 role tags**
  (`file-picker, code-searcher, directory-lister, researcher, researcher-docs, researcher-web, thinker, deep-thinker, plan-architect, context-pruner, commander, editor, code-reviewer, reviewer, spec-checker, validator, doc-writer, doc-reviewer`).
- `src/miniouto/default_style/skills/coding-simple/<skill>/SKILL.md` × **28** (455,818 B) — the union
  of work's 19 and ultra's 28; ultra is the base, work-only material folded in.
- `tests/test_coding_simple_style.py` — 818 lines, 419 tests, mirrors the build-time rule tables,
  imports nothing from `.miniouto/scratch/`.
- Docs updated: `docs/{styles,skills,storage,README,automation,development,usage}.md`.
- Commit trailer fixed by the user: `Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>`
  (id read from `https://api.github.com/users/miniouto-coding-simple[bot]`). It appears in the outo
  hard-blocks row, the `editor` role body, and `git-commit-craft` §4–§6 (6 occurrences).
- Verification at that point: `check_style.py` → `checked 19 body/bodies in 1 file(s), 0 violation(s)`;
  `check_skills.py` → `checked 28 skill(s), 0 violation(s)`; `uvx ruff check src/ tests/` → clean;
  **full suite 2480 passed, 5 skipped, 0 failed** (609 s).
- `AGENTS.md` untouched (read-only by default); its "5 style bundles, 67 skills" is now stale and
  must be reported to the user, never rewritten.

### In progress — the last step, NOT yet applied
The user reviewed the finished style and ruled:
- `layer-procedures` → **action-forcing, must be fixed**
- `delegation-mechanics` → **action-forcing, must be fixed**
- `deep-research` → **must be fixed** (model-judgment rules)
- `plan-authoring` ("write the plan before implementation") → **do not change** (common sense)
- `repo-mapping` (tool guidance) → **do not change** (essential, not forcing)

The master brief `.miniouto/scratch/coding-simple/briefs/schedule-fix.md` (42,493 B) holds the per-line
OLD → NEW for all three skills. Backups of the three files (pre-fix) are in
`/tmp/cs-pre/{layer-procedures,delegation-mechanics,deep-research}.md`.

### Delegated and COMPLETED in this session (cont-20261226-002750-08248d) — three parallel `--bg` editors

A pre-flight check found the master brief **defective in its acceptance criterion**: its `grep -nE`
scan matches 5 of its own NEW texts and 4 fact lines that must survive, and its quoted OLD strings
were normalized (emphasis / curly quotes flattened, some elided with `…`), so a literal copy fails
`rwe edit`. Verified OLD fidelity: 93 exact, 29 emphasis/quote-only, 12 elided, **0 real mismatches**.

Parent fixes:
- `.miniouto/scratch/coding-simple/scan_schedule.py` — the replacement scanner (every alternative is a
  phrase the brief rewrites; skips fenced code blocks; `scanned N file(s), M directive line(s)`, exit
  1 while M > 0). Pre-fix files: 46 directive lines. **0 hits on the brief own NEW texts.**
- `.miniouto/scratch/coding-simple/briefs/schedule-fix-ADDENDUM.md` — overrides the §4 scan, requires
  copying OLD from the real file, lists the lines that must survive, narrows scope to one file per run.
- `.miniouto/scratch/coding-simple/briefs/schedule-fix-{A,B,C}-run.md` — one run brief per skill.

| Job | Skill | Run brief |
|---|---|---|
| `38b056` | `layer-procedures` | `schedule-fix-A-run.md` |
| `aecaf3` | `delegation-mechanics` | `schedule-fix-B-run.md` |
| `16068c` | `deep-research` | `schedule-fix-C-run.md` |

Details and the post-return verification list: `01-schedule-fix.md`.
## 3. Key Decisions & Rationale

- **Union roster (18) and union bundle (28).** work's `researcher`/`reviewer` and ultra's
  `researcher-docs`/`researcher-web`/`code-reviewer` all ship.
- **Mechanisms stay, schedule goes.** Kept: the alarm, the turn boundary ("a response with no tool
  call ends the turn"), the inbox, result handling, hard blocks, the role channel fact ("a subagent
  has no user channel"). Removed: size ladder (T0–T3), delegation mandate and scale rules, question
  policy, skill read-triggers, the Computer gate, L1–L9 order, worktree-by-default, three-strike,
  request-type → deliverable table, docs keyword trigger, work-or-yield table, "never poll".
- **`plan-architect` writes only the plan file its brief names, and only when the brief asks.** This
  matches ultra's source and the `plan-authoring` skill. The outo roster `Writes?` cell is
  `Plan file only`. (An earlier brief of mine wrongly said "analysis, never files"; corrected.)
- **The outo body carries no question policy at all.** Role bodies keep only the channel fact.
- **`coding-simple` has its own commit trailer** (bot id supplied by the user). The forbidden tables
  forbid only the OTHER styles' trailers/ids and the pattern `miniouto-coding-(?!simple\b)[a-z]`.
- **Review items deliberately left unchanged** (judged mechanism, not schedule):
  `agent-communication` "Re-insert only when concrete remaining work exists" (loop termination),
  `verification`'s own "layers 1–3", `git-commit-craft` "Two commits, unless the user asked for one"
  (authorization fact).
- **The numeric ranges went in the schedule fix** (the user ruled `deep-research` a model-judgment
  skill and `layer-procedures` action-forcing): `deep-research` "2–6 sub-questions" ×3 and "≥2 source
  classes" → unquantified ("independent sub-questions", "More than one source class");
  `layer-procedures` "2–3 editors" and "2–3 `thinker` probes" → "several `editor`s" and "each a
  `thinker` probe". Both files now carry zero occurrences of `2–6` / `2–3` / `2–4` / `≥2`.
- **Delegation mechanics used:** 14 wave-A editors, then docs/reviewer/validator, then fix-A/fix-B,
  each as separate `--bg` commands; at most 3 concurrent after an early 429 burst (14 at once → 11
  failed with provider rate limit).

## 4. Next Steps

1. ~~Delegate the schedule fix~~ — DONE: three parallel `--bg` editors (`38b056`, `aecaf3`, `16068c`),
   all `status: done`; every diff inspected; both checkers clean; 418/418 style tests pass; ruff clean.
2. **Full suite: 2 failed / 2478 passed / 5 skipped, twice — and a VALID baseline fails the same two.**
   Collected 2485, the same total as the previous green run, so nothing was lost. The failures are
   `test_interrupted_turn_history`'s two SIGINT-timing tests. A clean HEAD baseline
   (`PYTHONPATH=/tmp/cs-base/src`, verified to import the worktree and to have no `coding-simple`)
   gives **2 failed / 2060 passed / 5 skipped** — identical failures with the bundle absent. So they
   are pre-existing at HEAD and not caused by this work. Trigger is machine load (load average
   ~10–11, five `edge` processes from someone else's `/tmp/aptus-scratch/brushprobe` at 99% CPU for
   3 days). Evidence, baseline-integrity checks and the measured 24–31 ms `ensure_dirs()` cost:
   `01-schedule-fix.md`.
3. **Report to the user in Korean**: what changed, the evidence, the two pre-existing failures with
   their baseline proof, and the things only they can decide — `AGENTS.md` still says "5 style
   bundles, 67 skills" (read-only, never rewritten by me), no commit was made (none authorized), and
   whether to fix the two pre-existing SIGINT tests (a separate task in `core/chat.py` / the test's
   30 s deadline).
4. Optional, only if the user asks: a `reviewer` pass over the three rewritten skills to confirm no
   directive survived. The parent own line-by-line diff read already covers this.

## 5. Gotchas & Verification

- **`rwe` addresses are 1-based hexadecimal.** `rwe read FILE 3d` is decimal line 61. Passing a
  decimal number reads/edits the wrong line (this happened twice; a review caught one, a checker the
  other). Always copy the address exactly as `rwe read` prints it.
- **`rwe edit` takes OLD/NEW pairs**; all pairs address the same pre-edit snapshot; at most ONE
  argument may be `-` (stdin). A multi-line replacement is ONE NEW argument with newlines (bash
  `$'a\nb'`), never two arguments. The NEW argument carries no address prefix.
- **`rwe write FILE - <<'EOF'`** ends its stdin at the first line reading `EOF`; use another
  delimiter (`<<'SKILL_EOF'`) for a body that shows an `EOF` heredoc.
- **`rwe write` refuses an existing file** — use `rwe edit`, or `rm` one explicit path first.
- `check_style.py` on a role-only part file: it stubs `<outo>` so role tags parse (fixed earlier).
- The two `test_interrupted_turn_history` SIGINT-timing tests failed under load in one full-suite run
  and passed in isolation and in the final run; a pristine-HEAD baseline failed the same two, so they
  are load-related, not caused by this work.
- A validator run once left a full-suite pytest in the background with a notifier aimed at its own
  finished session; the wrapper shell was killed so no stray wake could start an agent turn.
- A detached background job needs `setsid nohup … </dev/null > /dev/null 2>&1 &` plus `disown`; plain
  `nohup … &` was killed by the tool's pipe-holding grace period mid-run (the log stopped at 12 dots).
- A NEW text in a brief is a replacement for a CLAUSE, not for a line. An editor that appends it
  produces a tautology or a duplicated clause that no line-level scanner can see — read the diff.
- The master brief's `grep -nE` scan is dead (matches 5 of its own NEW texts and 4 must-survive fact
  lines). Use `scan_schedule.py`; see `01-schedule-fix.md`.

Verification commands:
```bash
python3 .miniouto/scratch/coding-simple/scan_schedule.py          # 0 directive lines
python3 .miniouto/scratch/coding-simple/check_skills.py           # 28 skills, 0 violations
uv run python .miniouto/scratch/coding-simple/check_style.py      # 19 bodies, 0 violations
uv run pytest tests/test_coding_simple_style.py -q                # 418 passed
uv run pytest -q                                                  # ~10 min
uvx ruff check src/ tests/
```

## 6. File Map

- `src/miniouto/default_style/coding-simple.md` — the assembled style (outo + 18 roles).
- `src/miniouto/default_style/skills/coding-simple/` — the 28-skill bundle.
- `tests/test_coding_simple_style.py` — shipped contract pins for the style, bundle, docs needles.
- `.miniouto/scratch/coding-simple/CONTRACT.md` — the translation contract (prose).
- `.miniouto/scratch/coding-simple/rules.py` — enforced rule tables (SKILLS, ROLES, ROLE_SKILL,
  SKILL_TOKENS, COMMAND, BODY/ROLE/OUTO literals, FORBIDDEN_LITERALS/PATTERNS, TRAILER,
  TRAILER_ROLES, SKILL_REQUIREMENTS, SKILL_FORBIDDEN_TEXT).
- `.miniouto/scratch/coding-simple/check_skills.py`, `check_style.py` — the two checkers.
- `.miniouto/scratch/coding-simple/scan_schedule.py` — the replacement directive scanner (added in the
  continuation session; the master brief's `grep -nE` scan is dead).
- `.miniouto/scratch/coding-simple/briefs/` — COMMON.md, skills-1..9, outo, roles-1..3, tests, docs,
  review, validate, fix-A, fix-B, schedule-fix.md (the master brief), **schedule-fix-ADDENDUM.md**
  (overrides its §4 scan) and **schedule-fix-{A,B,C}-run.md** (one run brief per skill).
- `.miniouto/scratch/coding-simple/parts/{outo,roles-1,roles-2,roles-3}.md` — the parts the style is
  concatenated from; edit these, then re-assemble.
- `.miniouto/plans/coding-simple-style.md` — the plan (M1–M5 all checked).
- `/tmp/cs-pre/*.md` — pre-fix backups of the three skills.

## 7. Original Brief & Contract

User request (Korean, verbatim intent): "coding-simple이라는 style을 만들자. 말 그대로 simple이라는거야.
coding같이 뭣도 없는게(의도적 단순함) 아니라 coding-simple은 work와 ultra의 모든 지침을 가지고 있지만,
단 하나가 없어. 작업 진행 방식. … 그거 말고는 나머지는 다 가지고 있는거야. 거대한 작업도 진행 가능하고,
간단한 작업도 진행 가능하지. 뭐가 '어느 상황에 어떻게 쓸지'는 다 알지만, '언제'쓰라고는 명시되어있지
않은거야. … style skills는 저 둘에 있는거 싹 가져오긴 하는데, 각각 이 스타일에 맞게 번역(어떻게 쓰는지에
집중.)해서 다 넣어두는게 중요하다고 봐."

Later rulings, verbatim: "layer-procedures -> 행동 강제. 수정 필요. / delegation-mechanics -> 행동 강제
수정 필요 / plan -> 구현 전 계획서를 쓰는 것은 상식. 구현 후에 계획서를 쓰는 것은 상식적으로 납득
불가능한 행위. 또한 plan을 열람한 것 자체가 계획서를 쓰기 위함이기 때문에 수정하지 않음. / repo mapping
-> 행동을 강제하기 보다는 작업을 위한 필수적인 부분으로 보임. 수정하지 않음. / deep-research -> 수정
필요. 모델이 판단할 부분."

And: "https://api.github.com/users/miniouto-coding-simple[bot] 봇 id 이거 써라"

Session contract: this is the TUI session `tui-20261225-150821-168bee`; no delegation contract
(`--alarm-session` / `--return`) is attached to this run. Subagent commands use
`--style coding-work --role <tag> --bg --pm kimi-code-plan/k3.2-flash:high --alarm-session tui-20261225-150821-168bee --return`.
The user writes in Korean; replies are in Korean. No commit/push without an explicit instruction.
