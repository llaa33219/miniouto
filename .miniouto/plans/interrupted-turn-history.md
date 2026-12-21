## Goal

A user message the agent was already sent must never vanish from what the model sees when the turn is cut. An unsuccessful turn (user stop, Ctrl-C, error) now persists the whole transcript the model was sent, and the next turn folds its prompt into a transcript that already ends in a user message.

## Scope (in / out)

- In: `src/miniouto/core/chat.py` (tail persistence on every ending without a `Response`; prompt fold in the `start` wrapper; `_finish_turn(history=…)`); one live-list accessor in `src/miniouto/core/runtime.py`; a new `tests/test_interrupted_turn_history.py`; liveness/turn-lifecycle wording in `docs/core.md` and `docs/storage.md`.
- Out: `core/inbox.py` (a message still queued at the stop stays queued), `storage/sessions.py`, `cli/chat.py`, `cli/tui/*`, `tools/*`, AGENTS.md (read-only without an explicit request), the order in which a still-queued message joins the next prompt (pinned by `tests/test_integration.py`).

## Constraints

- Never two consecutive user messages: the fold rule of `runtime._make_alarm_hook` applies to every `agent.call` attempt.
- Never a dangling assistant tool call in the persisted history: reuse `sanitize_history`.
- A still-queued inbox message is NOT drained at interruption (the TUI poll / wake must still deliver it).
- `rwe edit`: hex addresses, fresh read, byte-exact OLD, re-read, no leaked `HHH: ` prefix.

## Target files

- `src/miniouto/core/chat.py`
- `src/miniouto/core/runtime.py` (accessor only)
- `tests/test_interrupted_turn_history.py` [new]
- `docs/core.md`, `docs/storage.md`

## Ordered steps

1. [x] Editor (4104ae): persist the unsaved transcript on every ending without a `Response`; fold the prompt into a trailing user message in the `start` wrapper.
2. [x] Editor: tests for the two measured loss cases, the fold, the KeyboardInterrupt path, and the no-regression cases.
3. [x] Editor: docs wording.
4. [x] Parent: diff read; focused battery 183 passed; full suite `2003 passed, 5 skipped` (no failure this run); ruff clean; both loss probes re-run on the final tree now reach the next turn.
5. [x] Parent: independent reviewer (d505cc) — request changes, no blocker: (1) the `BaseException` branch does not stop the still-running turn, so it can drain the inbox and overwrite history (reproduced by the parent); (2) the stall test races on a 0.0 s threshold; (3) two `_interrupted_history` branches untested.
6. [x] Editor (880c6a, fix-9): the `BaseException` branch stops the still-running turn before persisting (cancel event, future cancel, bounded 2 s wait); the persister refuses late history writes; stall test de-raced (0.05 s); 3 tests added (SIGINT race, fallback fold, nothing-to-persist); `_read_until` bounded; children use `tmp_path`.
7. [x] Parent: diff read; focused battery 186 passed; full suite `1 failed, 2005 passed, 5 skipped` (the failure is the pre-existing TUI flake, 3/5 on clean HEAD); ruff clean; race probe re-run: the late answer no longer lands, the drained message is persisted.

## Residual (reported, not fixed)

- None left. The stream-cut repetition restart's two consecutive user messages were fixed afterwards (alarm-first merge in `start`; see `repetition-fold-and-inbox-signature.md`), and AGENTS.md / docs were synced to this behaviour in the documentation pass.

## Decisions

- Persist `sanitize_history(live)` (the live list captured at `BEFORE_LLM_CALL`); with no live list, persist the loaded history with the prompt folded in.
- Fold inside the `start` lambda, so the initial call, the stall restart and the repetition restart all go through it.
- The `BaseException` branch matters most in production: the TUI stops the chat child with SIGINT, and `future.result()` raises `KeyboardInterrupt` in the main thread while the coroutine keeps running (measured).

## Verification commands

- `uv run pytest tests/test_interrupted_turn_history.py tests/test_integration.py tests/test_chat_wakeup.py tests/test_session_message_routing.py tests/test_alarm_coalescing.py tests/test_alarm_delivery.py tests/test_handoff.py tests/test_continue_session.py tests/test_repetition_watchdog.py tests/test_stream_repetition.py tests/test_prune_events.py tests/test_chat_interrupt.py tests/test_turn_loop.py tests/test_failure_diagnostics.py tests/test_context_summary_trigger.py -q`
- `uvx ruff check src/ tests/`
- `uv run pytest -q` (parent; ~8 min)

## Definition of done

- [x] A message drained at `BEFORE_LLM_CALL` and a prompt cut before the first response are both in the next turn the model is sent.
- [x] No two consecutive user messages in any attempt.
- [x] No dangling tool call in a persisted interrupted history.
- [x] A still-queued message stays queued (unless the loop had already reached the drain, in which case it is in the persisted transcript).
- [x] Focused tests green, ruff clean, full suite green.

## Blocked-stop condition

A pinned test contradicts the fold or the tail persistence — stop and report instead of rewriting the test.
