# TUI: user messages must not vanish mid-turn; esc-esc must survive CPU load

## Goal

A user message the TUI has shown must never disappear from the chat log while a turn is
running, and the continuation message a summary hand-off inserts must appear in the TUI as
a user row. Separately, the esc-esc stop gesture must keep working when the machine is under
heavy CPU load.

## Scope (in / out)

IN — `src/miniouto/cli/tui/app.py` only, plus tests in `tests/test_tui_app.py`:

1. `_SessionTail.pump` renders a newly entered turn's `turn.user` (it currently reads only
   `turn.events`), with de-duplication against the row the TUI already mounted optimistically.
2. Every path that clears or rebuilds the chat log refuses to run while a turn is in flight.
3. `_run_chat_child` sets `_busy`, so an alarm-wakeup turn is stoppable and cannot be
   clobbered by a typed prompt.
4. The esc double-press window is measured from the KEY PRESS time, not from the moment the
   starved asyncio loop gets round to running the handler.
5. The hand-off marker is not mounted twice (the session tail already replays the persisted
   `kind="handoff"` event).

OUT — no change to `storage/sessions.py`, `core/chat.py`, `cli/chat.py`, `core/inbox.py`,
`input.py`, or any style/doc. No new CLI surface. The 10 s settle ladder and the
process-group SIGKILL are left exactly as they are.

## Constraints

- One editor owns `app.py`; no second writer on that file.
- Do not break the existing esc tests (`tests/test_tui_app.py:428`, `:449`, `:3104`, `:3728`),
  the hand-off test (`:641`), the tail-cursor tests (`:3099`, `:3340`), or
  `tests/test_alarm_delivery.py`.
- `Key` stays a frozen 3-field dataclass; the press timestamp travels as a separate argument.
- Ruff: `uvx ruff check src/ tests/` must stay clean (line-length 100, `E501` ignored).

## Target files

- `src/miniouto/cli/tui/app.py` (modified)
- `tests/test_tui_app.py` (modified)

## Ordered steps

1. **Tail renders `turn.user`.** Add `self._user_done: set[int]` to `_SessionTail.__init__`;
   in `pump()`, before reading a turn's events, call a new `ChatTUI._mount_turn_user(session,
   turn)` once per turn index. It mounts nothing for an empty `turn.user`, and skips the mount
   when the text equals `self._pending_user_text.get(session)` (consuming that entry).
   New app state: `self._pending_user_text: dict[str, str]`.
   Verify: `uv run pytest tests/test_tui_app.py -q`.
2. **Record the optimistic text.** `_dispatch` sets `_pending_user_text[session] = prompt`
   after `session = self._pinned_session()`; `_deliver_pending_messages` sets it to the joined
   `text` right after `self._post_user(text)`. `_reset_rows` and `_load_session_history` clear
   the entry for the session they rebuild.
   Verify: same command; the two-turn tail test must still show exactly one row per prompt.
3. **Guard the log-clearing paths.** `action_clear_log`, `_new_session`, and the session
   picker's `on_close` (both branches) return early with a `_post_system` notice when
   `self._busy or self._delivery_in_flight`.
   Verify: `uv run pytest tests/test_tui_app.py tests/test_alarm_delivery.py -q`.
4. **`_busy` for wakeup turns.** `_run_chat_child` sets `self._busy = True` at the top (before
   the spawn) so `_dispatch_wakeup` is stoppable and a typed prompt queues instead of
   cancelling the child.
   Verify: same command.
5. **Press-time esc window.** `handle_key(self, key, pressed_at=None)` forwards `pressed_at`
   to `action_escape_pressed(self, pressed_at=None)`, which uses it in place of
   `time.monotonic()` for the double-press comparison (falling back to `time.monotonic()` when
   `None`, so `inject_key` and the tests are unchanged). `_register_terminal_hooks`'s `on_key`
   passes `time.monotonic()` taken on xnano's input thread. The hint deadline keeps using
   handler time.
   Verify: `uv run pytest tests/test_tui_app.py -q`.
6. **No duplicate hand-off marker.** `_add_event_row` sets `self._handoff_marker_seen = True`
   for `event.kind == "handoff"`; `_apply_handoff` mounts its own marker row only when that
   flag is False, then clears it. `_reset_rows` clears it too.
   Verify: `uv run pytest tests/test_tui_app.py -q`.
7. **Tests.** Add to `tests/test_tui_app.py`: (a) a live turn whose `turn.user` was never
   posted by the TUI gets a user row from the tail; (b) a typed prompt is not double-rendered
   by the tail; (c) Ctrl+L / New session / Pick session during a running turn leave the log
   intact and post a notice; (d) esc-esc stops the turn when the two handler runs are seconds
   apart but the press timestamps are close; (e) a hand-off mounts exactly one marker row and
   the continuation text appears as a user row.
   Verify: `uv run pytest -q` and `uvx ruff check src/ tests/`.

## Decisions

- **De-duplicate by exact text against a one-entry pending slot**, not by a positional
  tracker: the tail cursor already prevents re-visiting a turn, and `begin_turn` writes
  exactly the prompt the TUI handed the child, so the match is exact.
- **Guard the log rebuilds rather than persist optimistic rows**, because the rows are
  reconstructible from `turn.user` once step 1 lands; the guard is what stops the
  disappearance, the tail change is what makes the row recoverable.
- **Press-time stamping over a wider window**: a wider window only shrinks the failure, while
  stamping the press makes the gesture correct at any scheduling delay.
- **Left the settle ladder alone**: it already ends in a process-group SIGKILL, so a starved
  child is killed, not ignored.

## Verification commands

- `uv run pytest tests/test_tui_app.py tests/test_alarm_delivery.py -q`
- `uv run pytest -q`
- `uvx ruff check src/ tests/`

## Definition of done

- [ ] `_SessionTail.pump` renders `turn.user` for a turn it enters, exactly once.
- [ ] No log rebuild happens while `_busy` or `_delivery_in_flight`.
- [ ] A wakeup turn is stoppable with esc-esc.
- [ ] Two esc presses close in PRESS time stop the turn even when the handlers run far apart.
- [ ] One hand-off marker row, and the continuation text visible as a user row.
- [ ] `uv run pytest -q` green; `uvx ruff check src/ tests/` clean.

## Blocked-stop condition

Stop and report if the tail cannot distinguish a turn it already rendered from a new one
(i.e. the cursor semantics turn out not to prevent re-visits), or if setting `_busy` in
`_run_chat_child` breaks a delivery test that depends on the wakeup leaving it False.

## Working set

- [x] M1 investigation: `df755a` (row removal paths), `2a1397` (hand-off display), `ba95d2` (esc-esc)
- [x] M2 plan written
- [x] M3 editor implements steps 1–7 (run e64b8e) — verified: 294 passed on the TUI/handoff/delivery suites, full suite 2353 passed, ruff clean
- [x] M4 parent verified round 1 (targeted suites + full suite + ruff + diff read)
- [x] M5 reviewer (run 9635ef) — request changes: 5 edge-case defects
- [x] M6 editor applied the 5 review fixes (run e73207)
- [x] M7 parent verified round 2 — targeted suites 298 passed, full suite 2357 passed / 6 skipped, ruff clean, diff read

**Complete and verified.** Plan kept for the record; delete with one explicit path if it is no longer wanted.
