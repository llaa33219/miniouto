# TUI config truthfulness — what the chips show must be what the runtime sends

## Goal

The TUI's chips and settings popup must show exactly what the runtime will send for THIS
session, and must update live when any of the three stores change underneath them. Every
reproduced defect that lets a write silently break or redirect another session is closed.

## Scope (in / out)

IN:
- `cli/config.py` — reject a trio write with an empty provider or model.
- `cli/tui/config.py` — one display helper that resolves through the SAME chain the runtime
  uses, and is used by the popup for the values it WRITES.
- `cli/tui/modals.py` — the popup's Reasoning / Model / Provider rows send resolved values.
- `cli/tui/app.py` — a watcher that repaints the chips when `settings.toml`,
  `providers.toml`, or this session's pin changes, plus a notice row when the value this
  session will actually run differs from what the chip showed.
- `storage/session_config.py` — `effective()` completes an empty outo trio on an existing pin.
- Tests in `tests/test_cli_config.py`, `tests/test_session_config.py`,
  `tests/test_tui_modals.py`, `tests/test_tui_app.py`, `tests/test_issue_fixes.py`,
  `tests/test_role_runtime.py`.

OUT:
- No change to the runtime's resolution ORDER (`runtime.py:1652`, `:1662`, `:818` stay).
- No change to the subagent trio's "same as outo" semantics.
- No new CLI command or flag.
- `core/reasoning.py`, `core/modelslist.py`, `storage/settings.py` untouched.

## Constraints

- One editor owns `src/miniouto/cli/tui/app.py`; no second writer on it.
- `Key`, the tail cursor, the settle ladder, and `_CHAT_EXIT_REAP_SECONDS` untouched.
- Do not weaken, skip, or delete an existing test. A test that encodes the OLD behaviour
  (e.g. an empty pin key follows the default) must be REPORTED, not rewritten silently.
- `uvx ruff check src/ tests/` clean (line-length 100, E501 ignored).

## Target files

- `src/miniouto/cli/config.py`
- `src/miniouto/cli/tui/config.py`
- `src/miniouto/cli/tui/modals.py`
- `src/miniouto/cli/tui/app.py`
- `src/miniouto/storage/session_config.py`
- the six test files above

## Ordered steps

1. **Reject an empty trio member** (`cli/config.py:set_cmd`). An empty `--provider` or
   `--model` with `--target` is a refused write. Verify: `uv run pytest tests/test_cli_config.py -q`.
2. **Resolved-value helper** (`cli/tui/config.py`): a new function that, for one session,
   returns what the runtime resolves for outo's provider / model / reasoning AND for the
   subagent trio, using `resolve_runtime_from_settings` + `build_runtime`'s reasoning chain
   (`runtime.reasoning or provider.reasoning_effort`). It must NOT freeze a pin. Verify:
   `uv run pytest tests/test_tui_modals.py -q`.
3. **Popup writes resolved values** (`cli/tui/modals.py`): `_values()` returns the resolved
   trio, so the Reasoning row's `on_close` and the Model row's `_apply` never send `""`.
   Verify: `uv run pytest tests/test_tui_modals.py tests/test_cli_config.py -q`.
4. **Complete an empty outo trio** (`storage/session_config.py:effective`): an existing pin
   whose outo provider/model/reasoning are all empty gets them filled from the injected
   `default` and saved once. Verify: `uv run pytest tests/test_session_config.py
   tests/test_issue_fixes.py tests/test_role_runtime.py -q` — REPORT any failure.
5. **Live chip refresh** (`cli/tui/app.py`): one timer that stats the three files and
   repaints on change; a notice row when the newly resolved value differs from the chip's
   previous value. Verify: `uv run pytest tests/test_tui_app.py -q`.
6. **Full verification.** `uv run pytest -q`, `uvx ruff check src/ tests/`.

## Decisions

- **Resolve, do not duplicate.** The display must call the runtime's own resolution rather
  than re-implement it, or the two drift again.
- **Refuse over repair** for a trio write with an empty member: a half-written trio is the
  defect, so the CLI refuses instead of guessing.
- **Complete only an ALL-empty outo trio**, not a single empty key: a single cleared key is
  the documented "hand it back to the default", and freezing it would change meaning for a
  session that deliberately cleared it.

## Verification commands

- `uv run pytest tests/test_cli_config.py tests/test_session_config.py tests/test_tui_modals.py tests/test_tui_app.py -q`
- `uv run pytest -q`
- `uvx ruff check src/ tests/`

## Definition of done

- [ ] `config set --target outo|subagent` refuses an empty `--provider` or `--model`.
- [ ] The popup never sends an empty provider/model for a session with empty pin keys.
- [ ] An existing pin with an all-empty outo trio is completed at first resolve.
- [ ] The chips repaint when `settings.toml`, `providers.toml`, or the session pin changes,
      with a notice when the value this session runs changed.
- [ ] `uv run pytest -q` green; `uvx ruff check src/ tests/` clean.

## Blocked-stop condition

Stop and report if step 4 breaks an existing test that asserts an empty pin key keeps
following the global default — that is a semantic conflict only the user can settle.

## Working set

- [x] M1 investigation: `dc1cad` (write blast radius), `0a1a1e` (resolution chain), `96bc71` (popup writes)
- [x] M2 reproductions run by the parent (isolated `MINIOUTO_HOME`): empty-provider write wipes
      `settings.toml`; a session with an empty pin model follows another session's model
      change; the chips show `-` while the runtime moves
- [ ] M3 editor implements steps 1–5
- [ ] M4 parent verifies (pytest + ruff + diff read)
