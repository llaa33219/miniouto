## Goal

Two fixes: (1) a stream-cut repetition restart must not send two consecutive user messages; (2) the TUI inbox cache must never pair a stale listing with a fresh signature, which re-delivers an already-drained message forever (the cause of `tests/test_tui_app.py::test_a_mid_turn_message_is_painted_once_after_delivery`).

## Scope (in / out)

- In: `src/miniouto/core/chat.py` (`start` in `_run_with_watchdog`), `src/miniouto/cli/tui/app.py` (`_inbox_signature`, `_pending_inbox`, `_refresh_inbox`), one new test in `tests/test_interrupted_turn_history.py`, one new test in `tests/test_tui_app.py`.
- Out: the three pinned alarm-shape assertions (they must keep passing unchanged), `core/runtime.py`, `core/inbox.py`, `storage/*`, `cli/chat.py`, AGENTS.md (read-only without an explicit request).

## Constraints

- The repetition alarm keeps `inbox.ALARM_HEADER` as the FIRST line of its user message.
- Never two consecutive user messages in any attempt.
- The cached inbox listing must always describe exactly the files its signature names.
- `rwe edit`: hex addresses, fresh read, byte-exact OLD, re-read, no leaked `HHH: ` prefix.

## Target files

- S1: `src/miniouto/core/chat.py`; `tests/test_interrupted_turn_history.py`
- S2: `src/miniouto/cli/tui/app.py`; `tests/test_tui_app.py`

## Ordered steps

1. [x] S1 (ff3f02) — alarm-first merge in `start`; stream-cut test added. The merge exposed one scripted model keyed on a message COUNT (`test_continue_session.py`); rekeyed to `request.index` (f150e0), assertions untouched.
2. [x] S2 (24ae30) — names-based `_inbox_signature`, `_refresh_inbox` stores a signature derived from the listing; regression test added.
3. [x] Parent: both diffs read; full suite `2008 passed, 5 skipped` (no failure); ruff clean; the previously flaky test 20/20; the forced stale-cache probe no longer re-delivers; the stream-cut restart is `[system, user]`.

## Decisions

- Alarm-first merge: it removes the consecutive pair AND keeps the header contract, so no pinned test changes. The other two merge sites (`runtime._make_alarm_hook`, `supervised_run`'s no-history fallback) put the alarm last; left alone and reported.
- Names, not timestamps: `(mtime_ns, size)` is not exact (tmpfs leaves mtime unchanged within a tick; a fixed directory size on btrfs/ext4 hides entries entirely). Sorted `*.json` names are exact and still cost no subprocess.

## Verification commands

- `uv run pytest tests/test_interrupted_turn_history.py tests/test_stream_repetition.py tests/test_integration.py tests/test_repetition_watchdog.py tests/test_alarm_coalescing.py tests/test_chat_wakeup.py tests/test_session_message_routing.py tests/test_context_summary_trigger.py tests/test_continue_session.py tests/test_handoff.py tests/test_prune_events.py tests/test_turn_loop.py tests/test_supervisor_cleanup.py tests/test_failure_diagnostics.py -q`
- `uv run pytest tests/test_tui_app.py tests/test_alarm_delivery.py tests/test_auto_wake.py tests/test_tui_mint_seed.py tests/test_tui_navigation.py tests/test_session_message_routing.py -q`
- `uvx ruff check src/ tests/`
- `uv run pytest -q` (parent)

## Definition of done

- [x] A stream-cut repetition restart sends one user message whose first line is the alarm header.
- [x] The inbox cache cannot hold a stale listing; the previously flaky test passes 20/20.
- [x] Focused batteries green, ruff clean, full suite `2008 passed, 5 skipped`.

## Blocked-stop condition

A pinned alarm-shape assertion contradicts the alarm-first merge — stop and report instead of rewriting the test.
