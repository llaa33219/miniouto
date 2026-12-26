# The pending schedule fix — three skills (DONE), then the bundle slimming (DONE)

## What the user ruled

| Skill | Ruling |
|---|---|
| `layer-procedures` | action-forcing → fix |
| `delegation-mechanics` | action-forcing → fix |
| `deep-research` | model-judgment rules → fix |
| `plan-authoring` | keep ("write the plan before implementation" is common sense) |
| `repo-mapping` | keep (essential to the work, not forcing) |

## Where the work stopped
It has NOT been delegated as of the previous session. The three skill files were unchanged then.

## What the continuation session did (2026-12-26, session cont-20261226-002750-08248d)

A pre-flight check of `schedule-fix.md` against the three real files found the brief **defective in
its acceptance criterion**:

- Its `grep -nE` scan matches **5 of the brief own NEW texts**, so a correct rewrite could never pass
  it: `→ N` (the inner tree line), `is verified (§`, `is read.`, `micromanage`, `one request per
  engine`.
- It also matches **fact lines that must survive**: `always` (the `--bg` own-session fact), `Stopping`
  (the trap name "Stopping at the first plausible hit"), `always` (the report-shape sentence), and
  `one request per engine` (which the brief itself keeps inside a line it rewrites).
- Its quoted OLD strings were **normalized** (markdown emphasis and curly quotes flattened, some
  elided with `…`), so a literal copy from the brief fails `rwe edit`. Verified: 93 exact, 29
  emphasis/quote-only, 12 elided, **0 real mismatches** — the brief is not stale, only lossy.

Fixes applied by the parent:

- New scanner `.miniouto/scratch/coding-simple/scan_schedule.py` — every alternative is a phrase the
  brief rewrites; it skips fenced code blocks; it prints `file:line: text` per offending line then
  `scanned N file(s), M directive line(s)`, exit 1 while M > 0. Dry run: 46 directive lines across
  the three files, **0 hits on the brief own NEW texts**. The `--bg` fact line was exempted by
  narrowing `goes to` to `goes to (a|an|one) `.
- `.miniouto/scratch/coding-simple/briefs/schedule-fix-ADDENDUM.md` — overrides the §4 scan, tells the
  editor to copy OLD from the real file, lists the lines that must survive, and narrows scope to one
  file per run.
- Three run briefs `schedule-fix-{A,B,C}-run.md` — one per skill, each naming only its own section of
  the master brief, the allowed deletions, and the file-specific checker traps.

Delegated as three parallel `--bg` editors (the files do not overlap), all alarming
`cont-20261226-002750-08248d`:

| Job | Skill | Run brief |
|---|---|---|
| `38b056` | `layer-procedures` | `schedule-fix-A-run.md` |
| `aecaf3` | `delegation-mechanics` | `schedule-fix-B-run.md` |
| `16068c` | `deep-research` | `schedule-fix-C-run.md` |

Pre-fix backups of the three files are in `/tmp/cs-pre/` and were confirmed byte-identical to the
working tree at delegation time. `check_skills.py` on the three pre-fix files: `checked 3 skill(s),
0 violation(s)`. `scan_schedule.py` on them: `scanned 3 file(s), 46 directive line(s)`.

**The scan to use from now on** (the old grep is dead):

```
python3 .miniouto/scratch/coding-simple/scan_schedule.py [SKILL ...]
```

## The rewrite rule being applied


Delete the word "when": if no fact about how something works is left, the sentence is schedule and
goes. A sentence that states a property, a mechanism, a capability, a role's own output contract, or
a hard constraint stays.

| Keep | Rewrite |
|---|---|
| `editor` is the only role that changes project source files. | One site → one `editor` with one brief. |
| Two runs that write the same file race: `rwe edit` takes no lock. | Two runs are releasable together only when neither needs the other's output. |
| A `--bg` run returns at once; its completion arrives as an inbox message. | Every remaining step depends on another pending run → a tool-free waiting response. |
| The owning `editor`'s focused checks validate its own slice. | An independent full-suite check goes to a `validator` or `commander`. |
| A decision that is not obvious is a `thinker`'s kind of question. | A decision that is not obvious goes to a `thinker`. |
| A `code-reviewer` reads the diff; a `spec-checker` reads the brief against the diff. | The focuses that apply are picked, one reviewer each. |
| The evidence table has one row per load-bearing claim. | Every load-bearing conclusion requires at least two independent sources. |

Mechanics that MUST survive: the literal delegation command and flags, the five-line `--bg`
acknowledgement, the completion alarm's shape, the foreground form, "never two writers on one file",
the three kinds of data dependency as definitions, the six-section brief with worked examples, the
status → result file → artifact reading order, the retry triage table (its Fix column becomes "What
a sharper brief contains"), the 18-role roster tables, every tool name, command, code block, table
and example.

## The scan (REPLACED — see the continuation section above)

The original `grep -nE` scan is dead: it matches five of the brief own NEW texts and four fact lines
that must survive, so no correct rewrite could ever pass it. The replacement is
`python3 .miniouto/scratch/coding-simple/scan_schedule.py [SKILL ...]`, which prints
`scanned N file(s), M directive line(s)` and exits 1 while M > 0. On the pre-fix files it reports
46 directive lines; on a fact-shaped sample, none. It skips fenced code blocks, so the five-line
`--bg` acknowledgement and the worked examples are never flagged.

## Allowed deletions (named in the brief)


- `layer-procedures`: the line "Do not re-run a search that already returned."
- `delegation-mechanics`: the clause "B's brief is never written with a guess for A's answer."; the
  sentence "If it cannot be written as a single sentence, it is two briefs."; the whole
  "## 11. Quick reference" section and its table.
- `deep-research`: the sentence "Every field is filled; 'none' is written where a field is empty."

## After the rewrite
1. `python3 .miniouto/scratch/coding-simple/scan_schedule.py layer-procedures delegation-mechanics deep-research` → `scanned 3 file(s), 0 directive line(s)`, exit 0
2. `python3 .miniouto/scratch/coding-simple/check_skills.py layer-procedures delegation-mechanics deep-research` → `checked 3 skill(s), 0 violation(s)`
3. Inspect each diff against `/tmp/cs-pre/<skill>.md` — every OLD applied, nothing but the named deletions removed, no fact lost.
4. body-length floor still met (checker enforces 50% of the longer source body: current headroom is
   large — layer-procedures 14,914 vs floor 7,955; delegation-mechanics 30,726 vs 9,526;
   deep-research 22,331 vs 6,976)
5. `uv run python .miniouto/scratch/coding-simple/check_style.py` (the style body is untouched, so
   this should be unchanged) and `uv run pytest tests/test_coding_simple_style.py -q`
6. full suite + ruff

Re-assembly is NOT needed: the three files are bundle skills, not parts of `coding-simple.md`.

## RESULT — all three returned, verified by the parent (2026-12-26)

| Job | Skill | Status | Bytes pre → post |
|---|---|---|---|
| `38b056` | `layer-procedures` | done | 15,427 → 14,058 |
| `aecaf3` | `delegation-mechanics` | done | 31,421 → 29,487 |
| `16068c` | `deep-research` | done | 23,088 → 22,401 |

Parent verification (each command run by the parent, not taken from the subagent reports):

- `scan_schedule.py` on the three → `scanned 3 file(s), 0 directive line(s)`, exit 0 (was 46).
- `check_skills.py` on all 28 → `checked 28 skill(s), 0 violation(s)`.
- `check_style.py` → `checked 19 body/bodies in 1 file(s), 0 violation(s)` (the style body was untouched).
- `uv run pytest tests/test_coding_simple_style.py -q` → **418 passed**.
- `uvx ruff check src/ tests/` → `All checks passed!`
- Full diff of each file against `/tmp/cs-pre/<skill>.md` read line by line: every OLD applied, only
  the named deletions removed, no fact lost.
- Structural counts identical where they must be: `layer-procedures` 30 table rows / 10 headings /
  9 procedures and all 10 skill references unchanged; `deep-research` 12 fences / 6 `curl` / 10 URLs /
  14 traps / 58 table rows; `delegation-mechanics` 24 fences, table rows 54 → 45 = exactly the deleted
  Quick-reference table, headings 39 → 38 = its heading, and all pinned literals intact
  (`--style {style}`, `--pm {subagent_pm}`, `--alarm-session {this_session}`, "Never two writers on
  one file", the `--bg` own-session fact, 6 `Matching skill:` lines, 3 worked examples).
- The three ADDENDUM §3 must-survive lines are present in `deep-research`.

**Three defects the checkers could not catch, fixed by the parent in `delegation-mechanics`:**

1. Line 219 — the brief's NEW fragment `each with its own brief.` was appended after "two briefs",
   producing the tautology "two briefs, each with its own brief". Rewritten to "each with its own
   objective".
2. Line 363 — the directive `**Run the verification yourself**` survived as a bold lead-in ahead of
   the brief's fact-shaped NEW text. Rewritten to `**The final check is the orchestrator's own** — …`.
3. Line 392 — the brief's NEW fragment was appended to a sentence that already said "is the sender's
   defect", duplicating the clause. Rewritten to "… is the sender's defect: an under-specified first
   dispatch is reported as such, not as the subagent failing."

Note for any future brief: the master brief's NEW texts are written as replacements for a CLAUSE, not
for a whole line, so an editor that appends instead of replacing produces exactly this class of
defect. A line-level scanner cannot see it — only a diff read does.

## Full suite — first run: 2 failed, 2478 passed, 5 skipped (670 s)

Log: `/tmp/cs-fullsuite.log`. Collected 2485, the same total as the previous session's green run
(2480 passed + 5 skipped), so nothing was lost or skipped by the rewrite.

The two failures are the SIGINT-timing tests this file already flagged as load-related:

```
FAILED tests/test_interrupted_turn_history.py::test_a_keyboard_interrupt_persists_the_transcript_and_stamps_the_turn
FAILED tests/test_interrupted_turn_history.py::test_a_sigint_racing_a_tool_result_stops_the_turn_before_persisting
        AssertionError: the SIGINT'd child never exited; output so far: b'SECOND_CALL\n'
```

Evidence that they are not caused by this work:

- `git diff --stat HEAD -- tests/test_interrupted_turn_history.py tests/harness.py
  src/miniouto/core/{chat,runtime,inbox}.py src/miniouto/storage/{sessions,paths}.py` → **empty**.
  The failing test and every module it drives are byte-identical to HEAD.
- The only modified tracked files are `docs/*.md` (7 files, +35/−20); the rest of the work is
  untracked additions. A docs edit cannot reach pytest.
- The test file never mentions `coding-simple`, `coding_simple` or `default_style` — it reads no
  style and no skill.
- In isolation the file is green: `uv run pytest tests/test_interrupted_turn_history.py -q` →
  `12 passed` (11 s).
- The failure mode is a 30 s `communicate()` deadline on a child that had printed `SECOND_CALL` and
  was parked in `await asyncio.sleep(3600)` — a scheduling/timeout race, not an assertion about
  behaviour.

**What I could NOT establish.** I tried to prove it with a clean baseline (`git worktree add
/tmp/cs-baseline HEAD`) and that run was **invalid**: the venv has miniouto installed as an editable
path pointing at `/home/luke/miniouto/src`, so the "baseline" run imported the WORKING TREE's source
and reported 2062 passed / 5 skipped — the 418 `coding-simple` tests are absent from that count,
which is how the contamination shows. The worktree is removed. A true baseline needs
`PYTHONPATH=/tmp/<worktree>/src`, which I verified selects the worktree's `paths.py`
(`coding-simple.md present: False`) but did not re-run the suite with.

**One real, measured contribution to load.** `ensure_dirs()` force-refreshes every bundled style and
seeds every bundled skill on each call, and the new bundle adds 220 KB of style plus 504 KB of skills
to that work. Measured: 24–31 ms per `ensure_dirs()` with the bundle. The SIGINT children reach
`ensure_dirs()` through `session_store.load` / `begin_turn`, so a 30 s deadline under a fully
parallel 2485-test run has slightly less headroom than before. That is a plausible contributor, not a
proven cause.

A second full run (`/tmp/cs-fullsuite2.log`) is in flight to see whether the two failures reproduce.

## Full suite — second run reproduces, and a VALID baseline settles it

Second run (working tree): **2 failed, 2478 passed, 5 skipped** (665 s). The same two tests, the same
assertion, the same captured child output (`b''` and `b'SECOND_CALL\n'`).

A valid baseline was then run and it fails **identically**:

| Run | Source | Result |
|---|---|---|
| working tree #1 | `/home/luke/miniouto/src` | 2 failed, 2478 passed, 5 skipped (670 s) |
| working tree #2 | `/home/luke/miniouto/src` | 2 failed, 2478 passed, 5 skipped (665 s) |
| **baseline (HEAD 102def7)** | `/tmp/cs-base/src` via `PYTHONPATH` | **2 failed, 2060 passed, 5 skipped** (614 s) |

Baseline integrity was verified BEFORE the run: `miniouto.__file__` = `/tmp/cs-base/src/miniouto/__init__.py`,
`BUNDLED_STYLE_DIR` = `/tmp/cs-base/src/miniouto/default_style`, `coding-simple.md present: False`,
`coding-simple dir: False`, 2067 tests collected, and `grep -c 'coding.simple'` on the finished log = 0.
The baseline's `tests/test_interrupted_turn_history.py` is byte-identical to the working tree's.

**Conclusion (CORRECTED 2026-12-26, after the ESC-ESC fix): the two failures were NOT load-related.**
They were caused by the child process inheriting `SIGINT = SIG_IGN`. Every full-suite run in this
session was launched as a background job (`setsid nohup … &`), and a non-interactive shell sets
`SIG_IGN` for a background job; Python preserves an inherited `SIG_IGN`, so the kernel dropped the
SIGINT and the child never interrupted. The "load-related" reading and the "clean baseline proves it"
reading were both wrong about the MECHANISM — the baseline failed identically because it was launched
the same way. The failures are pre-existing at HEAD and not caused by the `coding-simple` work, which
was the only part of that conclusion that held.

The two failing tests are:

```
tests/test_interrupted_turn_history.py::test_a_keyboard_interrupt_persists_the_transcript_and_stamps_the_turn
tests/test_interrupted_turn_history.py::test_a_sigint_racing_a_tool_result_stops_the_turn_before_persisting
```

Both fail at `_read_rest`'s 30 s `communicate()` deadline: the child printed its marker and then parked
in `await asyncio.sleep(3600)`, and `core/chat.py`'s `BaseException` branch waits a bounded 2 s for the
cancelled future before persisting — so under load the child can miss the parent's 30 s window. Not
touched by this work; fixing them is a separate task in `core/chat.py` / the test's deadline.

**Machine load is the likely trigger, and it is not mine.** Load average 10.4–11.6 across all three
runs, with five `edge` processes from someone else's `/tmp/aptus-scratch/brushprobe` at 99% CPU each,
running for 3 days 15 h. They are outside this project and were left alone.

The measured `ensure_dirs()` cost (24–31 ms with the new bundle) remains a real but small addition to
per-process startup; it is not what breaks these two tests, since the baseline without it fails the
same way.

## 2. The bundle slimming (2026-12-26, same session) — APPLIED and verified

The user then ruled that the bundle itself must follow the manual-not-a-schedule rule: keep only what
an agent cannot derive from the harness, drop every skill that tells it how to work. The test is the
**kind of knowledge**, not the topic — `web-research`'s HTTP status codes and `code-search`'s `rg`
flags are facts, but both skills wrap them in a method, so both went.

**28 → 6 skills.** Kept: `agent-communication`, `computer-gui`, `delegation-mechanics`,
`git-commit-craft`, `plan-authoring` (slimmed to the location fact), plus a new `project-workspace`
that describes `./.miniouto/` without prescribing a layout. Removed 23, listed in
`.miniouto/scratch/slim/COMMON.md`.

Plan: `.miniouto/plans/slim-coding-simple-bundle.md`. Briefs: `.miniouto/scratch/slim/`
(`COMMON.md` + `A-bundle`, `B-outo`, `C-roles1`, `D-roles2`, `E-roles3`, `F-rules`, `G-docs`).
Backups: `/tmp/cs-bundle-pre-slim/`, `/tmp/cs-style-pre-slim.md`, `/tmp/cs-scratch-pre-slim/`.

Verified by the parent:

- bundle 504 KB → 106,807 B; `coding-simple.md` 221,567 → 195,423 B; parses to 1 outo body
  (57,188 chars) + 18 roles in roster order.
- `check_skills.py` → `checked 6 skill(s), 0 violation(s)`.
- `check_style.py` → `checked 19 body/bodies in 1 file(s), 0 violation(s)`.
- `uvx ruff check src/ tests/` → clean.
- `uv run pytest tests/test_coding_simple_style.py -q` → 281 passed, 3 failed (all three are the
  `docs/` count pins that slice `G` owns), 1 skipped with a stated reason.

Five defects the checkers could not catch, fixed by the parent:

1. **The removed-skill rule matched ordinary English.** `F`'s
   `(?<![\w-])(?:…|verification|…)(?![\w-])` flagged "post-edit verification" and "a debugging
   hypothesis". Narrowed in `rules.py` and the shipped test to a REFERENCE form only (backticked,
   `X skill`, `Matching skill: X`, `X/SKILL.md`). Broad hits in the kept skills fell 25 → 7.
2. **Seven real pointers in the kept skills**, then removed: `web-research` ×2 in `computer-gui`,
   `verification` in `git-commit-craft`, `implementation-craft` ×3 and `code-review` ×1 in
   `delegation-mechanics`' worked examples.
3. **Three `.miniouto/docs/` rows survived in the outo Roster** — slice `B` kept the table unchanged
   per its brief, but it then contradicted the rewritten role bodies.
4. **`scan_schedule.py`'s default** still named the three deleted skills.
5. **An empty `parametrize` silently skipped a test** (`RESEARCH_SKILLS = ()`); added a `skipif` with
   the reason.

**Known residue.** `scan_schedule.py` reports 4 lines in the kept skills: `### Quick reference`
headings in `agent-communication` and `computer-gui`, one `→ one` arrow in a `computer-gui`
screen-targeting fact, and one loop step. They were never in the schedule fix's scope, and whether a
kept skill may carry a situation → action table is an open question for the user.

## 3. The ESC-ESC fix (2026-12-26) — APPLIED and verified

The user's report: "esc esc 두번 누르면 정지되야 하는데 정지 안되는 문제". Same symptom as the two
long-failing tests, and it turned out to be the same cause.

**Cause (confirmed, with evidence).** A `miniouto chat` child launched as a background job
(`chat … &` without job control, `nohup`, or any non-interactive launcher) inherits `SIGINT = SIG_IGN`
across exec. Python deliberately preserves an inherited `SIG_IGN`, so `signal.getsignal(SIGINT)` reads
`SIG_IGN` and the kernel drops the signal before Python sees it — the TUI's ESC-ESC SIGINT never
interrupts the turn and it stays busy until the 10 s grace force-kills it. Measured in the wedged
children: `orig_sigint=<Handlers.SIG_IGN: 1>` and `/proc/<pid>/status` `SigIgn: 0000000001001006`
(bit 1 = SIGINT ignored).

**Fix** — `src/miniouto/core/chat.py`, 30 lines in `run_chat`: when on the main thread and SIGINT is
`SIG_IGN`, install `signal.default_int_handler` for the turn and restore `SIG_IGN` in a `finally`.
A non-main caller (a TUI worker thread) cannot set handlers and is left alone.

**Verified by the parent, not taken from the report:**

- `uv run pytest tests/test_interrupted_turn_history.py -q` → **13 passed** (was 12, one new
  regression test `test_a_sigint_works_when_the_process_inherited_sig_ign`).
- The two long-failing tests under the exact breaking condition — a launcher that ignores SIGINT:
  `2 passed in 3.36s`, `pytest exit code: 0`.
- The REAL surface: a child that inherited `SIG_IGN`, parked in its provider call, sent the TUI's
  SIGINT → `child EXITED rc=0`, `ESCAPED KeyboardInterrupt`, `STATUS ['interrupted']`.
- `uv run pytest tests/test_tui_app.py tests/test_chat_interrupt.py tests/test_terminate_turn.py -q`
  → 135 passed; `uvx ruff check src/ tests/` → clean.

**Refuted hypotheses** (each with evidence in the run's result file): a second KeyboardInterrupt
breaking `concurrent.futures.wait`; `supervised_run`'s `finally` wedging; the daemon turn-loop thread
or `atexit` keeping the process alive; the TUI's `_settle_chat_child` / group-kill ladder being broken.

**Still open.** A separate ~3 % flake in
`test_a_sigint_racing_a_tool_result_stops_the_turn_before_persisting` when SIGINT is NOT ignored: the
self-SIGINT in `after_tool_call` races the turn loop reaching the next `BEFORE_LLM_CALL` (inbox
drain), so `turn_future.cancel()` sometimes cancels first. Observed 3/40, 2/35, 4/60. Distinct cause,
left untouched by the minimal-diff brief.
