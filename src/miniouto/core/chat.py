"""Chat runner: prepare runtime, run a single prompt, persist history."""

from __future__ import annotations

import asyncio
import atexit
import concurrent.futures
import re
import signal
import threading
import time
import traceback
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import coreouto as co
from rich.console import Console
from rich.text import Text

from ..storage import sessions as session_store
from ..storage.paths import LOG_DIR
from ..storage.sessions import STATUS_DONE, STATUS_INTERRUPTED
from . import inbox, providers, repetition, summary
from .context import CONTEXT_SUMMARY_TRIGGER_PCT, SUMMARY_SOURCE, get_max_output_tokens
from .error_rules import default_error_handling
from .events import STREAM_TEXT, STREAM_THINKING, EventSink, LoopEvent, NullSink, StreamKind
from .runtime import (
    WATCHDOG_MAX_WAKEUPS,
    ChatOverrides,
    LoopCancelledError,
    LoopRepeatedError,
    build_runtime,
    live_messages,
    resolve_runtime_from_settings,
    sanitize_history,
    supervised_run,
)

# Failure diagnostics go to a per-session file under `paths.LOG_DIR` ALWAYS,
# and to stderr as well unless `ChatOptions.quiet_diagnostics` is set. The
# TUI sets that flag because it owns the terminal's alternate screen: writing
# a traceback to stderr there overwrites the frame the TUI is composing (the
# in-TUI "[error: …]" row is the user-facing surface). A CLI run leaves the
# flag False, so its stderr debugging output is unchanged.
_fail_console = Console(stderr=True, soft_wrap=False, highlight=False)

# Per-turn diagnostics: the last tool call observed (if any). When the
# turn raises out of the supervised loop, we record these so the user can see
# which tool was the proximate cause — most "'NoneType' object is not
# iterable" / "list index out of range" / "tool not found" errors fire
# on the *next* operation after a malformed tool call, and without this
# trail the traceback alone often points into coreouto internals with
# no clue about the offending input. `_dump_failure_diagnostics` is the only
# reader, and it writes them to the failure log (and to stderr, CLI only).
_tool_trace: list[dict[str, Any]] = []
_tool_trace_lock = threading.Lock()


# Persistent turn loop. A turn's async work (the agent and its httpx/AsyncOpenAI
# connection pools) must not run on a loop that is closed when the turn ends.
# asyncio.run() creates AND closes a fresh loop per call; the provider's httpx
# pool outlives that close (keep-alive connections, GC cleanup), so the NEXT
# turn (a new loop) trips "Event loop is closed" deep in httpcore's connection
# pool and the traceback paints over the TUI. One long-lived loop on a dedicated
# daemon thread, reused for every turn, keeps clients on a live loop. run_chat
# stays synchronous (invariant 10): it submits the coroutine with
# run_coroutine_threadsafe and blocks on the result. The CLI one-shot path is
# unchanged in behaviour (the loop simply lives until process exit).
_turn_loop: asyncio.AbstractEventLoop | None = None
_turn_loop_lock = threading.Lock()


def _get_turn_loop() -> asyncio.AbstractEventLoop:
    """The process-wide turn loop, started once on a daemon thread."""

    global _turn_loop
    with _turn_loop_lock:
        if _turn_loop is None or _turn_loop.is_closed():
            loop = asyncio.new_event_loop()
            thread = threading.Thread(
                target=loop.run_forever, name="miniouto-turn-loop", daemon=True
            )
            thread.start()
            _turn_loop = loop
        return _turn_loop


def _run_turn_coro(coro: Any, *, on_future: Callable[[Any], None] | None = None) -> Any:
    """Run a turn coroutine on the persistent loop and block for its result.

    Replaces asyncio.run(coro): same synchronous contract, but the loop is
    never closed, so async clients created during the turn stay valid for the
    next one. Exceptions propagate to the caller exactly as asyncio.run did.

    `on_future`, when given, receives the concurrent.futures.Future the
    coroutine runs under, right after it is submitted — so a caller whose
    wait is interrupted by a BaseException (a SIGINT lands in THIS thread,
    not in the coroutine) can still reach the still-running turn and stop
    it. Without it the call behaves exactly as before.
    """

    loop = _get_turn_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    if on_future is not None:
        on_future(future)
    return future.result()


def shutdown_turn_loop(timeout: float = 2.0) -> None:
    """Cancel and drain every task on the persistent turn loop, then stop it.

    The turn loop lives on a daemon thread for the whole process so async
    clients survive between turns. At exit its pending tasks (the repetition
    supervisor's ``Event.wait()`` waiter, an in-flight provider call) would be
    garbage-collected still pending, and asyncio prints "Task was destroyed
    but it is pending!" to stderr — over the shell the TUI just restored.
    Cancelling and awaiting them here drives each to completion first, so the
    process exits quiet. Bounded by ``timeout`` so a wedged call cannot hang
    the exit; never raises.
    """

    global _turn_loop
    with _turn_loop_lock:
        loop, _turn_loop = _turn_loop, None
    if loop is None or loop.is_closed():
        return

    async def _drain() -> None:
        tasks = [t for t in asyncio.all_tasks(loop) if t is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    try:
        future = asyncio.run_coroutine_threadsafe(_drain(), loop)
        future.result(timeout=timeout)
    except Exception:
        pass
    finally:
        loop.call_soon_threadsafe(loop.stop)


# Every entry point (TUI, one-shot chat, delegated run) shares this loop; drain
# it at process exit so no pending task is GC'd with a "Task was destroyed"
# warning over the user's terminal. Idempotent: the TUI also calls it explicitly.
atexit.register(shutdown_turn_loop)


@dataclass
class ChatOptions:
    prompt: str
    session: str | None = None
    provider: str | None = None
    model: str | None = None
    style: str | None = None
    # Role mode: run AS one of the style's named subagent specs (spawn only).
    role: str | None = None
    subagent_provider: str | None = None
    subagent_model: str | None = None
    max_tokens: int | None = None
    temperature: float | None = None
    reasoning: str | None = None
    continue_session: bool = False
    # Cooperative cancellation: once set, the loop raises LoopCancelledError
    # at the next hook boundary (before the next LLM call / tool execution).
    cancel_event: threading.Event | None = None
    # Failure diagnostics (the error line, the last tool calls, the traceback)
    # always go to a per-session file under `paths.LOG_DIR`. They ALSO go to
    # stderr unless this is set, because a TUI owns the terminal's alternate
    # screen and a stray stderr write would overwrite the frame it composes.
    # The TUI sets this True; the CLI leaves it False.
    quiet_diagnostics: bool = False


# The one actor a process supervises. Delegation is cross-process now, so
# there is no per-invocation identity to attribute hooks to; a spawned run's
# own process owns its own "outo".
_OUTO = ("outo", None)


def _actor_label() -> tuple[str, str | None]:
    """Return (actor_label, subagent_id) — always `("outo", None)` now."""

    return _OUTO


class _StopOnHandoff(threading.Event):
    """The turn's cancel event, also set when the turn hands off to a new session.

    `runtime.build_runtime` registers its cancel guard only when it is handed
    an event at all, so one is always passed: `is_set()` ORs the caller's
    event (the TUI's ESC ESC) with this class's own hand-off flag. An unset
    flag is a no-op for the guard, for `supervised_run`'s poll and for the
    Bash cancel poll, so a turn that never hands off behaves exactly as
    before.

    The hand-off must end the loop rather than let the model burn the rest
    of its context on work the new session is about to redo — but a
    hand-off is not a failure or a user stop, so it travels the ordinary
    cancel path (`LoopCancelledError`) and is re-classified at the call
    site into a clean, "done" turn.
    """

    def __init__(self, caller: threading.Event | None) -> None:
        super().__init__()
        self._caller = caller
        self._handoff = False

    def handoff(self) -> None:
        self._handoff = True

    def is_set(self) -> bool:
        return (
            self._handoff
            or super().is_set()
            or (self._caller is not None and self._caller.is_set())
        )


def _note_repetition_text(actor_key: str, text: str) -> None:
    """Feed model text to the phrase detector; the verdict stays sticky.

    Enforcement belongs to `runtime.supervised_run`, which polls the verdict
    and resumes the attempt with the alarm.
    """

    repetition.note_text(actor_key, text)


class _RecordingSink:
    """Wrap an EventSink, capturing every LoopEvent for the session turn."""

    def __init__(self, inner: EventSink) -> None:
        self._inner = inner
        self.events: list[dict[str, Any]] = []
        # Set by run_chat once the session name is known: called with each
        # recorded event so the persister can flush it to disk.
        self.on_event: Any = None
        # Set by run_chat to the persister's re-persist hook, called after
        # `remove_events` rewrote `self.events`.
        self.on_prune: Any = None

    def begin_working(self) -> None:
        self._inner.begin_working()

    def update_activity(self, text: str) -> None:
        self._inner.update_activity(text)

    def end_working(self) -> None:
        self._inner.end_working()

    def emit_loop_event(self, event: LoopEvent) -> None:
        self.events.append(event.to_dict())
        if self.on_event is not None:
            self.on_event(event)
        self._inner.emit_loop_event(event)

    def emit_final_answer(self, content: str, session_name: str) -> None:
        self._inner.emit_final_answer(content, session_name)

    def emit_stream_delta(self, kind: str, text: str) -> None:
        """Forward a live delta for display, never for the session file.

        A delta is a fragment of a message the model is still writing; the
        whole message is recorded once, when it completes (as a `thinking`
        or `response` loop event, or as the turn's final answer). Recording
        fragments too would duplicate every streamed message in the session
        JSON and make replay render it twice — so the persister is
        deliberately bypassed here.
        """

        self._inner.emit_stream_delta(kind, text)

    def remove_events(self, msg_refs: list[str]) -> None:
        """Drop the record of messages the agent loop removed.

        The PRUNING ENTRY POINT for display/file/perceived consistency:
        a 400/422 history repair that cuts a poisoned tool-call turn, or
        a stall/restart sanitization that truncates a dangling tail, both
        remove messages from the live conversation. Whatever those
        messages produced (the `thinking`, `response`, `context`, `tool`
        and `tool_result` events stamped with their `msg_ref`) must
        disappear here, or the TUI and the session file keep showing a
        turn the model no longer has.

        THREE CONTRACT POINTS:

        - `self.events` is pruned IN PLACE (slice assignment, never
          rebinding): `_TurnPersister` holds this exact list object and
          `finish_turn(events=sink.events)` writes it.
        - The wrapped sink is always notified, so the TUI drops its rows
          and the console prints its note even when the in-memory list
          held no matching event.
        - THE SUMMARIZER IS EXCLUDED, deliberately. It compacts history
          wholesale (`messages.clear(); messages.extend(...)`) when the
          context window demands it, but the display transcript is the
          human record of what happened while history is only the
          model-context layer — compaction must never erase rows. Only
          the two removal sources above call this.

        `msg_refs` are `str(id(message))`, i.e. process-local: pruning is
        a live-turn repair, and a session reloaded in a later process
        keeps the events it already recorded.
        """

        if not msg_refs:
            return
        refs = set(msg_refs)
        kept = [e for e in self.events if e.get("msg_ref") not in refs]
        if len(kept) != len(self.events):
            self.events[:] = kept
        # The persister is notified UNCONDITIONALLY: a repair can cut a
        # message from an EARLIER turn of a resumed session, whose events
        # exist only in the file — this turn may hold nothing matching
        # while the file still does.
        if self.on_prune is not None:
            self.on_prune(list(refs))
        self._inner.remove_events(msg_refs)


class _TurnPersister:
    """Incrementally persist the in-flight turn so a force-kill loses nothing.

    `run_chat` used to write the session only after the loop returned, so
    a SIGKILL / terminal close / hard crash mid-turn erased the whole turn
    — reopening the session showed the *previous* turn's answer as the
    last thing that happened. Instead we:

    - append the turn as `status="running"` before the loop starts;
    - rewrite its events as they stream in (throttled for high-frequency,
      low-value `thinking`/`context` events; structural events flush
      immediately);
    - snapshot the sanitized live history at every outo iteration
      (`persist_history`), so a resumed session continues from real
      mid-turn progress instead of rolling back to the previous turn.

    Combined with the atomic session save, the worst case on SIGKILL is a
    missing sub-second thinking line. Every method swallows its own
    errors — persistence must never break or mask the agent loop.
    """

    _THROTTLED_KINDS = ("thinking", "context")
    _MIN_INTERVAL_SECONDS = 0.5

    def __init__(self, session_name: str) -> None:
        self._session = session_name
        self._events: list[dict[str, Any]] = []
        self._last_write = 0.0
        self._closed = False

    def begin(self, prompt: str) -> None:
        with suppress(Exception):
            session_store.begin_turn(self._session, prompt)

    def on_event(self, event: LoopEvent) -> None:
        with suppress(Exception):
            now = time.monotonic()
            throttled = event.kind in self._THROTTLED_KINDS
            if throttled and now - self._last_write < self._MIN_INTERVAL_SECONDS:
                return
            self._last_write = now
            session_store.update_turn_events(self._session, self._events)

    def track(self, events: list[dict[str, Any]]) -> None:
        self._events = events

    def on_prune(self, msg_refs: list[str]) -> None:
        """Re-persist after a removal rewrote the tracked event list.

        `prune_turn_events` (not `update_turn_events`) because a repair
        can cut a message from an EARLIER turn of a resumed session,
        whose events are only in the file. The running turn is covered
        too — pruning on disk can only remove MORE than the in-memory
        list already dropped, never less, and the next incremental flush
        rewrites it in full anyway.
        """

        with suppress(Exception):
            session_store.prune_turn_events(self._session, msg_refs)

    def close(self) -> None:
        """End this turn's history writes: `persist_history` is a no-op afterwards.

        Called once the turn has ended WITHOUT a `Response` and its transcript
        has been persisted by `_finish_turn`. The loop may still be winding
        down on the turn thread (a hook firing in the last moment, or one
        that was mid-flight when a BaseException pulled the caller out), and
        its `ON_ITERATION` snapshot would otherwise overwrite the transcript
        that was just written — a stale view of a turn that is over.
        `on_event` needs no gate: `update_turn_events` writes nothing once no
        turn is `running`. Idempotent; never raises.
        """

        self._closed = True

    def persist_history(self, messages: Any) -> None:
        if self._closed:
            return
        with suppress(Exception):
            clean = sanitize_history(messages)
            if not clean:
                return
            session_store.update_history(
                self._session, [_dump_message(m) for m in clean]
            )


def run_chat(opts: ChatOptions, sink: EventSink | None = None) -> str:
    """Build the runtime, run a single turn, return the final reply.

    `sink` receives every internal-loop event (tool calls, intermediate
    model text) and the final answer. Pass `None` (or omit) for a
    `NullSink` that swallows everything — useful for tests.
    """

    # A process launched as a background job (`chat ... &` without job
    # control, `nohup`, a launcher with SIGINT ignored) inherits SIGINT set to
    # SIG_IGN across exec — Python never overrides an inherited SIG_IGN. Then
    # the TUI's ESC-ESC SIGINT (and Ctrl-C in a non-interactive shell) is
    # dropped by the kernel: the child never interrupts and stays `busy`.
    # Claim default_int_handler while this process is on the main thread so
    # SIGINT always raises KeyboardInterrupt; restored on the way out. (A
    # non-main caller — e.g. a TUI worker thread — cannot set signal handlers
    # and leaves the disposition alone.)
    sigint_reset = False
    if (
        threading.current_thread() is threading.main_thread()
        and signal.getsignal(signal.SIGINT) is signal.SIG_IGN
    ):
        signal.signal(signal.SIGINT, signal.default_int_handler)
        sigint_reset = True
    raw_sink = sink if sink is not None else NullSink()
    sink = _RecordingSink(raw_sink)

    try:
        try:
            return _run_chat_prepared(opts, sink)
        except Exception:
            # Hooks are global and close over THIS turn's sink and persister.
            # A send that dies while resolving the runtime (provider deleted
            # mid-session, a malformed style) would otherwise leave the
            # previous turn's hooks registered against the new process state.
            providers.clear_coreouto_state()
            raise
    finally:
        if sigint_reset:
            signal.signal(signal.SIGINT, signal.SIG_IGN)


def _run_chat_prepared(opts: ChatOptions, sink: _RecordingSink) -> str:
    runtime = resolve_runtime_from_settings(
        ChatOverrides(
            session=opts.session,
            provider=opts.provider,
            model=opts.model,
            style=opts.style,
            role=opts.role,
            subagent_provider=opts.subagent_provider,
            subagent_model=opts.subagent_model,
        )
    )
    provider_config: dict[str, Any] = {}
    if opts.max_tokens is not None:
        provider_config["max_tokens"] = opts.max_tokens
    else:
        # Default to the model's real cap so the LLM can emit multi-KB
        # tool calls (e.g. heredoc file writes) without hitting
        # Anthropic's 1024 hard default
        # and silently truncating the file content mid-line.
        provider_config["max_tokens"] = get_max_output_tokens(
            runtime.model, runtime.provider_name
        )
    if opts.temperature is not None:
        provider_config["temperature"] = opts.temperature

    session_name = opts.session or runtime.session
    core_msgs = _load_coreouto_history(session_name, opts.continue_session)

    persister = _TurnPersister(session_name)
    persister.track(sink.events)
    persister.begin(opts.prompt)
    sink.on_event = persister.on_event
    sink.on_prune = persister.on_prune

    # Shared per-actor buffers stashing intermediate response text from
    # AFTER_LLM_CALL and reasoning text from ON_THINKING until
    # ON_ITERATION flushes them — this is what keeps thinking rows above
    # the model text they belong to, and the first point where the
    # turn's assistant message exists to stamp a `msg_ref` from.
    pending_responses: dict[str, tuple[str, str, str | None]] = {}
    pending_thinking: dict[str, tuple[str, str, str | None]] = {}
    # Per-actor `str(id(assistant_message))` of the current iteration,
    # published by the iteration dispatcher and read by the tool
    # dispatchers. Keyed like the stashes: "" for outo, a subagent id
    # inside a subagent invocation.
    turn_refs: dict[str, str] = {}
    # Verbatim text of the message each actor is streaming right now. The
    # completed message's own event owns that text; these partials exist
    # only so a force-stop can record a message the cut never let finish.
    stream_partials = _PartialStreams()

    on_tool_call = _make_tool_call_dispatcher(sink, turn_refs)

    stop = _StopOnHandoff(opts.cancel_event)
    on_tool_result = _make_tool_result_dispatcher(sink, turn_refs, on_handoff=stop.handoff)

    base_on_iteration = _make_iteration_dispatcher(
        sink, pending_responses, pending_thinking, turn_refs, stream_partials
    )

    def on_iteration(*, iteration: int, messages: Any, response: Any) -> None:
        base_on_iteration(iteration=iteration, messages=messages, response=response)
        persister.persist_history(messages)

    def on_history_repair(messages: Any) -> None:
        # The 400/422 repair hook mutates the live list in place; without
        # this bridge the fix would be in-memory only and the NEXT turn
        # would reload the same poisoned history from disk (and 400 again).
        persister.persist_history(messages)

    def on_messages_removed(msg_refs: list[str]) -> None:
        # The repair also REMOVED messages; drop their events so the
        # record matches what the model still has.
        sink.remove_events(msg_refs)

    agent = build_runtime(
        runtime,
        provider_config=provider_config,
        on_tool_call=on_tool_call,
        on_response=_make_response_dispatcher(sink, pending_responses),
        on_thinking=_make_thinking_dispatcher(pending_thinking),
        on_stream_text=_make_stream_dispatcher(sink, STREAM_TEXT, stream_partials),
        on_stream_thinking=_make_stream_dispatcher(sink, STREAM_THINKING, stream_partials),
        on_iteration=on_iteration,
        on_provider_error=_make_provider_error_dispatcher(sink),
        on_history_repair=on_history_repair,
        on_messages_removed=on_messages_removed,
        on_inbox_messages=_make_alarm_dispatcher(sink),
        on_tool_result=on_tool_result,
        reasoning=opts.reasoning,
        cancel_event=stop,
    )

    with _tool_trace_lock:
        _tool_trace.clear()

    sink.begin_working()
    try:
        try:
            turn_future: concurrent.futures.Future[Any] | None = None

            def capture_future(future: concurrent.futures.Future[Any]) -> None:
                nonlocal turn_future
                turn_future = future

            response = _run_turn_coro(
                _run_with_watchdog(
                    agent, opts.prompt, core_msgs,
                    sink=sink, cancel_event=stop,
                    on_removed=sink.remove_events,
                    partials=stream_partials,
                ),
                on_future=capture_future,
            )
        except LoopCancelledError:
            handed_off = summary.pending_handoff()
            if handed_off is not None:
                # The `continue_session` tool stopped the loop on purpose.
                # That is a completed turn, not a cancelled one: the hand-off
                # stays PENDING for the entry layer (which performs the session
                # transition) and the incrementally persisted history is kept.
                final = (
                    f"Summary documents left in {handed_off.summary_dir}; "
                    f"work handed off to new session '{handed_off.new_session}'."
                )
                _finish_turn(
                    session_name, None, opts, sink,
                    status=STATUS_DONE, assistant=final,
                )
                sink.emit_final_answer(final, session_name)
                return final
            # User force-stopped the loop — a clean cancel, not a failure:
            # persist the transcript the model was sent (not just the last
            # ON_ITERATION snapshot) but skip the failure diagnostics dump.
            sink.end_working()
            _finish_turn(
                session_name, None, opts, sink,
                status=STATUS_INTERRUPTED,
                history=_interrupted_history(opts.prompt, core_msgs),
            )
            persister.close()
            raise
        except LoopRepeatedError as exc:
            # The model kept repeating itself through every restart. Same
            # treatment as any other failed turn, but the recorded reason is
            # a repetition stop, not a user stop.
            sink.end_working()
            sink.events.append(
                LoopEvent(
                    actor="miniouto", kind="error",
                    text=f"repetition-stop: {type(exc).__name__}: {exc}",
                ).to_dict()
            )
            _finish_turn(
                session_name, None, opts, sink,
                status=STATUS_INTERRUPTED,
                history=_interrupted_history(opts.prompt, core_msgs),
            )
            persister.close()
            _dump_failure_diagnostics(exc, session_name, quiet=opts.quiet_diagnostics)
            raise
        except Exception as exc:
            sink.end_working()
            # Record-only (not emitted live — the caller renders its own
            # error line) so a session reload shows why the turn ended.
            sink.events.append(
                LoopEvent(
                    actor="miniouto", kind="error",
                    text=f"{type(exc).__name__}: {exc}",
                ).to_dict()
            )
            _finish_turn(
                session_name, None, opts, sink,
                status=STATUS_INTERRUPTED,
                history=_interrupted_history(opts.prompt, core_msgs),
            )
            persister.close()
            _dump_failure_diagnostics(exc, session_name, quiet=opts.quiet_diagnostics)
            raise
        except BaseException:
            # KeyboardInterrupt is the production case (a sibling of Exception,
            # not one): the TUI stops its chat child with SIGINT, and
            # `future.result()` of run_coroutine_threadsafe raises it in THIS
            # thread at once while the coroutine keeps running on the turn
            # loop. asyncio.CancelledError and SystemExit land here too.
            # Without this branch the interrupt bypasses every handler above —
            # the turn stayed "running" on disk and the transcript the model
            # was already sent was lost. Stamping `interrupted` and persisting
            # is right for each of them (no error event, no diagnostics: a
            # Ctrl-C is a stop, not a failure), then it propagates.
            #
            # But the turn is STILL RUNNING, and a loop that outlives its
            # caller can drain the inbox and overwrite the history written
            # here — so stop it FIRST, before anything is persisted: set the
            # cancel event (the hook-boundary guard ends it at the next
            # hook), cancel the future, and wait a bounded 2 s for it to
            # settle (the TUI waits 10 s after SIGINT before it kills). A
            # future that is already done, or one that does not settle in
            # time, must not raise or hang here: proceed to persist and
            # re-raise regardless. `persister.close()` below is the second
            # gate — a hook that still fires after this cannot rewrite the
            # history that was just persisted.
            stop.set()
            if turn_future is not None and not turn_future.done():
                turn_future.cancel()
                concurrent.futures.wait([turn_future], timeout=2.0)
            sink.end_working()
            _finish_turn(
                session_name, None, opts, sink,
                status=STATUS_INTERRUPTED,
                history=_interrupted_history(opts.prompt, core_msgs),
            )
            persister.close()
            raise
    finally:
        sink.end_working()

    _raise_on_terminated(session_name, response, opts, sink, core_msgs, persister)

    final = response.content
    _finish_turn(session_name, response, opts, sink, status=STATUS_DONE, assistant=final)
    sink.emit_final_answer(final, session_name)
    return final


def _fold_prompt(history: list[co.Message] | None, prompt: str) -> list[co.Message]:
    """A copy of `history` carrying `prompt` as its trailing user turn.

    The rule `runtime._make_alarm_hook` applies when it delivers a queued
    message: if the transcript already ends in a user message the text is
    FOLDED into it (joined with a blank line) rather than appended, because
    providers reject two consecutive user messages. Never mutates the input
    list or its messages — a resumed attempt gets a fresh list every time.
    """

    if not history:
        return [co.Message(role="user", content=prompt)]
    out = list(history)
    last = out[-1]
    if last.role == "user" and isinstance(last.content, str):
        out[-1] = last.model_copy(update={"content": f"{last.content}\n\n{prompt}"})
    else:
        out.append(co.Message(role="user", content=prompt))
    return out


def _interrupted_history(
    prompt: str, history: list[co.Message] | None
) -> list[dict[str, Any]] | None:
    """The transcript the model was sent, for a turn that ended without a `Response`.

    The `ON_ITERATION` snapshot predates everything appended after the last
    completed iteration: a message the BEFORE_LLM_CALL inbox hook drained
    (and unlinked — there is no re-delivery), and the turn's own prompt when
    no iteration ever completed. Persisting only that snapshot loses them, so
    an interrupted or failed turn writes what the model was actually handed:
    the live list coreouto was working on (`runtime.live_messages`, captured
    at BEFORE_LLM_CALL), sanitized so no dangling assistant tool call is left
    for the provider to reject on the next turn. With no live list the loop
    never reached an LLM call, so the prompt is folded into the loaded history
    instead — what the model would have been sent. None when there is nothing
    to persist.
    """

    live = live_messages("outo")
    if live is None:
        live = _fold_prompt(history, prompt)
    clean = sanitize_history(live)
    if not clean:
        return None
    return [_dump_message(m) for m in clean]


def _finish_turn(
    session_name: str,
    response: Any,
    opts: ChatOptions,
    sink: _RecordingSink,
    *,
    status: str,
    assistant: str = "",
    history: list[dict[str, Any]] | None = None,
) -> None:
    """Stamp the running turn finished and rewrite restorable history.

    History = `Response.messages` minus system messages (coreouto always
    prepends a fresh system prompt on the next call, so persisting it
    would duplicate it every turn — see coreouto examples/21). On a failed
    or cancelled turn (response=None) the caller hands over the transcript
    the model was last sent as `history` (`_interrupted_history`), so the
    record keeps what the model already saw instead of the last ON_ITERATION
    snapshot; `None` keeps the on-disk history as-is.
    """

    try:
        if response is not None:
            history = [
                _dump_message(m) for m in response.messages if m.role != "system"
            ]
        session_store.finish_turn(
            session_name,
            prompt=opts.prompt,
            assistant=assistant,
            status=status,
            events=sink.events,
            history=history,
        )
    except Exception:
        pass  # persistence must never mask the turn's real outcome


# The `terminate` rules that mean "the conversation no longer fits the window".
# Derived from `error_rules` itself rather than restated here, so the set can
# never drift from the rules coreouto actually matches. The discriminator is
# the rule's `content_contains` — the provider error text it keys on, a machine
# field (`context_length_exceeded` for openai, `context` for anthropic) — never
# the human-readable message, which could mention context for any reason. Auth,
# permission, model-not-found, safety and body-too-large terminates are
# deliberately absent: a summary recovers none of them.
def _context_overflow_messages() -> frozenset[str]:
    messages: set[str] = set()
    for api_format in ("openai", "openai-response", "anthropic", "google"):
        for rule in default_error_handling(api_format):
            matched_on = (rule.content_contains or "").lower()
            if rule.reaction == "terminate" and "context" in matched_on:
                messages.add(rule.message)
    return frozenset(messages)


_CONTEXT_OVERFLOW_MESSAGES = _context_overflow_messages()


def _raise_on_terminated(
    session_name: str,
    response: Any,
    opts: ChatOptions,
    sink: _RecordingSink,
    core_msgs: list[co.Message] | None,
    persister: _TurnPersister,
) -> None:
    """Turn a provider `terminate` response into a failed turn, or do nothing.

    A `stop_reason` of `"failed"` is coreouto's terminate branch (and the
    openai-response `failed` status): the provider refused the request and the
    loop ended WITHOUT raising. The other non-`finish` reasons (`max_tokens`,
    `refusal`, `content_filter`, ...) are the model's own answer cut short by
    a provider limit — that partial text IS what the model said, so those turns
    stay `done` exactly as before.

    A context overflow additionally gets ONE summary request in the session
    inbox (`core/summary.build_summary_request`, the same machinery the context
    monitor uses): the turn is over, but the session's next run opens with a
    recovery path instead of silence. The harness still rewrites nothing — the
    request only ASKS (invariant 21), and the turn still fails.
    """

    if getattr(response, "stop_reason", None) != "failed":
        return

    rule_message = response.content or ""
    sink.end_working()
    # Record-only (not emitted live — the caller renders its own error line)
    # so a session reload shows why the turn ended.
    sink.events.append(
        LoopEvent(
            actor="miniouto", kind="error",
            text=f"{ProviderTerminatedError.__name__}: {rule_message}",
        ).to_dict()
    )
    if rule_message in _CONTEXT_OVERFLOW_MESSAGES:
        # The same courtesy rule as the context monitor: a broken inbox must
        # not mask the provider failure this turn is already reporting.
        with suppress(Exception):
            inbox.insert(
                session_name,
                summary.build_summary_request(
                    session=session_name,
                    # No figures: the provider rejected the request, so there
                    # is no usage reading to report. The threshold percentage
                    # stands in — the budget IS what this turn exceeded — and
                    # `build_summary_request` drops the token parenthetical
                    # rather than rendering it with a hole.
                    pct=CONTEXT_SUMMARY_TRIGGER_PCT,
                    window_tokens=None,
                    used_tokens=None,
                    summary_dir=summary.summary_dir_for(session_name),
                ),
                kind=inbox.ALARM_KIND,
                source=SUMMARY_SOURCE,
            )
    _finish_turn(
        session_name, None, opts, sink,
        status=STATUS_INTERRUPTED,
        history=_interrupted_history(opts.prompt, core_msgs),
    )
    persister.close()
    exc = ProviderTerminatedError(rule_message)
    _dump_failure_diagnostics(exc, session_name, quiet=opts.quiet_diagnostics)
    raise exc


async def _run_with_watchdog(
    agent: co.Agent,
    prompt: str,
    history: list[co.Message] | None,
    *,
    sink: EventSink,
    cancel_event: threading.Event | None,
    on_removed: Callable[[list[str]], None] | None = None,
    states: tuple[Any, Any, dict[str, Any]] | None = None,
    partials: _PartialStreams | None = None,
) -> co.Response:
    """Run outo's turn under the stall watchdog — see runtime.supervised_run.

    The process's only supervisor: it emits `watchdog:` loop events on each
    wakeup and wires the user's cancel_event into the fast path.
    It also supervises repetition (`core.repetition`) for the "outo" actor:
    a looping model is force-stopped and resumed with the `[SYSTEM ALARM]`
    as its new user message, which the alarm loop event below renders.

    `on_removed` prunes the display record of whatever the restart threw
    away — the resumed attempt's transcript no longer has it, so neither
    should the TUI or the session file.
    """

    def on_wakeup(wakeups: int, silent: float, phase: Any) -> None:
        sink.emit_loop_event(
            LoopEvent(
                actor="watchdog",
                kind="wakeup",
                text=(
                    f"no activity for {silent:.0f}s (phase={phase!r}) "
                    f"— restarting the turn ({wakeups}/{WATCHDOG_MAX_WAKEUPS})"
                ),
            )
        )
        sink.update_activity("watchdog wakeup")

    def on_repetition(verdict: repetition.LoopVerdict, alarm: str) -> None:
        # The force-stop may have cut a message MID-STREAM, in which case it
        # never completed and its whole-message event never fired. Record
        # the truncated answer verbatim first — as an ordinary message
        # boundary event, with `msg_ref=None` because the assistant message
        # never existed (which is also what keeps it out of every removal
        # path: this turn is not retracted, only stopped) — then the alarm.
        # Nothing is buffered here when the repetition WAS the completed
        # answer: that message closed its own partial, so the completion
        # path stays silent.
        repetition.flush_stream("outo")
        if partials is not None:
            for kind, actor_key, text in partials.drain():
                sink.emit_loop_event(
                    LoopEvent(
                        actor=actor_key,
                        kind="thinking" if kind == STREAM_THINKING else "response",
                        text=text,
                    )
                )
        sink.emit_loop_event(LoopEvent(actor="watchdog", kind="alarm", text=alarm))
        sink.update_activity("watchdog repetition alarm")

    def start(p: str | None, h: list[co.Message] | None) -> Any:
        # Every attempt — the first call and the watchdog's restarts — goes
        # through here. A transcript that already ends in a user message (a
        # session whose previous turn was interrupted after that message was
        # drained, so the next prompt would sit right behind it) gets the
        # prompt FOLDED into it instead of appended: providers reject two
        # consecutive user messages. Same rule as `runtime._make_alarm_hook`.
        # `p is None` (a transcript-only stall resume) and `h is None` (a fresh
        # session: a bare prompt, exactly as before) pass straight through.
        # EVERY other prompt folds — the repetition ALARM included, and it is
        # the one that needs it most: a verdict that trips while a stream is
        # still open force-stops the attempt BEFORE the assistant message is
        # appended, so the sanitized transcript ends in the USER prompt. An
        # appended alarm would be a second consecutive user message, which
        # providers reject. The alarm keeps its contract by going FIRST, so
        # `inbox.ALARM_HEADER` stays the first line of the merged message.
        if p is None or h is None:
            return agent.call(p, history=h)
        last = h[-1] if h else None
        if last is not None and last.role == "user" and isinstance(last.content, str):
            if p.startswith(inbox.ALARM_HEADER):
                merged = f"{p}\n\n{last.content}" if last.content else p
                return agent.call(
                    None, history=[*h[:-1], last.model_copy(update={"content": merged})]
                )
            return agent.call(None, history=_fold_prompt(h, p))
        return agent.call(p, history=h)

    return await supervised_run(
        start,
        prompt,
        history,
        live_key="outo",
        on_wakeup=on_wakeup,
        on_repetition=on_repetition,
        restart_on_repetition="outo",
        on_removed=on_removed,
        cancel_event=cancel_event,
        states=states,
    )


_MEDIA_BLOCK_TYPES = ("image", "video", "audio", "document")

# openai-response's tool-result wire block spellings (anthropic's are the
# plain names above); flattened with the same text/media semantics.
_WIRE_TEXT_BLOCK_TYPES = ("input_text", "input_image", "input_file")


def _flatten_media_blocks(blocks: list[Any]) -> str:
    """Flatten content blocks to plain text, replacing media with placeholders.

    Media tool results (Image/Video/Audio) reach the transcript as raw
    provider wire dicts (coreouto's anthropic provider builds them via
    `Message.model_construct`, bypassing validation), so they fail
    `Message.model_validate` on reload — and even when they survive,
    re-sending base64 media on every resumed turn wastes tokens. Text is
    kept verbatim; each media block becomes a one-line placeholder.
    """

    parts: list[str] = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            text = b.get("text")
            if text:
                parts.append(text)
        elif t in _MEDIA_BLOCK_TYPES:
            source = b.get("source") or {}
            mime = b.get("mime_type") or source.get("media_type") or "unknown"
            parts.append(f"[{t} omitted from restored history: {mime}]")
        elif t in _WIRE_TEXT_BLOCK_TYPES:
            # openai-response spells its tool-result blocks `input_text` /
            # `input_image` (image_url) / `input_file` (file_data) — the
            # same semantics as the anthropic spellings above, so the wire
            # path flattens them instead of silently dropping the text.
            if t == "input_text":
                text = b.get("text")
                if text:
                    parts.append(text)
            elif t == "input_image":
                url = b.get("image_url") or ""
                mime = url[5:].split(";", 1)[0] if url.startswith("data:") else "unknown"
                parts.append(f"[image omitted from restored history: {mime}]")
            else:
                parts.append("[document omitted from restored history: unknown]")
    return "\n".join(parts)


def _has_wire_dicts(entries: Any) -> bool:
    """True when `entries` is a list holding raw dicts (validation-bypassed).

    The `Message.model_construct` shapes built by coreouto's anthropic and
    openai-response providers carry provider WIRE dicts in `content` (and
    hand-parsed dicts in `tool_calls`); `Message.content`'s schema is
    `str | list[ContentBlock | ToolCall]`, so a raw dict matches neither
    and pydantic's serializer emits `PydanticSerializationUnexpectedValue`
    UserWarnings for every dump. Agnostic to key spellings on purpose:
    any dict entry means the message was built outside validation.
    """

    return isinstance(entries, list) and any(isinstance(e, dict) for e in entries)


def _dump_wire_tool_calls(tcs: list[Any]) -> list[Any]:
    """Dump a validation-bypassed `tool_calls` list without serializer warnings.

    Dict entries (raw wire/parse output) are COPIED as-is — pydantic warns
    `Expected ToolCall` serializing them, so the message itself must never
    reach `model_dump`; model entries dump normally. Non-dict `arguments`
    are coerced to `{}` exactly like `_coerce_dumped_tool_args`.
    """

    out: list[Any] = []
    for tc in tcs:
        if isinstance(tc, dict):
            d = dict(tc)
            if not isinstance(d.get("arguments"), dict):
                d["arguments"] = {}
            out.append(d)
        else:
            with suppress(Exception):
                out.append(tc.model_dump(mode="json"))
    return out


def _dump_message(m: Any) -> dict[str, Any]:
    content = m.content
    tool_calls = m.tool_calls
    if _has_wire_dicts(content) or _has_wire_dicts(tool_calls):
        # Validation-bypassed shape (coreouto's anthropic / openai-response
        # providers build multimodal tool results via
        # `Message.model_construct(content=<provider WIRE dicts>)`): pydantic's
        # serializer prints `PydanticSerializationUnexpectedValue` UserWarnings
        # for every mismatched entry, and this dump runs on EVERY history
        # snapshot — so the record is assembled by hand and never reaches
        # `model_dump`. Field set/order mirror the model_dump path below
        # (unset fields are None there because `model_construct` pads them
        # with their defaults).
        d: dict[str, Any] = {
            "role": m.role,
            "content": _flatten_media_blocks(content)
            if isinstance(content, list)
            else content,
            "tool_calls": _dump_wire_tool_calls(tool_calls) if tool_calls else tool_calls,
            "tool_call_id": m.tool_call_id,
            "name": m.name,
        }
        _coerce_dumped_tool_args(d)
        return d
    try:
        dumped = m.model_dump(mode="json")
    except Exception:
        # Media blocks with raw bytes may not survive JSON mode; degrade to
        # a text placeholder but PRESERVE tool pairing fields — dropping
        # tool_call_id makes the provider reject the whole restored
        # request (HTTP 400) on the next turn.
        d: dict[str, Any] = {
            "role": m.role,
            "content": m.content
            if isinstance(m.content, str)
            else "[media omitted from restored history]",
        }
        for attr in ("tool_call_id", "name"):
            v = getattr(m, attr, None)
            if v is not None:
                d[attr] = v
        tcs = getattr(m, "tool_calls", None)
        if tcs:
            with suppress(Exception):
                d["tool_calls"] = [tc.model_dump(mode="json") for tc in tcs]
        _coerce_dumped_tool_args(d)
        return d
    _coerce_dumped_tool_args(dumped)
    content = dumped.get("content")
    if isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") in _MEDIA_BLOCK_TYPES for b in content
    ):
        dumped["content"] = _flatten_media_blocks(content)
    return dumped


def _coerce_dumped_tool_args(dumped: dict[str, Any]) -> None:
    """Rewrite non-dict tool_call `arguments` to {} in a dumped message.

    A malformed call (arguments: null) can reach the live message list via
    coreouto's validation-bypassing constructors. Persisting it as-is
    poisons the session: the record fails `Message.model_validate` on the
    next load, and the old fallback silently dropped the tool calls. With
    the coercion, the record round-trips; if the provider still rejects
    the empty object, the runtime repair hook cuts the turn.
    """

    tcs = dumped.get("tool_calls")
    if isinstance(tcs, list):
        for tc in tcs:
            if isinstance(tc, dict) and not isinstance(tc.get("arguments"), dict):
                tc["arguments"] = {}


_LOGGABLE_TOOL_NAMES = ("Bash", "Image", "Video", "Audio", "Computer", "continue_session")


def _make_tool_call_dispatcher(sink: EventSink, refs: dict[str, str]):
    """Build the per-tool-call callback wired into the BEFORE_TOOL_CALL hook.

    `refs` maps an actor key to the `str(id(...))` of the assistant
    message that issued the turn's tool calls. BEFORE_TOOL_CALL carries
    only `(name, arguments)` — no message list — so the ref is the only
    way to tie the call to the message that made it. coreouto appends
    that assistant message and fires ON_ITERATION before executing any
    tool call, so the ref is always the current turn's.
    """

    def on_tool_call(name: str, arguments: dict[str, Any]) -> None:
        _validate_tool_call_args(name, arguments)
        actor, sid = _actor_label()

        actor_key = sid or "outo"
        repetition.note_tool_call(actor_key, name, arguments)

        with _tool_trace_lock:
            _tool_trace.append({"name": name, "arguments": dict(arguments or {})})

        if name in _LOGGABLE_TOOL_NAMES:
            preview = _short_arg_summary(name, arguments)
            # detail carries the tool's PRIMARY argument, untruncated — the
            # preview flattens/shortens it, and the TUI's expanded boxes want
            # the verbatim input (Bash's multi-line command above all).
            detail = _tool_detail(name, arguments)
            sink.emit_loop_event(
                LoopEvent(
                    actor=actor,
                    kind="tool",
                    text=f"{name} {preview}",
                    tool_name=name,
                    subagent_id=sid,
                    detail=detail,
                    msg_ref=refs.get(sid or ""),
                )
            )
            sink.update_activity(actor if sid else name)

    return on_tool_call


_TOOL_DETAIL_ARGS = {
    "Bash": "command",
    "Image": "file_path",
    "Video": "file_path",
    "Audio": "file_path",
    "Computer": "action",
}
"""The argument each tool's `detail` carries — its primary input.

``continue_session`` is deliberately absent: its header already names the
summary dir, its row carries no badge, and the legacy expanded layout
prints ``detail`` verbatim under that header — stamping it would print
the dir twice.
"""


def _tool_detail(name: str, arguments: dict[str, Any]) -> str | None:
    """The tool call's primary argument as a string, or None when absent.

    The `tool` event's `text` keeps its ``<name> <preview>`` shape for the CLI
    and the session record; `detail` is the display payload the TUI's expanded
    boxes read (verbatim, newlines intact).
    """

    key = _TOOL_DETAIL_ARGS.get(name)
    if key is None:
        return None
    value = arguments.get(key)
    return value if isinstance(value, str) and value else None


_TOOL_RESULT_NAMES = ("Bash", "Image", "Video", "Audio", "Computer", "continue_session")
_TOOL_RESULT_MAX = 4000


def _make_tool_result_dispatcher(
    sink: EventSink, refs: dict[str, str], on_handoff: Callable[[], None] | None = None
):
    """Build the per-tool-result callback wired into the AFTER_TOOL_CALL hook.

    coreouto fires AFTER_TOOL_CALL with the handler's ToolResult, so this
    is the only place a sink can see tool return values. Emits a
    `LoopEvent(kind="tool_result")` whose text is the flattened result
    (prefixed with "error: " on failure), truncated to 4000 chars. The
    dispatcher must never raise: a sink failure here must not break the
    agent loop.

    The result carries the SAME `msg_ref` as the `tool` event it answers
    (the assistant message that issued the call) — that is what makes
    pruning safe: a removed message takes its call and its result
    together, so the TUI can never be left with a result row whose call
    row is gone.

    `on_handoff` is called when a tool call left a pending session
    hand-off behind. AFTER_TOOL_CALL is the first hook that fires AFTER
    the handler ran, which is what the stop needs: the loop must not
    schedule another LLM call once the work has moved to a new session.
    """

    def on_tool_result(name: str, result: Any) -> None:
        try:
            if on_handoff is not None and summary.pending_handoff() is not None:
                on_handoff()
            if name not in _TOOL_RESULT_NAMES:
                return
            text = result.flatten_text()
            if result.is_error:
                text = f"error: {text}"
            if len(text) > _TOOL_RESULT_MAX:
                text = text[:_TOOL_RESULT_MAX] + "\n… [truncated]"
            actor, sid = _actor_label()
            sink.emit_loop_event(
                LoopEvent(
                    actor=actor,
                    kind="tool_result",
                    text=text,
                    tool_name=name,
                    subagent_id=sid,
                    msg_ref=refs.get(sid or ""),
                )
            )
        except Exception:
            pass  # a sink/hook failure must never break the agent loop

    return on_tool_result


def _make_alarm_dispatcher(sink: EventSink):
    """Build the callback the BEFORE_LLM_CALL inbox hook forwards messages to.

    The hook (`runtime._make_alarm_hook`) already put each drained text into
    the model's live message list; this only records it. One loop event per
    drained `inbox.InboxMessage`, on outo's `actor` line — it is outo's own
    next input, not a spawned process speaking. `kind` mirrors the inbox
    kind (`alarm` / `user`), and `detail="inbox:<id>"` is the de-duplication
    handle a display layer uses to skip a message it already showed
    optimistically when the spawn was requested.
    """

    def on_inbox_messages(messages: list[inbox.InboxMessage]) -> None:
        for message in messages:
            sink.emit_loop_event(
                LoopEvent(
                    actor="outo",
                    kind=message.kind,
                    text=message.text,
                    subagent_id=message.meta.get("id"),
                    subagent_name=message.meta.get("role"),
                    detail=f"inbox:{message.id}",
                )
            )

    return on_inbox_messages


def _make_thinking_dispatcher(
    pending_thinking: dict[str, tuple[str, str, str | None]],
):
    """Build the per-thinking callback wired into the ON_THINKING hook.

    The text is STASHED, not emitted, and flushed by the ON_ITERATION
    dispatcher — for the same reason `_make_response_dispatcher` defers
    (so the text lands below its thinking row), plus one more: coreouto
    fires ON_THINKING *before* it appends the assistant message, so the
    message does not exist yet and there is nothing to stamp a `msg_ref`
    with. ON_ITERATION fires immediately after the append, which is the
    first point where the turn's message identity is known. Repetition
    detection still runs HERE, at the earliest possible moment — only
    the display is deferred.

    `pending_thinking` is keyed by actor ("" for outo, the subagent id
    inside a subagent invocation), like the response stash.
    """

    def on_thinking(thinking: str) -> None:
        actor, sid = _actor_label()
        _note_repetition_text(sid or "outo", thinking)
        pending_thinking[sid or ""] = (actor, thinking, sid)

    return on_thinking


class _PartialStreams:
    """The verbatim text of the message each actor is streaming right now.

    A message is recorded ONCE, when it completes (as a `thinking` /
    `response` loop event, or as the turn's final answer) — never per
    delta. But a force-stop cuts a stream mid-flight, so that message
    never completes and its whole-message event never fires: the text the
    user watched would simply vanish from the turn. This is the raw
    counterpart of the live stream row, kept per `(actor, kind)` so the
    force-stop can record the truncated answer AS-IS, exactly once.

    `close_message` hands ownership back to the completed message (whose
    own event now carries the text); `drain` is the force-stop path.
    """

    def __init__(self) -> None:
        self._chunks: dict[tuple[str, str], list[str]] = {}

    def note(self, actor_key: str, kind: StreamKind, delta: str) -> None:
        self._chunks.setdefault((actor_key, kind), []).append(delta)

    def close_message(self, actor_key: str) -> None:
        """The actor's message completed: the whole-message event owns it."""

        for kind in (STREAM_THINKING, STREAM_TEXT):
            self._chunks.pop((actor_key, kind), None)

    def drain(self) -> list[tuple[str, str, str]]:
        """Every still-open partial as `(kind, actor_key, text)`, then clear.

        Thinking first: the reasoning reads above the text it produced.
        """

        drained = [
            (kind, actor_key, "".join(chunks))
            for kind in (STREAM_THINKING, STREAM_TEXT)
            for (actor_key, buffered_kind), chunks in self._chunks.items()
            if buffered_kind == kind and chunks
        ]
        self._chunks.clear()
        return drained


def _make_stream_dispatcher(
    sink: EventSink, kind: StreamKind, partials: _PartialStreams | None = None
):
    """Build the per-delta callback for ON_STREAM_TEXT / ON_STREAM_THINKING.

    coreouto fires these once per incremental fragment of the message the
    provider is still streaming, so this is a DISPLAY path: the delta goes
    to `sink.emit_stream_delta` and to nothing else that records it.

    Two things hang off it anyway, neither of which records a delta:

    - **The phrase detector** (`repetition.note_stream_delta`). A model
      that repeats itself inside ONE answer never reaches a message
      boundary — that boundary is the call returning, i.e. max_tokens,
      minutes later. The detector buffers the unfinished tail and counts
      each COMPLETED segment as it arrives (`repetition` shares one
      splitter with the whole-message path, and skips a message the stream
      already counted, so nothing is double-counted).
    - **`partials`**, the verbatim text of the message in flight, which
      the force-stop records as a truncated answer (see `_PartialStreams`).

    One deliberate omission remains: **no subagent deltas.** A subagent's
    stream would need per-actor rows and the background-job case has no
    hooks at all once the turn ends (the job keeps streaming against a
    different agent's loop), so v1 records and renders outo's own text.
    """

    def on_stream_delta(delta: str) -> None:
        if not delta:
            return
        _, sid = _actor_label()
        actor_key = sid or "outo"
        repetition.note_stream_delta(actor_key, delta)
        if partials is not None:
            partials.note(actor_key, kind, delta)
        sink.emit_stream_delta(kind, delta)

    return on_stream_delta


def _make_response_dispatcher(
    sink: EventSink,
    pending: dict[str, tuple[str, str, str | None]],
):
    """Build the per-LLM-response callback wired into the AFTER_LLM_CALL hook.

    Only intermediate responses (those followed by a tool call) are emitted.
    The terminal response is rendered separately via `sink.emit_final_answer`
    so we don't print the answer twice.

    The event is NOT emitted here. coreouto fires AFTER_LLM_CALL *before*
    ON_THINKING for the same response, so emitting immediately would mount
    the model's text above its own thinking row (thinking reads as arriving
    "after" the answer). Instead the text is stashed in `pending` — keyed
    by actor ("" for outo, the subagent id inside a subagent invocation,
    which keeps parallel subagent streams self-consistent) — and flushed by
    the ON_ITERATION dispatcher, which coreouto guarantees fires after
    ON_THINKING. Every sink therefore sees thinking first, then the text.
    """

    def on_response(content: str, has_tool_calls: bool) -> None:
        if not content:
            return
        actor, sid = _actor_label()
        _note_repetition_text(sid or "outo", content)
        if not has_tool_calls:
            return
        pending[sid or ""] = (actor, content, sid)

    return on_response


def _make_provider_error_dispatcher(sink: EventSink):
    """Build the per-provider-error callback wired into ON_PROVIDER_ERROR.

    Rule-matched provider errors (coreouto >= 0.10 `error_handling`) no
    longer raise out of `call_sync` — they retry, terminate with the
    rule's message, or feed back as a tool result. Without this hook a
    retry storm or a 401 would be invisible until the final answer.
    Forward every match as a `provider:` loop event so the user sees the
    status code and the reaction taken.
    """

    def on_provider_error(
        *,
        status_code: int | None,
        error_message: str,
        reaction: str,
        reaction_message: str,
        **_kwargs: Any,
    ) -> None:
        code = f"HTTP {status_code}" if status_code is not None else "error"
        detail = reaction_message or error_message
        sink.emit_loop_event(
            LoopEvent(
                actor="provider",
                kind="error",
                text=f"{code} → {reaction}: {detail}",
            )
        )
        if reaction == "retry":
            sink.update_activity("provider retry")

    return on_provider_error


def _make_iteration_dispatcher(
    sink: EventSink,
    pending: dict[str, tuple[str, str, str | None]],
    pending_thinking: dict[str, tuple[str, str, str | None]],
    refs: dict[str, str],
    partials: _PartialStreams | None = None,
):
    """Build the per-iteration callback wired into the ON_ITERATION hook.

    ON_ITERATION is where the turn's message identity becomes available:
    coreouto appends the assistant message (agent.py) and only then fires
    this hook, so `messages[-1]` IS the message every event of this
    iteration came from. Its `str(id(...))` is published into `refs`
    (keyed by actor) and stamped onto everything flushed here — the
    thinking and response text stashed by the AFTER_LLM_CALL /
    ON_THINKING dispatchers, and this iteration's progress line. The
    tool dispatchers read the same slot, which is why a `tool` event and
    its `tool_result` always share one ref: a removed message takes both
    rows with it.

    It is also the MESSAGE BOUNDARY of the stream, and fires for the
    terminal message too: the actor's raw stream partial is dropped (its
    whole-message event — or the final answer — owns the text now, so a
    later force-stop cannot record it twice), and the repetition detector
    closes its phrase window here — the buffered tail flushed so a phrase
    that ended mid-sentence still counts, then the counts cleared, because
    the same lead-in in the NEXT message is narration about different work,
    not repetition.

    Flush order is thinking → response → context: ON_ITERATION always
    fires after ON_THINKING, so the reasoning reads above the text it
    produced, and both sit above this iteration's progress line.
    """

    cumulative: list[int] = [0]

    def on_iteration(*, iteration: int, messages: Any, response: Any, **_kwargs: Any) -> None:
        actor, sid = _actor_label()
        key = sid or ""
        msg_ref = None
        if messages:
            last = messages[-1]
            if getattr(last, "role", None) == "assistant":
                msg_ref = refs[key] = str(id(last))
        stashed_thinking = pending_thinking.pop(key, None)
        if stashed_thinking is not None:
            t_actor, t_text, t_sid = stashed_thinking
            sink.emit_loop_event(
                LoopEvent(
                    actor=t_actor,
                    kind="thinking",
                    text=t_text,
                    subagent_id=t_sid,
                    msg_ref=msg_ref,
                )
            )
        stashed = pending.pop(key, None)
        if stashed is not None:
            s_actor, s_text, s_sid = stashed
            sink.emit_loop_event(
                LoopEvent(
                    actor=s_actor,
                    kind="response",
                    text=s_text,
                    subagent_id=s_sid,
                    msg_ref=msg_ref,
                )
            )
        usage = getattr(response, "usage", None) if response else None
        tokens = getattr(usage, "total_tokens", None) if usage else None
        if isinstance(tokens, int) and tokens > 0:
            cumulative[0] = tokens
        actor_key = sid or "outo"
        if partials is not None:
            partials.close_message(actor_key)
        repetition.flush_stream(actor_key)
        actor, sid = _actor_label()
        text = f"iter {iteration}"
        if cumulative[0]:
            text += f" · {cumulative[0]} tokens"
        sink.emit_loop_event(
            LoopEvent(
                actor=actor,
                kind="context",
                text=text,
                subagent_id=sid,
                msg_ref=msg_ref,
            )
        )

    return on_iteration


def _failure_diagnostic_lines(exc: BaseException) -> list[Text]:
    """The failure report as rich `Text` lines — the CONTENT is unchanged.

    ONE source for both sinks: the log file always receives it, stderr receives
    it too unless a TUI owns the terminal. `Text` (not markup) because the
    report is DATA — an error message containing `[/]` or an unclosed tag would
    otherwise raise `MarkupError` from rich inside the failure path — and
    because it keeps the diagnostics readable as plain text (`Text.plain`) for
    the log.
    """

    with _tool_trace_lock:
        recent = list(_tool_trace)

    # The prefix is red and the exception text is not, exactly as before.
    lines: list[Text] = [
        Text(f"\n✗ {type(exc).__name__}:", style="red") + Text(f" {exc}")
    ]
    if recent:
        lines.append(
            Text(
                f"Last tool call before failure ({len(recent)} total this turn):",
                style="red",
            )
        )
        for entry in recent[-5:]:
            name = entry.get("name")
            args = entry.get("arguments") or {}
            arg_summary = (
                _short_arg_summary(name, args)
                if name in _LOGGABLE_TOOL_NAMES
                else repr(args)[:160]
            )
            lines.append(Text(f"  - {name}: {arg_summary}"))
    else:
        lines.append(
            Text(
                "No tool call was observed before the failure — the error "
                "fired during model setup, provider call, or response parsing.",
                style="red",
            )
        )
    lines.append(Text("Traceback:", style="red"))
    lines.append(Text(traceback.format_exc()))
    return lines


def failure_log_path(session_name: str) -> Path:
    """Where `session_name`'s failure diagnostics are appended.

    The name can come from a CLI flag, so it is squashed to a filename-safe
    form: a name carrying `/` must never escape `LOG_DIR`.
    """

    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", session_name or "").strip("_")
    return LOG_DIR / f"failure-{safe or 'session'}.log"


def _append_failure_log(
    lines: list[Text], exc: BaseException, session_name: str
) -> Path | None:
    """Append the report to `failure_log_path(session_name)`; never raise.

    This runs on the failure path, so a full disk, a read-only home or a
    deleted directory must not turn one error into two: an `OSError` yields
    None (no log) and the turn re-raises exactly as it would have.
    """

    path = failure_log_path(session_name)
    stamp = datetime.now().isoformat(timespec="seconds")
    header = f"===== {stamp} · {type(exc).__name__} · {session_name} =====\n"
    body = "\n".join(line.plain for line in lines)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(header)
            handle.write(body)
            handle.write("\n")
    except OSError:
        return None
    return path


def _dump_failure_diagnostics(
    exc: BaseException, session_name: str, *, quiet: bool = False
) -> None:
    """Record the last tool calls and a traceback — log file always, stderr unless quiet.

    Called when the turn raises out of the supervised loop. The goal is to give
    enough context to tell whether the failure is in miniouto (bad argument
    shape, missing tool, hook bug) or in coreouto (provider quirk, model output
    parsing) without having to re-run with a debugger attached.

    TWO SINKS, ONE CONTENT:

    - `LOG_DIR/failure-<session>.log`, timestamped and appended — ALWAYS. A TUI
      run keeps the same record a CLI run does, on disk instead of on screen.
    - stderr — only when `quiet` is False. A TUI owns the terminal's alternate
      screen, where a stray stderr write paints over the frame it composes (the
      TUI already shows its own `[error: …]` row); the CLI keeps the stderr
      debugging output it always had.

    `markup=False` because the report is DATA: a message containing `[/]` or an
    unclosed tag would otherwise raise `MarkupError` from rich — inside the
    failure path, turning one error into two.
    """

    lines = _failure_diagnostic_lines(exc)

    if not quiet:
        for line in lines:
            _fail_console.print(line, markup=False, highlight=False)

    _append_failure_log(lines, exc, session_name)


def _load_coreouto_history(session: str, continue_session: bool) -> list[co.Message] | None:
    """Rebuild coreouto Messages from the session's persisted history.

    Records are raw `Message.model_dump` dicts; invalid entries degrade to
    a plain text message instead of aborting the resume. Returns None when
    there is nothing to prepend (fresh session or --continue not given).
    """

    if not continue_session:
        return None
    records = session_store.load(session).history
    if not records:
        return None
    out: list[co.Message] = []
    for d in records:
        try:
            out.append(co.Message.model_validate(d))
        except Exception:
            role = d.get("role") if d.get("role") in ("user", "assistant", "tool") else "user"
            content = d.get("content")
            if isinstance(content, list):
                content = _flatten_media_blocks(content)
            elif not isinstance(content, str):
                content = ""
            kwargs: dict[str, Any] = {"role": role, "content": content}
            # Preserve tool pairing: a tool message without tool_call_id
            # makes the provider reject the whole request (HTTP 400).
            if role == "tool":
                kwargs["tool_call_id"] = d.get("tool_call_id")
                kwargs["name"] = d.get("name")
            # Same for assistant tool calls: validation fails when any
            # `arguments` is not a dict (e.g. the model emitted null and
            # the turn died before the repair hook could cut it). Coerce
            # to {} instead of dropping the calls — dropping them erases
            # what the assistant was doing (the "session lost" symptom)
            # and orphans the matching tool results, while a {} call is
            # handled by the repair hook's malformed-turn cut if the
            # provider still rejects it.
            if role == "assistant":
                tcs = d.get("tool_calls")
                if isinstance(tcs, list):
                    clean_tcs = []
                    for tc in tcs:
                        if not isinstance(tc, dict):
                            continue
                        args = tc.get("arguments")
                        if not isinstance(args, dict):
                            args = {}
                        clean_tcs.append(
                            {
                                "id": tc.get("id") or "",
                                "name": tc.get("name") or "",
                                "arguments": args,
                            }
                        )
                    if clean_tcs:
                        kwargs["tool_calls"] = clean_tcs
            out.append(co.Message(**kwargs))
    return out or None


def _validate_tool_call_args(name: str, arguments: Any) -> None:
    """Reject malformed tool calls early with a clear, attributable error.

    coreouto 0.3.2's agent loop calls `tool.handler(**tool_call.arguments)`
    without first checking that `arguments` is a dict. When the LLM produces
    `{"name": "Bash", "arguments": null}` (or any non-dict) — for example
    because the JSON got truncated, the model lost track of which schema
    field it was filling, or the provider's tool_use parser saw a partial
    block — Python raises the cryptic `TypeError: 'NoneType' object is not
    iterable` from `f(**None)`. The LLM then sees that error in the tool
    result and may keep retrying the same broken call until max_iterations.

    Raising here, before the handler is invoked, gives the LLM a single,
    precise message about which argument is missing — and it propagates
    out through coreouto's `try/except` in `agent.py:250-255` so the
    normal tool-error feedback path still applies when arguments is a
    dict but missing required keys. For non-dict cases the diagnostic
    runner in `_dump_failure_diagnostics` will surface the offending
    tool name and (when present) the last successful tool call.
    """

    if isinstance(arguments, dict):
        return
    if arguments is None:
        hint = "the model emitted `arguments: null` for this tool call"
    else:
        hint = f"expected a JSON object for `arguments`, got {type(arguments).__name__}"
    raise ToolCallArgsError(
        f"Tool {name!r} was called with malformed arguments: {hint}. "
        "Re-emit the call with all required fields populated."
    )


class ToolCallArgsError(Exception):
    pass


class ProviderTerminatedError(Exception):
    """A provider error rule ended the turn: the provider refused, and won't recover.

    coreouto's `terminate` reaction does NOT raise — it returns
    `Response(content=rule.message, stop_reason="failed")`, so without this
    check the rule's error text would be stored as the turn's assistant answer
    with `status=done`, the failure log would never be written, and the CLI
    would exit 0. Raising is what routes it through the path every other failed
    turn takes: `status=interrupted`, the failure diagnostics, and the CLI's
    exception → `status: error` → exit 1.

    `rule_message` is the terminate rule's own text, kept separate from the
    rendered message so a caller can classify the failure (a context overflow
    gets a summary request; an auth failure does not).
    """


    def __init__(self, rule_message: str) -> None:
        super().__init__(rule_message)
        self.rule_message = rule_message


def _short_arg_summary(name: str, args: dict[str, Any]) -> str:
    if name == "Bash":
        cmd = (args.get("command") or "").replace("\n", " ")
        return cmd
    if name in ("Image", "Video", "Audio"):
        return args.get("file_path", "?")
    if name == "continue_session":
        return args.get("summary_dir", "?")
    if name == "Computer":
        parts = [str(args.get("action") or "?")]
        scr = args.get("screen")
        if scr:
            parts.append(f"@{scr}")
        coord = args.get("coordinate")
        if isinstance(coord, (list, tuple)) and len(coord) == 2:
            parts.append(f"[{coord[0]},{coord[1]}]")
        text = args.get("text")
        if text:
            parts.append(str(text).replace("\n", " ")[:80])
        return " ".join(parts)
    return str(args)[:120]
