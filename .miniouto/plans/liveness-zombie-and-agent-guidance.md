## Goal

A force-killed (SIGKILL, unreaped) owner/wake/`--bg` process must never be reported as still running by `miniouto status` / `miniouto session status`, and must never suppress an automatic wake. Bundled agents must (a) identify themselves by exact session and give the literal reply command when they message another agent, (b) answer through `miniouto message insert`, (c) never leave async work without an alarm, and (d) know when `Computer` is justified.

## Scope (in / out)

- In: `core/spawn_state.py` liveness + its tests + liveness docs; the three `agent-communication` SKILL.md files; the four `computer-gui` SKILL.md descriptions; the five bundled style bodies; `docs/styles.md` / `docs/skills.md` sync.
- Out: `core/owner.py`, `core/wake.py`, `cli/session.py` (they already delegate liveness to `spawn_state`); the marker schema; AGENTS.md (read-only without an explicit request); any new skill (bundle counts are asserted).

## Constraints

- One editor per file set; never two writers on one file. AGENTS.md and tests pinned literals stay untouched.
- Skill files do not expand tokens (`{this_session}` stays literal); style bodies do.
- A style body must never point at a skill its bundle does not ship (`coding.md` ships only `web-research`).

## Target files

- A: `src/miniouto/core/spawn_state.py`; `tests/test_spawn_state.py`, `tests/test_auto_wake.py`, `tests/test_session_status.py`; `docs/core.md`, `docs/storage.md`
- B: `src/miniouto/default_style/skills/{coding-work,coding-pro,coding-ultra}/agent-communication/SKILL.md`; `src/miniouto/default_style/skills/{default,coding-pro,coding-work,coding-ultra}/computer-gui/SKILL.md`
- C1: `src/miniouto/default_style/coding-work.md` (outo body + all 8 role bodies)
- C2: `src/miniouto/default_style/coding-pro.md` (outo body + all 5 role bodies)
- C3: `src/miniouto/default_style/coding-ultra.md` (outo body + all 16 role bodies)
- D: `src/miniouto/default_style/{default,coding}.md`
- E: `docs/styles.md`, `docs/skills.md`


## Ordered steps

1. [x] A — liveness (449e1c): `_has_running_thread` reads `/proc/<pid>/task/*/stat`; zombie = dead, leader-Z with a live worker = alive, unknown = unchanged. 6 new tests. Parent fixed two docstrings. Real CLI: zombie owner -> `owner: null`, zombie wake -> settled `error`, `ensure_wake` no longer suppressed.
2. [x] B — agent-communication (3 copies) + computer-gui descriptions (4 copies).
3. [x] C — style bodies (coding-work, coding-pro, coding-ultra, default, coding): Computer criteria, alarm rule, answer-in-turn, own-session + literal reply command. Parent fixed leaked `rwe` prefixes twice.
4. [x] D — docs sync (docs/styles.md, docs/skills.md, docs/tools.md).
5. [x] Review + validate: two independent reviewers (386701 approve/nits, 9e8bde request-changes). All 5 should-fix findings fixed by 6 editors; 30 regression pins added (b54da5). Full suite `1 failed, 1994 passed, 5 skipped`; the failure is a pre-existing TUI flake (3/5 on clean HEAD). ruff clean.

## Not done / left for the user

- The INSTALLED `miniouto` (`~/.local/bin/miniouto`, a `uv tool` copy) does NOT contain the fix: it still reports a zombie owner as alive, and the five installed styles under `~/.miniouto/style/` are the pre-change copies. Reinstall/upgrade is the user's decision and the environment is off limits to this work (AGENTS.md, Development environment).
- Pre-existing harness race (out of scope): an alarm inserted between a one-shot run's last inbox drain and `owner.release` is stranded until the next wakeup.
- The TUI inbox-cache race behind `tests/test_tui_app.py::test_a_mid_turn_message_is_painted_once_after_delivery` was fixed later in the same release (see `repetition-fold-and-inbox-signature.md`).

## Decisions

- Fix at the probe (`spawn_state`), not per caller: `owner_alive`, `marker_is_live`, `pending_spawns`, `live_wakes`, `settle_dead_markers` all inherit it.
- A `Z` leader with a live worker thread is a live process (measured) — so scan `/proc/<pid>/task/*/stat`, never decide from the leader alone.
- The alarm obligation lives in the bodies (it binds every turn) with the literal `{this_session}` notifier; the procedure stays in the skill.

## Verification commands

- `uv run pytest tests/test_spawn_state.py tests/test_auto_wake.py tests/test_session_status.py tests/test_chat_delegation.py -q`
- `uv run pytest tests/test_style_guidance.py tests/test_style_skills_seed.py tests/test_skills_listing.py -q`
- `uvx ruff check src/ tests/`
- Real surface: scratch `MINIOUTO_HOME`, SIGKILLed unreaped child as owner marker → absent from `python -m miniouto session status <s>` and `status`.

## Definition of done

- [x] Zombie process is not listed as owner/wake/pending and no longer suppresses a wake; its `running` marker settles to `error`.
- [x] Every agent-communication scenario shows sender session + literal reply command; answer obligation stated.
- [x] Every body states the alarm obligation; role bodies carry the trigger.
- [x] Computer criteria + trigger in every body that mentions it.
- [x] Pinned tests green (30 new pins), ruff clean, docs synced.
- [x] Verified on the real CLI surface (scratch home); the installed uv-tool copy still needs a reinstall.
