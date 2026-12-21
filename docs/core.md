# Core Runtime

The `core/` subpackage is where the agent loop is wired together. It is a thin orchestration layer on top of `coreouto` — it doesn't implement an agent loop itself, just translates miniouto's CLI/storage model into coreouto's primitives.

`src/miniouto/core/__init__.py` re-exports `chat`, `events`, `modelslist`, `providers`, `runtime` (but **not** `context`, which is an implementation detail of `runtime.build_runtime`).

## Files

| File | LOC | Purpose |
|---|---|---|
| `chat.py` | ~1670 | Per-turn chat runner (on the persistent turn loop), history persistence, failure diagnostics, sink dispatchers |
| `context.py` | ~230 | Context-window monitoring (modelslist caps, invariant-4 floors), the explicit summary trigger |
| `error_rules.py` | ~270 | Per-format `ErrorRule` lists for coreouto >= 0.10 provider-level `error_handling` |
| `events.py` | ~450 | `LoopEvent`, `EventSink` protocol, `NullSink`, `ConsoleEventSink` (CLI rendering) |
| `inbox.py` | ~200 | Cross-process message inbox: `ALARM_HEADER`, `insert` / `drain` / `pending_count` / `prune`, `InboxMessage` |
| `modelslist.py` | ~260 | `modelslist.blp.sh` REST client: list_providers, list_models, get_model, find_provider / find_provider_by_slug, slugify, clear_cache |
| `providers.py` | ~225 | Maps `Provider` records → coreouto provider classes; clears global state; maps modelslist `formats` to coreouto formats; builds catalog providers |
| `reasoning.py` | ~230 | Resolves reasoning choices into provider-native request kwargs from modelslist `reasoning_options`; UI picker helpers |
| `runtime.py` | ~1730 | `RuntimeConfig`, `build_runtime` (incl. role mode), inbox alarm hook, watchdogs, history repair |
| `spawn_state.py` | ~320 | File-based liveness markers for detached `chat --bg` runs (`SpawnMarker`, pid-aware `pending_spawns`) |
| `owner.py` | ~200 | Session ownership markers (`~/.miniouto/owners/<session>.json`): `claim` / `release` / `owner_alive` / `read_owner` — the advisory "a live process will drain this inbox" record automatic wake reads |
| `wake.py` | ~330 | Automatic wake (`ensure_wake`): the writer-side guarantee that an inserted message gets a reader — detaches a `chat --alarms -c --name <s>` run when the session has no live owner; `wake_in_flight`, `live_wakes` |
| `summary.py` | ~330 | The explicit summarization contract: the two pinned messages, `SUMMARY_FORMAT_SPEC`, `Handoff` state, the run-contract slot |

## Data flow at the core layer

```
ChatOptions (CLI flags + ChatOverrides)
   │
   ▼
resolve_runtime_from_settings(overrides) → RuntimeConfig
   │
   ▼
build_runtime(runtime, *, style_overrides, provider_config,
              on_tool_call, on_tool_result, on_response, on_thinking,
              on_stream_text, on_stream_thinking, on_iteration,
              on_provider_error, reasoning) → co.Agent
   │
   │  ┌─ clear_coreouto_state()
   │  ├─ build_coreouto_provider(runtime.provider)      → co.register_provider
   │  ├─ build_coreouto_provider(subagent_provider)
   │  ├─ tools.registry.register_all()                   → Bash/Image/Video/Audio
│  ├─ parse_style + expand_prompt_tokens              → outo body + list[SubagentSpec] (token-expanded; nothing else is prepended)
   │  ├─ ROLE MODE: runtime.role picks the matching spec's prompt as the system prompt
   │  ├─ co.register_agent_preset("outo", …)               (ONE preset; BASE_TOOLS, + Computer when registered)
    │  ├─ co.register_hook(BEFORE_TOOL_CALL, _make_tool_call_logger(on_tool_call))
    │  ├─ co.register_hook(AFTER_TOOL_CALL, _make_tool_result_logger(on_tool_result))
    │  ├─ co.register_hook(ON_ITERATION, make_context_monitor(...))  ← asks for a summary at 80% (inbox, not compaction)
    │  ├─ co.register_hook(BEFORE_LLM_CALL, _make_alarm_hook(session, on_inbox_messages))   ← drains core/inbox.py
     │  ├─ co.register_hook(ON_ITERATION, _make_iteration_logger(on_iteration))
     │  ├─ co.register_hook(AFTER_LLM_CALL, _make_response_logger(on_response))
     │  ├─ co.register_hook(ON_THINKING, _make_thinking_logger(on_thinking))
     │  ├─ co.register_hook(ON_STREAM_TEXT / ON_STREAM_THINKING, _make_stream_logger(...))
     │  └─ co.register_hook(ON_PROVIDER_ERROR, _make_provider_error_logger(on_provider_error))
    │
    ▼
 run_chat(ChatOptions, sink=None) → str
   ├─ wrap sink in _RecordingSink (captures LoopEvents for the session turn)
   ├─ load history (if continue_session): session history dicts → co.Message.model_validate
    ├─ _run_turn_coro(_run_with_watchdog(agent, prompt, core_msgs, sink=..., cancel_event=...))
    │     ├─ agent.call() runs as a task; a 5s poll watches the contrib tracker states
    │     │    (activity / progress / live-messages — installed by build_runtime)
    │     ├─ silent > API_STALL_TIMEOUT_SECONDS and phase != "tool_call"
    │     │    → cancel task, sanitize live history, restart with resume prompt (max 3×)
    │     │    repetition verdict (checked FIRST) → cancel task, sanitize live history,
    │     │    restart with the [SYSTEM ALARM] text AS the user message (own 3× budget)
    │     ├─ cancel_event set → cancel task promptly, raise LoopCancelledError
    │     ├─ ON_ITERATION hooks → context monitor inserts ONE summary request at 80% (once per turn); emit progress LoopEvent
   │     ├─ LLM call → provider → response
│     ├─ AFTER_LLM_CALL hook → on_response(content, has_tool_calls) → LoopEvent
     │     ├─ ON_THINKING hook → on_thinking(text) → LoopEvent(kind="thinking")
     │     ├─ cross-process message arrived (spawn completion alarm, or a human
     │     │    interjection) → BEFORE_LLM_CALL inbox hook appends the joined text as
     │     │    ONE user message → LoopEvent(kind="alarm"|"user", detail="inbox:<id>")
     │     └─ other tool call?
   │          ├─ BEFORE_TOOL_CALL → _make_tool_call_logger bridges to on_tool_call closure
   │          ├─ handler(**args)
   │          └─ AFTER_TOOL_CALL → on_tool_result(name, result) → LoopEvent(kind="tool_result")
    ├─ on exception → finish turn as "interrupted", writing the transcript the
    │   model was last sent (record-only error event) → _dump_failure_diagnostics (re-raise)
    ├─ on BaseException (KeyboardInterrupt — the TUI's SIGINT; CancelledError;
    │   SystemExit) → STOP the still-running turn first (cancel event, cancel the
    │   turn future, bounded 2 s wait), THEN finish it as "interrupted" the same way
    │   and re-raise; the persister refuses history writes from then on
    └─ _finish_turn: history = Response.messages minus system (full rewrite);
       stamp the running TurnRecord done (assistant + recorded events)
```

---

## `core/events.py`

The sink layer — a tiny abstraction so the chat loop can emit progress/trace events without coupling to either the CLI (`rich.Console`) or the TUI (its own `TUIEventSink`, which turns events into painted rows). Introduced when the TUI was added so `run_chat` could drive both surfaces from the same code path.

- **`LoopEvent`** — dataclass with `actor: str` (always `"outo"` — plus `"provider"` / `"watchdog"` for synthetic events), `kind: str`, `text: str`, optional `tool_name`, optional `subagent_id` / `subagent_name` (**spawn bookkeeping, not actor identity** — they are copied off the drained inbox message's `meta`, and are `None` for `kind="user"` messages), optional `detail` (extra payload not shown by the CLI — the tool's primary argument on `kind="tool"`: Bash's full untruncated command, the media tools' file path, Computer's action; `continue_session` carries none since its header already names the dir — and `inbox:<id>` on drained inbox messages), optional `msg_ref` (`str(id(message))` of the live coreouto `Message` the event came from — the prune key for invariant 18). Kinds: `"tool"` / `"tool_result"` / `"response"` / `"thinking"` / `"context"` / `"error"` / `"wakeup"` / `"alarm"` / `"user"` / `"subagent_start"` / `"subagent_end"` (the last two survive only for old session files). `to_dict()`/`from_dict()` provide the sparse JSON form stored in session turns (optional fields are only serialized when truthy, so older session files load unchanged).
- **`EventSink`** — `Protocol`: `begin_working()`, `update_activity(text)`, `end_working()`, `emit_loop_event(event)`, `emit_final_answer(content, session_name)`, `emit_stream_delta(kind, text)`, `remove_events(msg_refs)`. `emit_stream_delta` is **transient and display-only** (`kind` is `"text"` or `"thinking"` — the `StreamKind` literal): deltas are incremental fragments of a message the model is still generating, never records. All four implementers must define it — hooks are global and there is no `__getattr__` delegation, so a missing method raises `AttributeError` on the first delta. `NullSink` is a no-op, `ConsoleEventSink` writes `text` deltas raw to stdout and `thinking` deltas on the prefixed `outo:thinking:`/`outo:thinking|` line-per-line lane (see below — the CLI is a streaming surface for both kinds), `_RecordingSink` forwards without recording, `TUIEventSink` coalesces into a live row. `remove_events(msg_refs)` is the display-prune entry point: it drops every recorded event carrying one of those `msg_ref`s, forwards to the wrapped sink (the TUI removes matching rows, the console prints a dim `[removed N corrupted messages from the record]` note), and is called **only** by the two removal sources (history repair + `sanitize_history`) — never by the summary hand-off, which changes sessions rather than editing history.
- **`NullSink`** — no-op implementation (used when `run_chat` is called without a sink).
- **`ConsoleEventSink`** — CLI implementation. Renders loop events as `{actor}: {text}` in `orange3`; `kind="thinking"` renders the **full** reasoning text as `{actor}:thinking: {text}` (dim); `subagent_start`/`subagent_end` render as a single-line preview (whitespace-flattened, 120 chars; `subagent_end` dim); `kind="tool_result"` is **ignored** (early return — the events exist for the TUI; CLI output stays byte-identical to the pre-tool_result behavior); `kind="alarm"` falls into the default branch and prints the whole alarm text as `outo: [SYSTEM ALARM - THIS IS NOT A USER MESSAGE] …`, since the user needs the result-file path in the transcript; runs a `rich.status` spinner updated by `update_activity`; writes the final answer as plain stdout followed by a `------finish------` marker.
- **`ConsoleEventSink.emit_stream_delta`** — the CLI's live-stream path (a pipe-friendly surface: a wrapper process reads the token stream off stdout as it arrives). `STREAM_TEXT` deltas are written raw to stdout (no actor prefix) and flushed per fragment, on a tty and on a pipe alike; `STREAM_THINKING` deltas go out on the **prefixed lane** — one prefixed physical line per line of the fragment (`THINKING_DELTA_PREFIX` / `THINKING_DELTA_PREFIX_UNCLOSED`, so a wrapper can tell reasoning from raw answer tokens and reassemble the fragment byte for byte): every line the fragment breaks after prints as `outo:thinking: <line>` (its newline is content), and a fragment NOT ending in a newline prints its final line as `outo:thinking| <line>` (the unclosed mark — that line's newline is framing only, never re-added by the reader), while one ending in a newline needs no extra line. A raw text line left open is closed first so a prefix always starts at column 0. The first delta of a message — either kind — stops a live spinner (`end_working`) — while tokens flow they are the liveness signal — and the spinner is not re-lit until the message completes: each iteration's `context` event (the message boundary; `thinking`/`response`/`tool` close it too) retires the stream state, hands the streamed text to `streamed_answer()`, and re-ignites the spinner for the next LLM call / tool execution. Duplicate prevention is entirely in-sink: a whole-text `response` event whose text equals what the tokens already wrote is not printed again, and a whole-text `thinking` event whose text equals the fragments already written on the prefixed lane is not printed again either (`_stream_thinking` accumulates until the boundary; a non-streaming turn's `response`/`thinking` render exactly as before), and `emit_final_answer` (or `cli/chat.py:_print_answer`, which holds the answer for the RUN) prints only the `------finish------` marker — plus one preceding newline when the stream left stdout mid-line — whenever the answer equals `streamed_answer()`; a differing or never-streamed answer prints in full. `quiet` suppresses the whole path (no output, no spinner interaction, no state), keeping `-a` / `--with-session` byte-identical.

---

## `core/chat.py`

### Module-level state

- `_tool_trace: list[dict]` + `_tool_trace_lock: threading.Lock` — last 5 tool calls observed this turn, used by failure diagnostics. Locked because tool handlers may run concurrently.
- `_LOGGABLE_TOOL_NAMES = ("Bash", "Image", "Video", "Audio", "Computer", "continue_session")` — the live tool set, one entry per tool registered by `tools/registry.py`, so every tool call a turn can make gets a readable `_short_arg_summary` in failure output instead of a raw `repr(args)`.
- `pending_responses` / `pending_thinking` / `turn_refs` — buffers created in `_run_chat_prepared` (see the dispatchers below). Since every actor is `outo`, each is keyed by `""`. `turn_refs` is the `str(id(assistant_message))` published by `ON_ITERATION` and read by the two tool dispatchers, which is why a call row and its result row always share one `msg_ref`.
- `_turn_loop` + `_turn_loop_lock` — the **persistent turn loop**: `_get_turn_loop()` starts ONE asyncio loop on a `miniouto-turn-loop` daemon thread (once per process; a closed loop is replaced), `_run_turn_coro(coro, *, on_future=None)` submits a turn to it with `asyncio.run_coroutine_threadsafe` and blocks on the result (an optional callback receives that future, so a `BaseException` in the caller can cancel the still-running turn) (the synchronous replacement for `asyncio.run`, so async clients created during a turn stay valid for the next one), and `shutdown_turn_loop(timeout=2.0)` cancels and awaits the loop's pending tasks then stops it — `atexit`-registered (every entry point: TUI, one-shot chat, delegated run) and idempotent; `run_tui`'s finally also calls it explicitly, so no "Task was destroyed but it is pending!" is printed over the restored shell.
- `_fail_console = rich.Console(stderr=True, soft_wrap=False, highlight=False)` — the stderr sink for failure diagnostics (written only when `ChatOptions.quiet_diagnostics` is False; the log file under `LOG_DIR` is written either way).
- Imports `EventSink, LoopEvent, NullSink` from `.events`.

### `ChatOptions`

```python
@dataclass
class ChatOptions:
    prompt: str
    session: str | None = None
    provider: str | None = None
    model: str | None = None
    style: str | None = None
    role: str | None = None           # ROLE MODE — the <name> tag body to run as
    subagent_provider: str | None = None
    subagent_model: str | None = None
    max_tokens: int | None = None
    temperature: float | None = None
    reasoning: str | None = None
    continue_session: bool = False
    cancel_event: threading.Event | None = None
    quiet_diagnostics: bool = False  # TUI: log file only, no stderr dump
```

Mirrors the CLI flags for `miniouto chat`. The CLI is responsible for translating `--name` → `session`, `--continue` → `continue_session`, etc. `role` is set **only** by `cli/chat.py` from `--role`, never by the TUI — see "Role mode" under `core/runtime.py`.

### `ToolCallArgsError(Exception)`

Raised when an LLM tool call arrives with non-dict or `None` arguments. This prevents the cryptic `TypeError: 'NoneType' object is not iterable` that would fire when coreouto calls `handler(**None)`.

### `run_chat(opts: ChatOptions, sink: EventSink | None = None) -> str`

The main entry point. `sink=None` defaults to `NullSink()`; either way the sink is wrapped in a `_RecordingSink` that captures every `LoopEvent` (for the session's turn record) before delegating. Steps:

1. Resolves a `RuntimeConfig` from settings + overrides.
2. Computes `provider_config` — `max_tokens` defaults to `get_max_output_tokens(runtime.model, runtime.provider_name)` so providers with low hard caps (Anthropic's 1024) don't truncate long tool calls (e.g. heredoc file writes). The `provider_name` argument scopes the modelslist lookup so we don't accept the first cross-provider match.
3. Builds the sink dispatchers (`_make_tool_call_dispatcher`, `_make_tool_result_dispatcher`, `_make_response_dispatcher`, `_make_thinking_dispatcher`, `_make_stream_dispatcher` ×2, `_make_iteration_dispatcher`, `_make_provider_error_dispatcher`, `_make_alarm_dispatcher`) plus the `on_iteration` / `on_history_repair` / `on_messages_removed` persistence bridges, and calls `build_runtime(..., on_inbox_messages=_make_alarm_dispatcher(sink))` to get a `co.Agent`.
4. Loads prior history if `continue_session=True` via `_load_coreouto_history` — session `history` dicts are validated back into `co.Message` objects; invalid entries degrade to plain text (media block lists are flattened via `_flatten_media_blocks`) but **keep `tool_call_id`/`name` for tool messages** so tool_use/tool_result pairing survives even unknown schema drift (without the id the provider 400s the whole request on resume).
5. Clears `_tool_trace`, runs the turn as `_run_turn_coro(_run_with_watchdog(agent, opts.prompt, core_msgs, sink=sink, cancel_event=opts.cancel_event, on_removed=sink.remove_events))` inside try/except — see the watchdog subsection below. `_run_turn_coro` replaces `asyncio.run`: the turn coroutine is submitted with `run_coroutine_threadsafe` to the process-wide **persistent turn loop** (`_get_turn_loop` — one long-lived asyncio loop on a daemon thread, created once and reused by every turn, because `asyncio.run()` created AND closed a fresh loop per call while the provider's httpx connection pool outlived that close, so the next turn tripped "Event loop is closed" deep in httpcore). `run_chat` stays synchronous (invariant 10) and blocks on the result; the CLI one-shot path is unchanged in behaviour (the loop simply lives until process exit). `shutdown_turn_loop(timeout=2.0)` cancels and drains every pending task on that loop and stops it — registered with `atexit` and also called from `run_tui`'s finally — so a pending task (the repetition supervisor's `Event.wait()` waiter, an in-flight provider call) is driven to completion instead of being garbage-collected with a "Task was destroyed but it is pending!" print over the restored shell. There is no subagent observer to install and no level to pass: one process supervises one `"outo"`. The whole prepared run is wrapped by `run_chat` in a `try/except` that calls `providers.clear_coreouto_state()` before re-raising: hooks are global and close over this turn's sink and persister, so a turn dying during resolve/build (a provider deleted mid-session, a malformed style) must not leave the previous turn's hooks registered against the new state.
6. On `LoopCancelledError` (the `cancel_event` was set), finishes the turn as `status="interrupted"` and re-raises WITHOUT `_dump_failure_diagnostics` — a user force-stop is a clean cancel, not a failure. On `LoopRepeatedError` (its own branch — a repeat is not a cancel) it records `repetition-stop: …` and follows the same interrupted/failure path. On any other exception, appends a record-only `kind="error"` LoopEvent (so a session reload shows why the turn ended), finishes the turn as `"interrupted"`, calls `_dump_failure_diagnostics`, re-raises. On a `BaseException` (`KeyboardInterrupt` — the TUI's SIGINT; `asyncio.CancelledError`; `SystemExit`) it stops the still-running turn FIRST (cancel event, cancel the turn future, bounded 2 s wait), writes the transcript the model was last sent, stamps the turn `interrupted` and re-raises — no error event, no diagnostics.
7. `_finish_turn`: on success rewrites the session `history` with `[_dump_message(m) for m in response.messages if m.role != "system"]` (media blocks flattened to text placeholders, tool pairing fields always preserved) and stamps the running `TurnRecord` done with `assistant` + recorded events. On a turn that ends WITHOUT a `Response` — a user stop, a repetition stop, any failure, and a `KeyboardInterrupt` (the TUI stops its chat child with SIGINT) — it writes the transcript the model was last sent instead of the last `ON_ITERATION` snapshot: `_interrupted_history` takes the live message list (`runtime.live_messages`, captured at `BEFORE_LLM_CALL`), runs `sanitize_history` on it (no dangling assistant tool call), and dumps it; with no live list the prompt is folded into the loaded history. That keeps a message the inbox hook drained after the last snapshot, and the turn's own prompt when no iteration completed, both of which `ON_ITERATION`-only persistence lost. A message still QUEUED at the interruption is not drained — it stays for the next wakeup or TUI poll. Persistence failures are swallowed — they must never mask the turn's outcome.
9. Calls `sink.emit_final_answer(response.content)`; returns `response.content`.

### Incremental persistence (`_TurnPersister`)

The session is written **throughout** the turn, not just at the end, so a force-killed process (SIGKILL, terminal close, hard crash) leaves a fully reloadable record instead of rolling back to the previous turn:

- `begin_turn` appends the turn as `status="running"` before the loop starts (and reaps stale running turns from dead writers).
- `_RecordingSink.on_event` → `update_turn_events` on nearly every loop event; `thinking`/`context` events are throttled to one write per 0.5 s, structural events flush immediately.
- The `ON_ITERATION` dispatcher additionally calls `persist_history`, which runs `sanitize_history` (drops the trailing assistant message whose tool calls have no results yet — ON_ITERATION fires before tool execution) and stores it via `update_history`. Written unconditionally — every run in this process IS the session's transcript.
- The `ON_ITERATION` snapshot is not the whole story: anything appended to the live list AFTER the last completed iteration (a message the inbox hook drained, the turn's prompt when no iteration completed) is only persisted when the turn ends without a `Response` — see `_finish_turn` above. Because such a transcript can end in a user message, the NEXT turn's prompt is folded into it (joined with a blank line) rather than appended — the same rule `_make_alarm_hook` applies, and never two consecutive user messages; the repetition ALARM folds too, ALARM-FIRST, so its header stays the first line of the merged message (a message the inbox hook drains keeps its own rule: folded after the trailing user message).
- Combined with the atomic `sessions.save` (tmp file + `os.replace`), the worst-case loss on SIGKILL is a sub-second thinking line.

### `_run_with_watchdog(agent, prompt, history, *, sink, cancel_event, states=None) -> co.Response`

Thin level-0 wrapper around `core/runtime.py:supervised_run` (see below): runs outo's `agent.call()` supervised, emitting `watchdog:` loop events (`kind="wakeup"`) on each restart, and wires the user's `cancel_event` into the fast path (ESC ESC hard-cancels even an in-flight LLM call within one 5 s poll — the hook-boundary cancel guard alone cannot interrupt one). Every attempt — the first call and the watchdog's restarts — goes through its `start` closure, which folds the prompt into a transcript that already ends in a user message (see `_finish_turn` above); a transcript-only resume and a fresh session pass straight through.

### `supervised_run(start, prompt, history, *, live_key, on_wakeup, cancel_event=None, states=None, restart_on_repetition=None, on_repetition=None, on_removed=None)` (`core/runtime.py`)

The stall watchdog, following coreouto `examples/27_wakeup.py` + `examples/28_resume_interrupted.py` (coreouto >= 0.11.1). `start(prompt, history)` creates one attempt's coroutine; `start(None, history)` must resume from a transcript alone. **There is no `level` parameter**: one process supervises one actor. That covers both a `chat`/TUI turn and a delegated `chat --role <tag>` run — a delegated run is a normal supervised turn in its own process, so it gets the same stall watchdog and the same repetition restart; what it does **not** share is the parent's event stream. `live_key` is `"outo"`. A 5-second poll (`WATCHDOG_CHECK_SECONDS`) reads the contrib tracker states installed by `build_runtime` (`activity_tracker_hook` + `loop_progress_hook` + a BEFORE_LLM_CALL live-messages capture keyed by actor — see `_register_watchdog_trackers`):

- **Stall wakeup** — when `activity.seconds_since_last_activity() > API_STALL_TIMEOUT_SECONDS` (30 min) AND `progress.phase != "tool_call"` AND no deeper supervisor is active (`_ACTIVE_SUPERVISORS`), the attempt task is cancelled, the actor's live message list is recovered via `sanitize_history` (drops system messages and any trailing assistant turn with unanswered tool calls — providers 400 on dangling tool calls), `on_wakeup` fires, and the call restarts **without a user message**: coreouto >= 0.11.1's `call(history=...)` sends the sanitized transcript exactly as declared and simply continues. If nothing is recoverable (wedged before the first LLM call), it starts over from the prompt — folded into the loaded history when one exists (the `start` closure's rule), sent on its own otherwise. Max `WATCHDOG_MAX_WAKEUPS = 3` restarts, then `LoopStalledError`.
- **Supervisor deferral** — a supervisor stays quiet while another supervisor is active (`_ACTIVE_SUPERVISORS`): the inner call's supervisor owns the silence and does the cancelling/restart in place. Harmless with one supervisor in practice; the registry survives so the check can be asserted rather than assumed.
- **Repetition restart** (`restart_on_repetition` = the actor key, `"outo"`) — checked **before** the stall test, because a looping model is *active*, not wedged, so the stall path would never fire for it. On a sticky verdict the attempt is cancelled, the live history sanitized, `on_repetition` fires, and the call restarts with the **alarm as the user message**: `start(alarm, history)`, or `start(f"{prompt}\n\n{alarm}", history)` when no transcript is recoverable (otherwise the task itself would be lost). `start` merges a prompt into a transcript that already ends in a user message instead of appending it — a stream-cut verdict leaves the transcript ending in the prompt, and two consecutive user messages are rejected by providers — and the alarm goes FIRST there, so `inbox.ALARM_HEADER` stays the first line of the merged message. The alarm is deliberately **not** routed through the inbox: a `drain()` by `_make_alarm_hook` would deliver the same text a second time. Budget: `REPEAT_MAX_RESTARTS = 3`, independent of `WATCHDOG_MAX_WAKEUPS`, then `LoopRepeatedError`. The deferral above does not apply to it — it is per-actor and only this supervisor consumes its own actor's verdict.
- `on_removed` is the display side of **both** restart paths: every `sanitize_history` truncation reports the discarded messages' refs there, so the record loses the events of a turn the resumed attempt no longer has. A stall keeps the answered prefix; a repetition restart keeps it plus the alarm. A discarded tail is a discard either way.
- **Phase exemption** — while `phase == "tool_call"` the watchdog stays quiet: tools carry their own bounds (Bash: `BASH_TIMEOUT_SECONDS`). A healthy nested agent keeps the global activity clock fresh through its own hook firings, so only a genuinely silent tool-free loop wakes a supervisor.

The SDK timeout (`API_STALL_TIMEOUT_SECONDS` on every provider constructor) + `TIMEOUT_ERRORS` rules catch hung HTTP requests; supervisors catch everything else (wedged between operations, deadlocked hook, ...). The resumed call's `Response.messages` is the sanitized transcript plus the new turns — no injected user message, so the persisted session history reads as one uninterrupted conversation.

### `LoopStalledError` / `LoopRepeatedError` (`core/runtime.py`)

`LoopStalledError` — raised when a supervisor exhausts its wakeups: the loop re-wedges within the stall limit every time, so something is deterministically wrong (e.g. a deadlocked hook). Surfaces through the normal failure-diagnostics path.

`LoopRepeatedError` — raised when the repetition budget is exhausted: the model kept repeating itself through every restart. A deliberate **sibling of `LoopStalledError`, not of `LoopCancelledError`** — a repeat is the model's own failure, never a user stop, so the cancellation branch must not swallow it. `core/chat.py:run_chat` has its own `except LoopRepeatedError` branch that records a `repetition-stop: …` error event, stamps the turn interrupted, and re-raises.

### `LoopCancelledError(Exception)` (`core/runtime.py`)

Raised by the cancel guard from a hook once the user's `cancel_event` is set. coreouto's hook `trigger` does not swallow exceptions, so it propagates out of the call and terminates the loop at the next hook boundary.

### `_actor_label() -> (str, str | None)`

Kept as the single place that answers "who is speaking"; it now always returns `("outo", None)`. The ContextVars it once read (`_SUBAGENT_DEPTH` / `_SUBAGENT_NAME` / `_SUBAGENT_ID`) are **deleted** along with in-process jobs — a spawned run is a separate process, so there is nothing in this address space to attribute. The dispatchers still call it rather than hardcoding the string, so the actor plumbing stays uniform.

### `_make_tool_call_dispatcher(sink: EventSink)`

Builds the `on_tool_call(name, arguments)` closure passed to `build_runtime`. For each tool call:

1. Validates `arguments` is a dict via `_validate_tool_call_args` (raises `ToolCallArgsError` otherwise).
2. Computes actor + subagent id via `_actor_label()`.
3. Feeds the repetition detector (`note_tool_call`) **before any skip branch** — a model re-issuing the same call forever must trip. Appends to `_tool_trace`.
4. Emits a `LoopEvent(kind="tool", text=f"{name} {preview}", subagent_id=sid)` and updates the spinner activity. The event also carries `detail` = the tool's **primary argument, verbatim** (`_TOOL_DETAIL_ARGS`): Bash's `command` (full, no newline flattening), the media tools' `file_path`, Computer's `action` — for sinks that want the raw input (the TUI's expanded boxes). `continue_session` is deliberately absent: its header already names the summary dir and its badge-less legacy layout would print it twice.

Carries the per-actor `msg_ref` from `refs` (published by the iteration dispatcher), so the row and its result are pruned together.

### `_make_tool_result_dispatcher(sink: EventSink)`

Builds the `on_tool_result(name, result)` closure wired into coreouto's `AFTER_TOOL_CALL` hook (via `_make_tool_result_logger`), where `result` is coreouto's `ToolResult` (`.content`, `.blocks`, `.is_error`, `.flatten_text()`). For each tool result:

1. Emits for every tool (`Bash` / `Image` / `Video` / `Audio` / `Computer` / `continue_session`).
2. `text = result.flatten_text()`, prefixed with `"error: "` when `result.is_error` (the convention the TUI keys on), truncated to 4000 chars with a `"\n… [truncated]"` suffix when over.
3. Emits `LoopEvent(kind="tool_result", text=text, tool_name=name, subagent_id=sid, msg_ref=refs.get(sid or ""))` with the current actor/subagent id via `_actor_label()` — the **same** `msg_ref` the `tool` event carries, which is what keeps a removed message from orphaning its result row. The CLI's `ConsoleEventSink` ignores this kind; it exists so the TUI can display tool return values.

If the dispatcher was built with `on_handoff`, and this tool result left a pending `summary.pending_handoff()`, it calls `on_handoff()` — that is how the summary hand-off ends the loop cleanly.

The whole body is wrapped in `try/except Exception` — a sink failure here must never break the agent loop.

### `_make_thinking_dispatcher(sink: EventSink)`

Builds the `on_thinking(thinking)` closure wired into coreouto's `ON_THINKING` hook. The text is **stashed** per actor and flushed by `_make_iteration_dispatcher` — coreouto fires `ON_THINKING` *before* it appends the assistant message, so there is no message to stamp a `msg_ref` with at that point. Repetition counting still runs here, at the earliest possible moment; only the display is deferred.

### `_make_response_dispatcher(sink: EventSink, pending: dict)`

Builds the `on_response(content, has_tool_calls)` closure. When `has_tool_calls` is true (intermediate LLM response that triggers a tool call), the text is **stashed in `pending`** (keyed by actor: always `""` now) instead of being emitted immediately — coreouto fires `AFTER_LLM_CALL` *before* `ON_THINKING`, so an immediate emit would place the model's text above its own thinking row. The stash is flushed by `_make_iteration_dispatcher` (below), which `ON_ITERATION` guarantees runs after `ON_THINKING` — every sink therefore sees `thinking` → `response` in that order. The stashed tuple carries the actor captured at stash time.

### `_make_stream_dispatcher(sink: EventSink, kind: StreamKind)`

Builds the `on_stream_delta(delta)` closure wired into coreouto's `ON_STREAM_TEXT` / `ON_STREAM_THINKING` hooks, which fire **once per incremental fragment** (not the accumulated text) whenever the provider streams. It calls `sink.emit_stream_delta(kind, delta)` — a display-only path (the CLI writes `text` deltas straight to stdout; see `ConsoleEventSink.emit_stream_delta` above) — and in addition feeds `repetition.note_stream_delta(actor_key, delta)` and the turn's `_PartialStreams` (the verbatim text of the message in flight, which the force-stop records as a truncated answer). Stream feeding is what catches a model repeating inside **one** never-ending answer, whose boundary is the call returning, minutes later; the detector buffers the unfinished tail and counts each *completed* segment, sharing one splitter with the whole-message path so nothing is double-counted. A cross-process (`--bg`) run has no hooks left once its turn ends — its deltas never reach this sink at all.

### `_make_alarm_dispatcher(sink: EventSink)`

Builds the `on_inbox_messages(messages)` callback that `runtime._make_alarm_hook` forwards drained inbox messages to (wired in as `build_runtime(on_inbox_messages=…)`). The hook has **already** put each drained text into the model's live message list; this only records it: one `LoopEvent(actor="outo", kind=message.kind, text=message.text, subagent_id=message.meta.get("id"), subagent_name=message.meta.get("role"), detail=f"inbox:{message.id}")` per message. `kind` mirrors the inbox kind (`"alarm"` / `"user"`), the actor is `outo` because the message is outo's own next input rather than a spawned process speaking, and `subagent_id`/`subagent_name` are **spawn bookkeeping** carried over from the message's `meta` — both `None` for a human interjection. `detail="inbox:<id>"` is the optimistic-row suppression key: a message typed into the TUI mid-turn is rendered immediately, and this matching event is dropped rather than rendered twice.

### `_make_iteration_dispatcher(sink: EventSink, pending, pending_thinking, refs)`

Builds the `on_iteration(*, iteration, messages, response, **kwargs)` closure. `ON_ITERATION` is where the turn's message identity becomes available: coreouto appends the assistant message and only then fires this hook, so `messages[-1]` IS the message every event of this iteration came from. Its `str(id(...))` is published into the per-actor `refs` slot and stamped as `msg_ref` onto everything flushed here — the stashed thinking and response text, and the progress line. The tool dispatchers read the same slot, which is why a `tool` event and its `tool_result` always share one ref and are pruned together. Flush order per iteration is thinking → response → context (net display order); the context monitor lives separately in `core/context.py`, registered as a second `ON_ITERATION` hook. This dispatcher also feeds the phrase detector (`_note_repetition_text`) on the whole response text.

### `_make_provider_error_dispatcher(sink: EventSink)`

Builds the `on_provider_error(*, status_code, error_message, reaction, reaction_message, **kwargs)` closure wired into coreouto's `ON_PROVIDER_ERROR` hook. Emits a `LoopEvent(actor="provider", kind="error", text="HTTP {code} → {reaction}: {message}")` for every rule-matched provider error, and switches the spinner activity to `"provider retry"` for retry reactions. This is the only surface for rule-matched errors — they no longer raise out of the turn (see `core/error_rules.py` below), so without this hook a retry storm or a 401 would be invisible.

### `_dump_failure_diagnostics(exc, session_name, *, quiet=False)`

Two sinks, one content. `_failure_diagnostic_lines(exc)` builds the report as
`rich.text.Text` lines (so an error message containing markup is never parsed);
`_append_failure_log` writes it to `LOG_DIR/failure-<session>.log` — timestamped,
appended, and **always**, whether or not a TUI is up. `quiet` (the TUI's
`ChatOptions.quiet_diagnostics`) suppresses only the second sink, `_fail_console`
on stderr, because a TUI owns the terminal's alternate screen and a traceback
written there paints over the frame it composes.

The report itself is unchanged:
- `✗ {type(exc).__name__}: {exc}` with a red prefix.
- A "Last tool call before failure" header followed by the last 5 traced tool calls (or a "No tool call observed" notice).
- For known tools, a one-line summary via `_short_arg_summary`; otherwise `repr(args)[:160]`.
- A full traceback via `traceback.format_exc()`.

`_append_failure_log` is best-effort: an `OSError` (read-only home, missing
directory) yields `None` instead of raising, so the failure path never turns one
error into two. A session name is squashed to `[A-Za-z0-9._-]` before it becomes
a filename, so a name carrying `/` cannot escape `LOG_DIR`.

Then re-raises so the caller (`chat_cmd`, or the TUI's chat child whose stderr the wrapper reads) can handle or propagate.

### `_short_arg_summary(name, args)`

Per-tool one-liner:

| Tool | Format |
|---|---|
| `Bash` | joined command, no length cap (literal `\n` → space) |
| `Image` / `Video` / `Audio` | just the path |
| `continue_session` | `args["summary_dir"]`, or `?` |
| (other) | `str(args)[:120]` |

---

## `core/context.py`

### Constants

- `CONTEXT_SUMMARY_TRIGGER_PCT = 80` — the measured context usage (%) at which the model is **asked** to summarize. Deliberately late: the remaining window is still enough to write the summary documents and hand off, which is the only thing left that needs context.
- `SUMMARY_SOURCE = "context"` — the `source` stamped on the injected request, so a receiver can tell a context trigger apart from a delegated run's completion alarm.
- `DEFAULT_MAX_OUTPUT_TOKENS = 16384` — hard floor. Rationale: Anthropic defaults to 1024 if you don't set it explicitly, silently truncating long tool-call outputs (e.g. file writes).
- There is no ceiling. The previous `MAX_OUTPUT_TOKENS_CEILING = 16384` was a defense against a legacy `lcw-api.blp.sh/context-window` endpoint reporting inflated theoretical streaming caps; modelslist reports accurate per-request non-streaming caps so the clamp is no longer needed.

### `_fetch_model_caps(model, provider_name=None) -> dict[str, int]`

Calls `modelslist.get_model(model, provider_name)`. Reads `info["context_window"]` and `info["max_output_tokens"]` from the dict `get_model` returns — the adapter has already mapped modelslist's `context_length` → `context_window` and `top_provider.max_completion_tokens` → `max_output_tokens`. On any exception (network, JSON, etc.) it returns an empty dict **without caching it** (fail-soft, never raises) — caching that empty dict would pin the key to "no caps" (compaction off, 16K floor) for the life of the process off a single network blip. A successful answer IS memoized in the module-level `_MODEL_CACHE`, including a genuinely empty result ("modelslist answered, no info for this key"). That cache has **no TTL** (unlike `modelslist._CACHE`'s 300 seconds); `clear_model_cache()` drops it.

### `get_context_window(model, provider_name=None) -> int | None`

Returns the model's context window in tokens, or `None` if unknown. Passing `provider_name` scopes the modelslist lookup (recommended — otherwise `get_model` walks every provider slug and returns the first id match, which may be another provider's model with different caps).

### `get_max_output_tokens(model, provider_name=None) -> int`

Resolution order (highest wins):
1. Per-provider `max_output_tokens` override (set via the TUI custom-model editor; read fresh each call by `_provider_caps_override`).
2. `caps["maxOutputTokens"]` (from modelslist's `top_provider.max_completion_tokens`).
3. `caps["contextWindow"]` (fallback proxy).
4. `DEFAULT_MAX_OUTPUT_TOKENS` (16K hard floor).

No ceiling clamp. See `docs/modelslist.md` for the caps rationale.

### `make_context_monitor(*, model, session, provider_name=None) -> Callable | None`

Builds the single `ON_ITERATION` hook that **asks** for a summary at the threshold. There is no compaction and no second LLM: nothing here rewrites the transcript.

- `build_runtime` builds a fresh monitor per turn (the same lifecycle as the watchdog trackers), so "fires at most once" is per turn with no module-level state to reset.
- Returns `None` (no hook at all) when the window size or session name is unknown — a threshold needs a denominator, and inventing a window would fire the request at an arbitrary moment.
- `hook(*, messages=None, response=None, **_kwargs)`:
  1. `_tokens_used(response, messages)` measures occupancy, best-effort: `response.usage.prompt_tokens` → `usage.total_tokens` → `_estimate_tokens` (chars / 4 over the live messages, including tool-call arguments). `None` (no message at all) → stay silent.
  2. `pct = used * 100 // window`; below `CONTEXT_SUMMARY_TRIGGER_PCT` it returns.
  3. At the threshold it sets the one-shot flag and does exactly one thing: `inbox.insert(session, build_summary_request(...), kind=inbox.ALARM_KIND, source=SUMMARY_SOURCE)`. The insert runs under `contextlib.suppress(Exception)` — a broken inbox must not take the turn down; the request is a courtesy, not part of the loop's contract.
- Delivery rides the existing `BEFORE_LLM_CALL` inbox hook, which is what makes the request **recorded, replayed and rendered** exactly like any other alarm rather than a private side channel.

---

## `core/summary.py`

The explicit summarization contract — pure vocabulary, no disk, no provider, no registry.

### The two pinned messages

Both texts are part of the model-facing contract, so they are literals with only the `{...}` values substituted. They share the harness's standard alarm header, `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]` (`core/inbox.py:ALARM_HEADER`), followed by one message-specific line: the context-budget reading for the request, the "continue the previous work here" note for the continuation.

- **`SUMMARY_REQUEST_HEADER_TEMPLATE`** = `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]`, then `Context budget: {pct}% of this session's window is consumed ({used}/{window} tokens). Explicit summarization is required now.`
- **`CONTINUATION_HEADER`** = `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]`, then `New session opened from a summary — continue the previous work here.`

### `summary_dir_for(session) -> Path`

`<INVOCATION_CWD>/.miniouto/summary/<session>/`. **Project-local, not under `~/.miniouto/`**: a summary is a project artifact, meant to be read, reviewed and committed with the work it describes. Raises `ValueError` on an empty session name.

### `build_summary_request(*, session, pct, window_tokens, used_tokens, summary_dir) -> str`

The message asking the model to summarize before its context runs out. Sections, in order:

1. the header + the context-budget line (`Context budget: {pct}% ... Explicit summarization is required now.`), whose token parenthetical (`{used}/{window} tokens`) is dropped rather than rendered with a hole when either figure is `None`;
2. the current situation — the token figures (window / used);
3. **WHY SUMMARIZE** — the remaining window isn't enough to finish, and *this harness does not summarize implicitly*: you write the summary yourself, as files;
4. **HOW TO SUMMARIZE** — (1) `mkdir -p <summary_dir>` via Bash, (2) write documents per `SUMMARY_FORMAT_SPEC`, (3) the bar: reading only that folder must be enough to continue;
5. **AFTER SUMMARIZING** — call `continue_session(summary_dir="<dir>")`; the current conversation ends there and a new session continues from the summary; a delegated run's alarm-session / result-file contract is carried over automatically;
6. **IF YOU SKIP THIS** — skipping it fails at the context limit or loses earlier content, repeats work, or reverses settled decisions.

### `SUMMARY_FORMAT_SPEC`

The document layout, embedded verbatim: `./.miniouto/summary/<session>/` holding `00-overview.md` (required) plus any number of `NN-<topic>.md` (optional). The overview has **seven** sections: `## 1. Background & Goal (Why)` / `## 2. Current State (What)` / `## 3. Key Decisions & Rationale (Decisions)` / `## 4. Next Work (Next)` / `## 5. Gotchas & Verification (Gotchas & Verify)` / `## 6. File Map (File map)` / `## 7. Original Brief & Contract (Brief & contract)`.

### `build_continuation_message(*, new_session, from_session, summary_dir, contract=None) -> str`

The message that opens the NEW session: the shared header + "New session opened from a summary — continue the previous work here.", `Current session: <new_session>`, the summary folder, **WHAT TO DO** (read every document, `00-overview.md` first; continue `from_session`'s work), **SESSION IDENTITY** (the new name is current; the old name is only the work's origin, and must not be copied into new `--alarm-session` / `--session` commands or override the freshly expanded dynamic prompt tokens), the **CAUTIONS** (the summary is a record of the past — verify against the code; the conversation was **not** carried over; follow its "Next Work" order; check files and test state before starting; keep updating the summary as you go) and **RECOMMENDED**. When `contract` is present, a **DELEGATION CONTRACT (carried over)** block appends one line per present key — role/style share an identity line, alarm session / result file get their own — and states that the contract must be completed in this session.

### Hand-off state and the run contract

- `Handoff` — frozen dataclass: `new_session`, `from_session`, `summary_dir`. Plus `request_handoff(...)` / `pending_handoff()` (peek) / `consume_handoff()` (read + clear) / `clear_handoff()`, guarded by a module lock. In-process by design: a delegated run is its own process, so nothing here has to survive the turn.
- `set_run_contract(*, session, role=None, style=None, alarm_session=None, return_path=None)` / `get_run_contract()` (returns a copy) / `clear_run_contract()`. Empty values are dropped, so a plain outo run clears the slot instead of recording a blank block. `cli/chat.py:_register_run_contract` publishes it before the turn; the `continue_session` tool reads it so the hand-off can restate what the run owes its caller.

---

## `tools/continue_session.py`

`continue_session(summary_dir: str) -> str` (sync, in `BASE_TOOLS`, so outo and every delegated role run have it). The only way a session changes.

1. `_resolve` turns a relative path into `INVOCATION_CWD / path` (`~` expanded, `.resolve()`d) and validates it is an existing directory holding at least one `*.md`. **Anything else** — empty, missing, not a directory, no markdown — returns the reason as the tool result (never an exception), so the model can write the documents and retry. It deliberately does *not* judge whether the summary is *good*: only the session that reads it can.
2. `_mint_session` produces `cont-<YYYYMMDD-HHMMSS>-<6hex>`.
3. `inbox.insert(new_session, build_continuation_message(...), kind=inbox.ALARM_KIND, source="summary", meta={"from": from_session})`.
4. `summary.request_handoff(new_session, from_session=..., summary_dir=str(directory))` — the entry layer consumes this; the loop layer never does.
5. `_ack` tells the model the session's conversation is over, names the new session and folder, repeats that a delegation contract travelled along, and ends with "do no more work here, end your turn".

### The hand-off, end to end

1. **The loop layer stops, it does not move.** `run_chat` passes a `_StopOnHandoff` (a `threading.Event` subclass whose `is_set()` ORs the caller's cancel event with its own hand-off flag) as the turn's `cancel_event`, so `build_runtime`'s cancel guard sees it like any user stop. The `LoopCancelledError` is then **re-classified at the call site**: if `summary.pending_handoff()` is set, the turn is stamped `status="done"` with a final answer naming the summary folder and the new session, the incrementally persisted history is kept, and **the hand-off stays pending** — only the entry layer can move a conversation.
2. **The entry layer moves it.** `cli/chat.py:_run_handoffs` checks `pending_handoff()` after each turn; `_apply_handoff` switches `opts.session` and re-registers the run contract under the new session. The next turn passes that name directly into runtime resolution. A plain run publishes the new name for later unnamed `-c` wakeups; a delegated guest does not update `settings.session`. It first closes the OLD conversation **on disk** — `_persist_handoff_marker` appends a trailing display turn holding one `handoff` event, so a reader that reloads the file (the TUI, a wrapper, plain viewing) sees the transition where it happened instead of a transcript that stops mid-work — then prints `handoff_marker` (`------summary → <new>------` + `summary: <dir>`) followed by `------<new>------`. The continuation message is already waiting in the new session's inbox, so a one-shot drain (`_continuation_prompt`) turns it into the next prompt — and rebuilds it from `core.summary.build_continuation_message` plus the run contract if that drain came back empty. The same run continues; this is the ONE loop inside `run_turn_chain`, and it is not a wait on anything external.
3. **`HANDOFF_MAX_TRANSITIONS = 5`** bounds the chain (`summary → cont-1 → cont-2` …); past it the chain warns, naming the session and the summary folder, and stops.
4. **The TUI follows the same transition from outside the CLI.** `ChatTUI._apply_handoff` — triggered by the marker pair on the chat child's stdout — mounts the marker as a system row in the **old** conversation, re-pins the new session, and lets the 1 s inbox poll auto-deliver the continuation. The on-disk marker record is the CLI's `_persist_handoff_marker` above; the TUI writes nothing.
5. **The post-step reports the session it ended in.** `ChainState.session` is what the alarm's `Session:` line, the result file's name and a `--bg` marker's `session` field use; `_handoff_note` (`Continued from: <old> (summary: <dir>)`) is added to the alarm and, as a trailing `---` section, to the result markdown — which still leads with the answer.

---

## `core/error_rules.py`

Single source of truth for the provider-level `error_handling` lists (coreouto >= 0.10). coreouto 0.10 replaced agent-level `retry_intervals` (removed, along with the `ON_RETRY` hook) with per-provider `list[ErrorRule]` matching: each rule matches a provider exception by `status_code` (or google-genai's `.code`) plus an optional `content_contains` substring of the rendered error (first match wins) and reacts with one of:

| Reaction | Loop behavior |
|---|---|
| `retry` | Sleeps `retry_after * retry_backoff^attempt`, up to `retry_max` attempts, then re-raises. Fires `ON_PROVIDER_ERROR` before EACH attempt and re-calls `provider.create()` with the current messages — this is what makes in-place history repair possible |
| `terminate` | Ends the loop with `Response(stop_reason="failed", content=rule.message)` |
| `tool_result` | Appends an `is_error=True` tool result to the last assistant tool call so the model self-corrects. **Not used by these lists** — see below |
| `user_message` | Injects `rule.message` as a user message and continues |

Why no `tool_result` reaction: a 400/422 about tool calls means the poison is IN the request history, so appending a synthetic result and resending the same payload loops forever (coreouto `examples/29_malformed_tool_call.py` — each repetition also piles a duplicate result onto the same tool call, its own 400 reason). These lists use `reaction="retry"` (retry_max=3, zero delay) for every tool-call 400/422 instead, paired with `core/runtime.py:_make_history_repair_hook` — the hook fires before each retry attempt and repairs the live message list in place (pair/dedupe first, then cut one suspect turn per attempt), so the retry actually reaches the model. If all repair passes fail, the exception raises and the turn ends.

`default_error_handling(api_format)` returns the per-format list; the lists mirror coreouto's own recipes (examples 18-20 in the coreouto repo), tuned to each SDK's exception hierarchy:

- **openai / openai-response** — shared list built on `contrib.error_presets.COMMON_HTTP_ERRORS` (429/500/503 retry, 401/403 terminate) plus 400 splits (`context_length_exceeded` → terminate; `invalid_schema`/`tool` → retry+repair), 404+model → terminate, 422 → retry+repair.
- **anthropic** — adds the Anthropic-specific 529 overload retry and 413 terminate; 400+context → terminate; 400+tool → retry+repair; 422 → retry+repair.
- **google** — google-genai collapses all 4xx into `ClientError`, so the 400 rules split by `.status`-enum substrings (`tool`/`safety`/`precondition`) ahead of a generic 400 → retry+repair fallback, plus 404 → terminate. Ordering matters — the specific matchers precede the fallback.
- **all formats, last entries** — coreouto's `TIMEOUT_ERRORS` preset (coreouto >= 0.11): matches the SDK timeout exceptions raised by the per-request stall timeout (`API_STALL_TIMEOUT_SECONDS = 1800`, `core/providers.py`) by `exc_type` (MRO class names — `APITimeoutError` for openai/anthropic, `TimeoutException`/`TimeoutError` for google's httpx) and retries with backoff. This retry is the HTTP-level stall **wakeup**: a hung request is aborted by the SDK and coreouto re-issues it instead of the turn dying silently. It stays last so the specific status-code rules above always win. Anything the SDK timeout can't catch (a loop wedged outside an HTTP request) is covered by the watchdog in `core/chat.py:_run_with_watchdog`.

The stall timeout itself is wired through the coreouto >= 0.11 provider constructor `timeout` parameter (seconds) in `_instantiate` — coreouto forwards it to the SDK client and handles google's millisecond `HttpOptions` conversion internally. Semantics are the SDKs' httpx-level timeout: a request dies only when no bytes arrive for 30 minutes — an actively streaming response is never cut. There is deliberately no hard *total*-duration cap; coreouto offers no asyncio-level cancellation point inside `provider.create` (the watchdog cancels from OUTSIDE the call instead).

Rule-matched errors **do not raise** — they surface via the `ON_PROVIDER_ERROR` hook (forwarded to the sink as `provider:` loop events by `_make_provider_error_dispatcher`). Unmatched errors (e.g. network failures with no `status_code`) propagate to `_dump_failure_diagnostics` as before.

---

## `core/providers.py`

### `SUPPORTED_FORMATS`

```python
SUPPORTED_FORMATS = ("openai", "openai-response", "anthropic", "google")
```

Whitelist of `Provider.api_format` values. Validated by `cli/provider.py:add_custom` and by `_instantiate`.

### `DIALECT_TO_FORMAT` / `CatalogDialect`

```python
DIALECT_TO_FORMAT = {
    "openai": "openai",
    "openai-responses": "openai-response",
    "anthropic": "anthropic",
    "google": "google",
}
```

Maps a modelslist `formats[].format` id onto a coreouto `api_format`. `typesafe` is deliberately absent — it is not an LLM wire protocol coreouto can host. `CatalogDialect(dialect, api_format, base_url, confidence="supported")` is the frozen record of one hostable endpoint.

### `catalog_compatibility(catalog_provider) -> list[CatalogDialect]`

Reads the provider's `formats` array and returns one `CatalogDialect` per hostable entry, **in the catalog's advertised priority order**, skipping unmapped formats, non-string/empty `baseUrl` values and duplicate dialects.

### `resolve_catalog_dialect(catalog_provider) -> CatalogDialect | None`

Returns the first entry of `catalog_compatibility` — modelslist's own order decides, miniouto does not second-guess it — or `None` when nothing is hostable. There is no `supported`/`likely` confidence tier any more; `confidence` is always `"supported"`.

### `add_provider_from_catalog(catalog_provider, *, api_key, default_model="", reasoning_effort=None) -> Provider`

Builds a `storage.providers.Provider` from modelslist metadata + a user-supplied API key: `name` is the catalog `slug`, `source=SOURCE_MODELSLIST` (`"modelslist"`), and the selected format supplies `api_format`, `base_url` (verbatim) and `catalog_dialect`. `reasoning_effort` is stored verbatim (see step 11 of `build_runtime`). Raises `ValueError` when the provider has no hostable format or no usable `slug`. Used by `cli/provider.py:add_cmd` (catalog add) and the TUI catalog flow `cli/tui/modals.py:_catalog_add_flow`.

### `build_coreouto_provider(provider: Provider) -> None`

Validates `api_format`, instantiates the right coreouto class via `_instantiate`, and calls `co.register_provider(provider.name, instance)`. The instance is constructed with `api_key=provider.api_key or None` and `base_url=provider.base_url or None` (Google wraps `base_url` in `http_options={"base_url": ...}` instead).

### `_instantiate(api_format, api_key, base_url)`

Lazy `import` of each provider module (avoids loading all four SDKs at startup). Raises `ValueError("Unsupported api_format: …")` for anything not in `SUPPORTED_FORMATS`. Every instance is constructed with `error_handling=default_error_handling(api_format)` (see `core/error_rules.py`), so outo and subagent providers share the same retry/terminate behavior.

### `clear_coreouto_state()`

Wipes four coreouto globals: `clear_providers()`, `clear_agent_presets()`, `clear_tools()`, `clear_hooks()`. Called at the start of every `build_runtime` to make the function idempotent across CLI invocations (the process is long-lived for TUI mode).

### `reset_subagent_registration()`

Docstring: *"Remove stale registry entries left over from a prior run."* Body is a single `with contextlib.suppress(Exception): co.clear_tools()` — a defensive "never let a stale tool registration break a run" guard. Since delegation is a separate `chat` process (not an in-process tool registration), nothing in the current code path calls it; the real reset is `clear_coreouto_state()` at the top of every `build_runtime`.

### `provider_kwargs(provider_config, passthrough)`

Helper that bundles the two dicts under the keys coreouto's `AgentConfig` expects. Defined but currently unused in the main code paths; `build_runtime` does its own merging.

---

## `core/inbox.py` — the cross-process message inbox

A session's inbox is `inbox/<session>/`, one JSON file per pending message. It is the durable hand-off from a detached `chat --bg` process back to the session that launched it: writer and drainer are separate OS processes, so the channel has to survive the writer exiting.

| Symbol | Purpose |
|---|---|
| `ALARM_HEADER = "[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]"` | First line of every completion alarm; the single source of truth shared with `repetition.alarm_text`, `cli/chat.py`, and the TUI |
| `ALARM_KIND = "alarm"` / `USER_KIND = "user"` / `VALID_KINDS` | Both kinds are **user messages** to the model; `alarm` is a system announcement, `user` a human/script interjection |
| `MAX_INBOX_MESSAGES = 200` / `MAX_TEXT_CHARS = 100_000` | Prune bound and per-message text cap |
| `InboxMessage` | Frozen `(id, kind, text, ts, source, meta)`; `id` is the filename stem |
| `inbox_dir(session)` | `INBOX_DIR / session`; a blank name is a `ValueError` |
| `insert(session, text, *, kind, source, meta) -> str` | Validate → write `<id>.tmp` → `os.replace` into place → `prune`; returns the id |
| `drain(session) -> list[InboxMessage]` | `listdir → read → unlink`, oldest first; unlinks only after a successful parse; **follows the redirect chain** — `resolve_redirect` first, then every session on the chain drained and deduped by id (a summarized session's queued messages are delivered, not stranded) |
| `pending_count(session)` / `prune(session, keep=200)` | Count files / delete the oldest beyond `keep` |
| `_read_one` / `_quarantine` | Parse one file; on corrupt content rename it `<stem>.bad` and skip — **never raises** |

Two rules follow from the file-per-message shape:

1. **Insert-vs-drain is safe by construction.** A writer never appends to a file somebody else is reading — it creates its own file and renames it atomically — so a drainer sees a message either not at all or complete. An append-only `.jsonl` could not offer this: consuming it needs a lock held across the read while the writer waits on it.
2. **One consumer per session, deliberately.** Nothing serializes two *drainers*: whichever process lists the directory first unlinks the file and the other never sees it. Two live processes bound to one session would steal each other's messages — isolate them with a distinct `MINIOUTO_HOME` (or session name) instead of adding a locking protocol here.

Delivery is at-least-once (the unlink happens after the parse, so a crash re-delivers rather than drops).

## `core/spawn_state.py` — liveness markers for detached runs

`miniouto chat --bg` detaches a real OS process, so an in-memory job registry inside the launching process cannot tell another process whether that run is still going to alarm it. One JSON marker per run under `spawn-logs/<id>.json`, next to the run's stdio log, is that signal.

| Symbol | Purpose |
|---|---|
| `SpawnMarker` | Frozen `id`, `alarm_session`, `session`, `started`, `role`, `style`, `return_path`, `status` (`running`/`done`/`error`/`stopped`), `finished`, `log`, `pid`, `pid_start_time` (Linux `/proc` field 22); `to_payload()` writes exactly those keys |
| `write_marker(marker)` | Atomic write (tmp + `os.replace`), returns the path |
| `finish_marker(job_id, status, *, finished=None)` | Stamp a terminal status; idempotent, no-op when the marker is absent |
| `process_start_time(pid)` | Linux `/proc/<pid>/stat` field 22 (starttime in clock ticks since boot), parsed after the LAST `)` (so a `comm` with spaces/parens cannot shift it); `None` on non-Linux, unreadable procfs, or a pid that no longer exists. A zombie's start time IS still readable — this answers identity, never liveness |
| `is_pid_alive(pid)` | Liveness probe. `None` → alive (unknown is never a dropped waiter). Otherwise `os.kill(pid, 0)`: success → alive, `PermissionError` → alive (another user's process), any other `OSError` → gone. One correction when the probe succeeds: a pid that exists but has no running thread (a zombie) is DEAD — see `_has_running_thread` |
| `_has_running_thread(pid) -> bool \| None` | The zombie correction, decided from the THREADS and never from the leader alone: every `/proc/<pid>/task/<tid>/stat` is read, a thread whose state (field 3) is `Z`, `X` or `x` is dead, and the process is alive as soon as ONE thread is not. `None` = unknown (no `/proc`, an unreadable task directory, or not one readable thread stat), and the caller then keeps the `os.kill` answer |
| `process_matches(pid, start_time)` | Identity check: `pid` alive AND (when `start_time` is recorded) the current start time equals it. A `None` recorded start time falls back to legacy `is_pid_alive(pid)`; a live pid with an unreadable current start time counts as alive |
| `marker_is_live(marker)` | `process_matches(marker.pid, marker.pid_start_time)`, plus a 120 s pre-spawn grace (`PRE_SPAWN_GRACE_SECONDS`) for a legacy `pid=None` marker written before `Popen` |
| `pending_spawns(session) -> list[SpawnMarker]` | Every marker of `session` still claiming `running` AND passing `marker_is_live`, sorted by id. Pure filter — writes nothing |
| `settle_dead_markers()` | Best-effort, idempotent: rewrites dead/recycled/stranded `running` markers to `error` with a `finished` timestamp. Called from `miniouto status` and `miniouto session status`, never from the pure filters |
| `read_marker(path)` | Parse one marker (missing `pid_start_time` reads as `None`); missing or corrupt content yields `None`, never a raise |

A monitor's whole rule is `pending_spawns(session)` — non-empty means "something may still write an alarm into this session's inbox". Nothing inside `miniouto chat` waits on it: a run answers its prompt, prints one `------finish------` and exits, and the queued alarm is delivered by the next wakeup (`chat --alarms -c`, the TUI's poll, or — since automatic wake exists — the wake the *writer* of that alarm spawned; see `core/wake.py` below). **Liveness is a promise, not a proof**: a SIGKILLed run never calls `finish_marker`, so its marker says `running` on disk until the status commands settle it. What makes that harmless for a monitor is process identity (`process_matches`), not bare pid liveness: a pid recycled by the OS to an unrelated process has a different start time and no longer reads as pending. **A force-killed, unreaped process is dead.** A detached run that dies by SIGKILL never calls `finish_marker` and nobody reaps it either, so its pid lingers as a zombie — and `os.kill(pid, 0)` SUCCEEDS for a zombie while its `/proc` start time stays readable, so a pid probe alone keeps a dead run listed as awake, its marker holding the next wake. Liveness therefore asks the process's THREADS (`_has_running_thread`): a thread whose state is `Z`, `X` or `x` is dead, and the process is dead only when every thread is. It is decided from the threads and never from the leader alone, because a main thread that called `pthread_exit` already shows `Z` while its workers keep the process alive. **Unknown stays alive**: when the thread table cannot answer — no `/proc` (a non-Linux host), an unreadable task directory, not one readable thread stat — the probe returns `None` and the `os.kill` answer stands, so an unanswerable question never drops a live run or releases a waiter. Pre-Popen markers written by the current code carry the writer's own `pid` + `pid_start_time`, so a writer dying before `Popen` stops gating wakes as soon as it exits; a legacy `pid=None` marker without a start time expires after 120 s. Old pid-only markers keep parsing and fall back to `is_pid_alive`.

A **wake run** uses the same marker scheme with its own job-id prefix: `spawn-logs/wake-<ts>-<hex>.json` (a chained wake carries `#<depth>` after the hex). It is not a `--bg` run — `pending_spawns` filters on `alarm_session` and a wake arms no alarm, so it never appears there; `core/wake.py:live_wakes` is the reader for wakes.

## `core/owner.py` — session ownership markers

A session's inbox is a queue anybody may write to and nobody is obliged to read. Before a writer walks away it must answer "will somebody drain this?" — and that is a fact about OTHER processes (a running TUI polls its own inbox, a one-shot `chat` drains mid-turn through the `BEFORE_LLM_CALL` hook), so it cannot live in memory. It lives in a small marker file instead: one JSON document per owned session under `~/.miniouto/owners/<session>.json`, written by the process that owns the session and removed by the same process when it lets go.

```json
{
  "session": "default",
  "pid": 48213,
  "start_time": 36029760,       // Linux /proc/<pid>/stat field 22 (ticks since boot)
  "boot": "3f9a…c2",            // minted ONCE per process (uuid4) — see below
  "kind": "tui",                // "tui" | "chat"
  "started": "2026-12-13T05:00:00"
}
```

| Symbol | Purpose |
|---|---|
| `Owner` | Frozen `(session, pid, boot, kind, started, start_time=None)` — one marker as read back from disk |
| `OWNERS_DIR` / `marker_path(session)` | `ROOT/owners` / `owners/<session>.json` |
| `CHAT = "chat"` / `TUI = "tui"` | The two owner kinds |
| `claim(session, kind) -> bool` | Record THIS process as owner; `False` (and nothing written) when another **live** process holds the session; an existing own-and-current claim is a no-op that keeps its original `started` |
| `release(session)` | Unlink the marker, but only when it is this process's own (pid AND boot match) — another process may have claimed since |
| `owner_alive(session) -> bool` | Is a live process bound to `session` right now? No marker, an unreadable marker, a dead pid, or this process's own STALE marker all read as `False` |
| `read_owner(session)` | Parse the marker; missing, corrupt or malformed yields `None` — never raises |

Three fields make a marker a claim rather than a guess:

- **`pid` + `start_time`** — the owning process and its Linux `/proc` start time (`spawn_state.process_matches`). A dead pid, or a live pid whose start time differs because the OS recycled the pid to an unrelated process, means no owner. A legacy marker without `start_time` falls back to the pid probe.
- **`boot`** — a uuid minted ONCE per process (`_BOOT`). Self-marker recognition stays `pid == os.getpid()` AND `boot == _BOOT`: a marker left by an earlier process that happened to share this pid still reads as unowned, even on a host without procfs.

**`claim` is deliberately not a lock.** Two processes may both believe they own a session; the inbox tolerates it (one consumer unlinks first, the other simply sees nothing), and refusing a second TUI or a second `chat` run would be a far worse failure than a doubled drain. A `False` is therefore never an error for the caller — the session still works, it is merely not the one a message writer would wake. Writes are atomic (tmp + `os.replace`) and a marker that could not be written only costs a redundant wake run.

## `core/wake.py` — automatic wake

When nobody is bound to a session, an inserted message used to wait for the next manual wakeup (`chat --alarms -c`) — for a session nobody is looking at, that could be forever. `ensure_wake` closes that gap from the **writer's** side: it is called right after a message is inserted and makes sure the queue gets a reader.

| Symbol | Purpose |
|---|---|
| `ensure_wake(session, *, depth=0) -> str \| None` | Make sure `session`'s queued messages get a reader; returns the wake id, or `None` when no wake was needed or none could be spawned. **Never raises** |
| `wake_argv(session, job_id)` | The detached command line: `sys.executable -m miniouto chat --alarms -c --name <session> --bg-child --job-id <id>` |
| `WAKE_PREFIX = "wake-"` / `is_wake(job_id)` | How a wake run's marker is told apart from a `--bg` run's |
| `new_job_id(depth=0)` | `wake-<YYYYMMDD-HHMMSS>-<6hex>`, plus `#<depth>` for a chained wake — sortable by construction, collision-free |
| `chain_depth(job_id)` | How many wakes precede this one in its chain (`0` for an unchained wake); the chain's bound travels in the job id because each run is a fresh process that inherits nothing else |
| `wake_in_flight(session) -> bool` | Is a wake for `session` already going — marker `running` AND `marker_is_live`? A finished marker, a dead process, a recycled pid, or an expired pre-spawn marker does not count (a crashed wake must not block the next message forever) |
| `live_wakes(session=None) -> list[SpawnMarker]` | The list form of `wake_in_flight`, for a reader that must SHOW what is awake (`miniouto status`, `miniouto session status`); `None` answers for the whole installation; oldest first. Pure read filter — writes nothing |
| `_forward_queued(chain, final)` | Move every queued message along a redirect chain into the final session's inbox (a file RENAME, so a message is in one inbox or the other and never in neither) |

`ensure_wake` does one of five things:

1. the session has a **live owner** (`owner.owner_alive`) → nothing, because that owner's own loop is the delivery;
2. the session file does not exist → nothing, because `--alarms` refuses a session that was never written;
3. a wake run for this session is **already going** → nothing, so a burst of messages costs one wake run and not one per message;
4. the queue is **empty** → nothing, because `--alarms` on an empty inbox is a no-op turn anyway, and the race is real (another drainer may have taken the messages between the insert and this call);
5. otherwise it detaches ONE `miniouto chat --alarms -c --name <session>` run — the very command an operator would type — which drains the queue into a turn and exits.

The order inside step 5 is load-bearing: **marker first, process second.** `wake_in_flight` is the only thing that keeps a burst at one wake, and it reads the `spawn-logs/wake-<id>.json` marker — writing it BEFORE `Popen` with the WRITER's own `pid` + `pid_start_time` closes the gate before any process exists, so two writers inserting at the same instant cannot both pass it and drain one inbox twice, and a writer dying in that window stops blocking wakes as soon as it exits. `_stamp_pid` then replaces both with the detached child's. The detach itself is the `cli/chat.py:_detach` pattern rebuilt here rather than imported (`core` must not depend on `cli`): its own session and FILE stdio only, because `tools/bash.py` kills process groups and pipe holders and a wake run must outlive the process that inserted the message. If `Popen` fails the marker is closed as `error` at once.

**A summarized session is woken at the FINAL session of its redirect chain.** `--alarms` refuses a summarized session's own name (exit 0, NO drain), so a wake spawned there would end without reading the message. Every gate above is therefore asked about `resolve_redirect(session)`'s final name, and the chain's queued files are renamed into that inbox first (`_forward_queued`) — the head of a chain drains the whole chain, but the final session drains only itself, so without the move a message inserted directly into a summarized session would sit there through a wake that never sees it.

Two rules hold the whole thing together:

- **A wake is spawned by the writer, never by the run.** The one-shot contract ("a run answers and it dies", `tests/test_chat_wakeup.py`) forbids a run waiting on its own inbox; it says nothing about the process that just INSERTED a message making sure somebody reads it. The one exception is a wake run's OWN exit check — `cli/chat.py:_rewake_before_exit` finds a message that arrived mid-turn and, instead of draining it itself (the forbidden self-wait), asks for the NEXT wake run (`depth + 1`) and leaves. `MAX_REWAKE_CHAIN = 3` bounds the chain; past it the queue is left for the operator with a note appended to the run's log. A run that did not finish cleanly chains nothing.
- **A failed wake must never fail the delivery.** The message is already on disk — that is the durable part. Everything here is best effort: any error is swallowed and reported as "no wake", so `message insert` still exits 0 and the message still waits for a manual wakeup.

The hook lives in the **CLI delivery layer**, not in `core/inbox.py`: `cli/chat.py:_deliver_alarm` (a delegated run's completion alarm), `cli/message.py`'s `insert` (except a TUI interjection — `kind=user --source tui` — whose TUI poll delivers), and a spawned run is announced on **stderr** (`Wake → session '<s>' (no live owner; spawned <id>)`), never on the stdout data lane. `inbox.insert` stays a pure storage primitive.

## `core/repetition.py` — repetition watchdog

A model that has stopped making progress rarely goes quiet, so the stall watchdog never fires for it. This module catches exactly two shapes, counting **exactly** (identical normalized segments only — no edit distance, no model call), so a verdict is deterministic and cheap. Both counters measure a **consecutive RUN, never a total** (a legitimately repeated lead-in scattered over a long turn must never warn — only back-to-back repetition means a stuck loop). Tool counting is the byte-identical streak (`REPEAT_TOOL_THRESHOLD` in a row). Phrase counting generalises that to a **unit** of 1..`MAX_UNIT_SEGMENTS` segments: a single phrase repeated 50x in a row, a pair "A B" repeated 50x in a row, a three-clause cycle repeated 50x — all the same threshold, because a unit is what actually repeats. Sizes are tried ascending so the smallest unit that trips is the one reported, and the chain is compared from the END of the segment stream, so a stream that merely contains repeated blocks (a shifted alignment, one interleaved segment) never counts. "A B A B ..." trips because "A B" is one consecutively repeated unit; "A B C D A F C A B B A" is normal speech — the words recur but no run does. Runs **span messages** (a loop alternating two phrases across ten messages is the same loop); `reset_phrases` is the sole exception, for a discarded tail.

| Symbol | Purpose |
|---|---|
| `REPEAT_PHRASE_THRESHOLD = 50` | The same phrase UNIT repeated this many times back to back (a unit is 1..`MAX_UNIT_SEGMENTS` segments, so a pair repeated 50x trips at the same number as a single phrase) |
| `REPEAT_TOOL_THRESHOLD = 30` | The same tool call (name + `json.dumps(args, sort_keys=True)`) this many times back to back |
| `REPEAT_MAX_RESTARTS = 3` | A supervised turn's own restart budget, independent of `WATCHDOG_MAX_WAKEUPS` |
| `MIN_SEGMENT_CHARS = 4` | Shorter segments ("ok.", "yes!") are junk and not counted — they never enter the stream, so they neither grow nor break a run |
| `MAX_UNIT_SEGMENTS = 8` | Longest phrase unit, in segments, that run detection recognises; bounds the check to at most 8 block comparisons per segment |
| `note_text(actor_key, text)` / `note_tool_call(actor_key, name, arguments)` | Count one message / one tool call toward that actor's detectors |
| `check` / `consume_verdict(actor_key)` | Peek at a sticky verdict / take it and clear the counters, so a resumed attempt must earn a new one |
| `reset()` / `reset_actor(actor_key)` | Drop every / one actor's counters; `reset()` runs once per turn from `runtime._register_watchdog_trackers` (counters live for one turn) |
| `flush_stream(actor_key)` | Count the buffered, still-unfinished tail as a final segment (message boundary + force-stop path), so a phrase cut mid-sentence is never lost |
| `reset_phrases(actor_key)` | Discard a dropped tail's run state and buffer WITHOUT flushing — the stall-restart path, so a sanitized-away tail cannot leak into the resumed attempt |
| `alarm_text(verdict)` | The exact resumed user message: the phrase shape tells the model to proceed with a *different pattern*; the tool shape adds *try a different method* if repeating is not producing progress |

Segments come from splitting on newlines, sentence enders (`.?!。？！`), then collapsing whitespace and casefolding. The actor key is always `"outo"` — there is no other actor in a process — and one lock covers every actor. Counters are fed from the whole-message paths (the thinking dispatcher, the iteration dispatcher's response flush, and every tool call) **and** from the stream deltas (invariant 8), because message-boundary counting cannot see a model repeating inside one never-ending answer. A tool call is not a phrase segment, so it neither grows nor breaks a run, symmetric with the tool streak, which narration does not break.

**There is no unsupervised actor.** `cancel_background_loop` is **deleted**: every run — a `chat`/TUI turn *and* every delegated `chat --role <tag>` run, which supervises itself inside its own process — executes inside `supervised_run`, so a trip is always enforced by restart, never by cancelling a job.

---

## `core/runtime.py`

### Module-level constants / state

- `BASE_TOOLS = ["Bash", "Image", "Video", "Audio"]` — the tool set every run gets. Delegation is **not** a tool: it rides on `Bash` as `miniouto chat "<brief>" --style <style> --role <tag>` (AGENTS.md invariant 5), so a Bash-less harness could not delegate at all.
- `PLATFORM_GATED_TOOLS = ["Computer"]` — **platform-gated** tools (the constant is just "tools appended when the platform registered them"). It is appended in role mode too: a delegated run is a separate process with its own vwayland screens, so there is no shared screen to interleave on, and the tool list must stay identical to outo's. The list is filtered down to what `register_all` actually registered (`co.get_tool(t) is not None`), so an unsupported platform never sees `Computer` in either mode.
- The `_SUBAGENT_DEPTH` / `_SUBAGENT_NAME` / `_SUBAGENT_ID` ContextVars and the `_SUBAGENT_OBSERVER` slot are **deleted** along with in-process jobs. A delegated run is a separate OS process, so there is nothing in this address space to attribute: every actor is `outo`. Spawn metadata still rides on `LoopEvent.subagent_id` / `subagent_name`, copied off the drained inbox message's `meta`.
- `_ACTIVITY_STATE` / `_PROGRESS_STATE` / `_LIVE_MESSAGES` — the watchdog's per-turn contrib-tracker state. `_LIVE_MESSAGES` is keyed by the literal `"outo"`; `live_messages(actor="outo")` reads it — the list coreouto was last handed, which `core/chat.py` persists when a turn ends without a `Response`.
- `_ACTIVE_SUPERVISORS: dict[object, int]` — tokens of the supervisors currently running. The `level` bookkeeping is gone (one actor, one supervisor); the registry stays so the supervisor can tell "a supervisor of mine is active" from a future second one, and so tests can assert nothing leaked.

### Prompt assembly: the token-expanded style body

The system prompt is **one layer**: `expand_prompt_tokens(<style body>)` and nothing else. The implicit cwd preamble and the automatic skill-catalog prepend are **deleted** (neither helper exists any more), and there is no compatibility fallback.

Before (two extra layers on top of every body):

```
<cwd preamble>
<# Available Skills catalog from ./skills/ (local) + ~/.agents/skills>
<the style body>
```

After (the body alone; the style decides the layout):

```
<the style body, with {cwd} / {skills} / {skills:…} / {file:…} / {this_session} / {style} / {subagent_pm} expanded>
```

A body naming no tokens tells the model no working directory and no skills, which is a legitimate choice. Both the outo body and every role body go through the same call, so there is no second assembly path. See `docs/styles.md` § Dynamic tokens for the per-token rules and `AGENTS.md` invariant 3 for the invariant form.

### Role mode (`miniouto chat "<brief>" --style <style> --role <tag>`)

A delegated run executes **the same agent on the same `"outo"` preset**; exactly one thing changes:

1. `runtime.role` selects a parsed `SubagentSpec` by name and uses **its prompt as the system prompt** (`build_runtime`, right after token expansion). An unknown tag raises `ValueError` listing the available roles — and `cli/chat.py:_validate_role` catches a typo even earlier, before the turn starts, so a bad `--role` costs no model call. `role=None` runs the `<outo>` body as before.

That is the whole difference. **The tool list, the preset, and every hook are identical in both modes** — including `Computer`, which is why it is no longer gated on `runtime.role is None`. (The old shared-screen rationale for hiding it is void: separate processes own separate vwayland screens.)

The role prompt is one of the specs built by `_resolve_both_styles`, expanded by the same `expand_prompt_tokens` call as the outo body — the same single layer outo gets, with the same tokens available to it. A role body that needs the working directory or the skill catalog places `{cwd}` / `{skills}` itself; nothing is added implicitly. There is no second assembly path to drift. `ChatOptions.role` is set only by `cli/chat.py` from `--role`; the TUI never sets it.

### `_make_alarm_hook(session, on_messages=None)`

The `BEFORE_LLM_CALL` hook that drains the **cross-process inbox** into the live message list, **mid-turn**. The session it drains is `runtime.session`, resolved directly from `ChatOptions.session` via `ChatOverrides.session`; the published `settings.session` is only a fallback when no turn selected one. A **delegated** run thus drains its own inbox without ever rewriting the global active session. When no turn is active the delivery path is different and lives outside this hook: the TUI polls its session's inbox every second (`ChatTUI._deliver_pending_messages`) and starts a turn whose prompt IS the joined message text, and `miniouto chat --alarms -c [--name <s>]` does the same explicitly — drained queue as the prompt, `-c` mandatory, the named session required to exist, an empty inbox a no-op — and, when nobody owns the session, `core/wake.py:ensure_wake` spawns that same wakeup by itself right after the insert, so an idle session is woken without a poll — see AGENTS.md invariant 16. A plain one-shot `chat` **never waits**: `run_turn_chain` is one turn plus hand-off transitions, so anything queued afterwards stays in the queue for the next wakeup. Registered **before** the watchdog's `capture_messages` hook, so the supervisor's live message list already carries the delivered messages.

- **No depth gate.** The inbox is per-session, not per-actor, so any run bound to that session consumes it.
- `inbox.drain(session or "default")`, join the texts with a blank line, and append **one** `co.Message(role="user")` to the live `messages` list, so the very next `provider.create` already carries it.
- **Appends directly, never `Agent.inject_user_message`**: that queue is drained at the TOP of the loop iteration (coreouto `agent.py:301-307`), i.e. *before* this hook, so a message queued from here would land a full LLM round-trip later — and it could never wake a turn that already ended.
- **Fold rule**: if the last message is already a user message the text is folded into it — providers reject two consecutive user messages, the same hazard `_cut_poisoned_turn` works around.
- The batch is forwarded to `on_messages` (from `core.chat._make_alarm_dispatcher`), and the whole body runs under `contextlib.suppress` so a broken sink can never break the provider path.

**Who writes into that inbox:** the delegation post-step in `cli/chat.py` (`_run_delegated` → `_complete`). A delegated run writes its answer file, inserts **exactly one** alarm (`kind="alarm"`, `source="chat"`, first line `ALARM_HEADER`), and stamps its `SpawnMarker` — in a `finally`, so success, error and Ctrl-C all report the same way, and only once the whole run has ended (after any summarization hand-offs). The insert itself follows the receiver's summarization redirect: `_deliver_alarm` resolves `resolve_redirect(run.alarm_session)` (chains included) and inserts into the FINAL session, appending a `session <old> was summarized → continuing in <final> (via …)` line (`_redirect_notice`) when the chain is longer than one hop. See `docs/cli.md` § `Delegation: the post-step` and `docs/storage.md` § `redirect_to`.

### `RuntimeConfig`

```python
@dataclass
class RuntimeConfig:
    provider_name: str
    model: str
    style_name: str = "default"
    role: str | None = None                # ROLE MODE: run as this style tag; None = outo
    subagent_model: str | None = None      # the defaults a spawned run inherits
    subagent_provider: str | None = None   # falls back to `provider_name`
    subagent_reasoning: str | None = None  # falls back to subagent provider's `reasoning_effort`
    session: str | None = None             # defaults to "default"
```

Resolved per-call configuration.

### `ChatOverrides`

```python
@dataclass
class ChatOverrides:
    provider: str | None = None
    model: str | None = None
    style: str | None = None
    role: str | None = None
    subagent_provider: str | None = None
    subagent_model: str | None = None
```

Per-call overrides from CLI flags. All optional.

### `build_runtime(runtime, *, style_overrides=None, provider_config=None, on_tool_call=None, on_tool_result=None, on_response=None, on_thinking=None, on_stream_text=None, on_stream_thinking=None, on_iteration=None, on_provider_error=None, on_history_repair=None, on_messages_removed=None, on_inbox_messages=None, reasoning=None, cancel_event=None) -> co.Agent`

The heart of miniouto. Steps:

1. **Slow resolution, all hoisted ABOVE the clear** — provider lookup, `_resolve_both_styles` file I/O, `expand_prompt_tokens` per body (which reads the skill roots a body names), both reasoning passthroughs, and the context monitor's window lookup (`make_context_monitor`). Everything below the `clear_coreouto_state()` line must be pure in-memory dict work: the clear wipes coreouto's global registries, so a network fetch or file read inside the clear+register window leaves them empty for as long as it takes.
   - **`clear_coreouto_state()`** — Reset all four coreouto registries.
   - **`cancel_event` guard** — If a `threading.Event` is passed, a `_make_cancel_guard` hook is registered FIRST on both `BEFORE_LLM_CALL` and `BEFORE_TOOL_CALL`: once the event is set the hook raises `LoopCancelledError`, which coreouto's `trigger` does not swallow, so it propagates out of the turn. This is cooperative cancellation — the loop stops before the next step; an in-flight tool execution is not interrupted by the guard (Bash polls the same event and kills its own process). Independently, the watchdog's poll (`core/chat.py:_run_with_watchdog`) checks the same event every 5 s and hard-cancels the task, so even an in-flight LLM call is interrupted promptly.
2. **Provider registration** — `build_coreouto_provider(provider)` for `runtime.provider_name` (looked up above the clear; a missing provider is a `RuntimeError`).
3. **`tools.registry.register_all(api_format=provider.api_format)`** — Registers `Bash/Image/Video/Audio` and, when `computer_supported()`, `Computer` (with `parallelizable=False`). The `api_format` refreshes the module flag that decides, at call time, whether `screenshot` may return an image or a notice.
4. **`parse_style` + `expand_prompt_tokens`** — Loads the named style document (or `builtin_default` for `"default"`) and parses it into `(outo_body, list[SubagentSpec])`, then expands the style tokens in the outo body and in **every** spec body. That expansion **is** the system prompt: nothing else is prepended. Where `{cwd}` (`INVOCATION_CWD`) and `{skills}` land, and whether they appear at all, is the style's own decision; a body without them tells the model neither. Re-expanded on every call, never persisted.
5. **Role selection** — If `runtime.role` is set, the matching spec's prompt becomes `system_prompt` (see "Role mode" above); otherwise the outo body. `ValueError` on an unknown role.
6. **Register the preset** — `co.register_agent_preset("outo", model=…, provider=…, system_prompt=…, tools=outo_tools, max_iterations=None)`. **ONE preset, two modes**: `outo_tools` is `BASE_TOOLS` plus `PLATFORM_GATED_TOOLS`, filtered down to what actually registered — in **both** modes. There are no per-role presets and no per-role tool list: a role run *is* the outo run with a different system prompt.
7. **Register hooks:**
   - `BEFORE_TOOL_CALL` → `_make_tool_call_logger(on_tool_call)` (only if `on_tool_call` is not None).
   - `AFTER_TOOL_CALL` → `_make_tool_result_logger(on_tool_result)` (only if `on_tool_result` is not None — `chat.run_chat` always supplies one).
   - `ON_ITERATION` → `context_monitor` from `make_context_monitor(model=runtime.model, session=runtime.session or "default", provider_name=runtime.provider_name)` — registered only when the window size is known (the hook is `None` otherwise).
   - `ON_ITERATION` → `_make_iteration_logger(on_iteration)` (only if `on_iteration` is not None — `chat.run_chat` always supplies one).
   - `AFTER_LLM_CALL` → `_make_response_logger(on_response)` (only if `on_response` is not None).
   - `ON_THINKING` → `_make_thinking_logger(on_thinking)` (only if `on_thinking` is not None — `chat.run_chat` always supplies one).
   - `BEFORE_LLM_CALL` → `_make_alarm_hook(runtime.session, on_inbox_messages)` (**always**, like the repair hook — a spawn that finished between turns has no other way to reach the model). Drains `core/inbox.py` and appends the joined texts to the live message list as one user message (folded into a trailing user message when there is one), then forwards the batch to `on_inbox_messages` for the record. Registered **before** the watchdog's `capture_messages` hook so the supervisor's live list already carries them.
   - `ON_STREAM_TEXT` / `ON_STREAM_THINKING` → `_make_stream_logger(on_stream_text)` / `_make_stream_logger(on_stream_thinking)` (only if not None — `chat.run_chat` always supplies both). Registered **in addition to** the watchdog's own tracker registrations for the same two events; each forwards the per-delta `text` payload to the display-only stream dispatcher.
    - `ON_PROVIDER_ERROR` → `_make_provider_error_logger(on_provider_error)` (only if `on_provider_error` is not None — `chat.run_chat` always supplies one).
    - `ON_PROVIDER_ERROR` → `_make_history_repair_hook(on_history_repair)` (**always**, unlike the sink loggers) — repairs the live message list in place before each retry attempt of the 400/422 tool-call rules in `core/error_rules.py`. Each fire first runs `_repair_pairing` (drop duplicate tool results, fill dangling tool calls on the last assistant turn with error results, inserted at the correct position right after that turn's existing results); if that changed nothing, `_cut_poisoned_turn` excises ONE suspect assistant tool-call turn plus its own results — preferring a turn with structurally malformed (non-dict) arguments, else the most recent tool-call turn, so repeated attempts walk backwards through history — and folds an explanatory note into the preceding user message (or inserts one), preserving later turns and the user's current prompt. Whenever a pass mutates the list, the `on_history_repair` callback (wired by `core.chat.run_chat`) persists the repaired history, so the next turn doesn't reload the same poison from disk. Gated to `reaction == "retry"` with status 400/422; rate-limit/overload retries pass through untouched.
    - **Watchdog trackers** (`_register_watchdog_trackers`, always) — `activity_tracker_hook` on `AFTER_LLM_CALL`/`AFTER_TOOL_CALL`/`ON_ITERATION`/`ON_PROVIDER_ERROR`/`ON_STREAM_TEXT`/`ON_STREAM_THINKING`, all five `loop_progress_hook` entries, and a `BEFORE_LLM_CALL` live-messages capture stored under the literal key `"outo"`. Clears `_LIVE_MESSAGES` and calls `repetition.reset()` — repetition counters are scoped to one turn, exactly like the live lists. States are exposed via `watchdog_states()` for `supervised_run`.
8. **Finalize the config** — `co.get_agent_preset("outo").to_config()`, merge in caller's `provider_config` and the resolved `provider_passthrough`, instantiate `co.Agent(outo_config)`. Returns the agent.

> **Reasoning resolution** (done above the clear, listed here for the precedence rules) — `core.reasoning.resolve_reasoning_passthrough(api_format, model, provider_name, choice)` turns the resolved reasoning choice plus modelslist's per-model `reasoning_options` into provider-native request kwargs, merged into `provider_passthrough` for both outo and subagent. This is what makes providers return thinking blocks at all (the `ON_THINKING` display path is dead without it). It must go through `provider_passthrough`, not `provider_config`: miniouto registers providers under user-chosen names, and coreouto's `normalize_provider_config` passes config through **untranslated** for unknown provider names — a canonical `reasoning_effort` key would reach the SDK raw and `TypeError`. Precedence (highest wins) for outo: `chat --pm '…:REASONING'` > the session pin's `reasoning` (`session-config/<session>.toml`) > `settings.reasoning` (the outo half of the global default, the paired choice the TUI writes) > `Provider.reasoning_effort` (stored per provider) > modelslist's default for the model's option type (effort → `default_effort` when it is a valid non-`"none"` ladder value, else `"medium"`, else the middle non-`"none"` value; toggle/budget → `"on"`; `reasoning.default_enabled: false` → none) > off (no kwargs when modelslist has no reasoning data — no blind defaults). For the **subagent**, the choice inserts one extra tier: the `--pm` reasoning suffix (applies to both) > `RuntimeConfig.subagent_reasoning` (the pin's `subagent_reasoning`, else the persisted `settings.subagent_reasoning` via `miniouto subagent set --reasoning`) > the subagent provider's `reasoning_effort` > modelslist default. `"none"`/`"off"` always disables. Only two request shapes are ever emitted — an effort value and anthropic's `thinking: {"type": "adaptive"}`. Token-budget shapes (`enabled` + `budget_tokens`) are deliberately NOT emitted: many providers reject budget parameters, so modelslist `budget_tokens` models are driven as a plain toggle and legacy digit choices degrade to `"on"`. A stored `"on"`/digit against an effort ladder degrades to the ladder's default instead of sending `effort="on"`. Mapping:

    | api_format | modelslist option type | passthrough |
    |---|---|---|
    | `anthropic` | toggle / budget_tokens | on → `{"thinking": {"type": "adaptive"}}`; off → `{}` |
    | `anthropic` | effort | `{"thinking": {"type": "adaptive"}, "output_config": {"effort": v}}` (`"none"` → `{}`) |
    | `openai-response` | effort | `{"reasoning": {"effort": v}}` (`"none"` → `{}`) |
    | `openai-response` | toggle / budget_tokens | on → `{"reasoning": {"effort": "medium"}}` |
    | `openai` | effort | `{"reasoning_effort": v}` (`"none"` → `{}`) |
    | `openai` | toggle / budget_tokens | on → `{"thinking": {"type": "enabled"}}` |
    | `google` | any | `{}` — **unsupported**: coreouto builds `GenerateContentConfig` itself from only system_instruction + tools and extra kwargs land on `generate_content(**kwargs)` top-level, so a `thinking_config` key would TypeError |

    With an explicit choice but **no** modelslist data, the choice is applied per-format best-effort (`"on"`/digits → the toggle mapping; otherwise the effort mapping). `core/reasoning.py` also exports `reasoning_choices(model, provider_name)` and `default_reasoning_choice(model, provider_name)` for UI pickers (both fail soft to `None` on modelslist errors).

### Hook helpers

- **`_make_tool_call_logger(callback)`** — Bridges coreouto's `BEFORE_TOOL_CALL` hook signature to the simpler `on_tool_call(name, args)` contract used by `chat.py`. Forwards `(name, arguments)` to `callback`.
- **`_make_tool_result_logger(callback)`** — Bridges coreouto's `AFTER_TOOL_CALL` hook signature to the simpler `on_tool_result(name, result)` contract. Forwards `(name, result)` to `callback`; this hook is the only surface for tool return values (BEFORE_TOOL_CALL fires before the handler runs).
- **`_make_response_logger(callback)`** — Returns an `AFTER_LLM_CALL` hook that invokes `callback(response.content, bool(tool_calls))` for non-empty responses. No printing — rendering is the sink's job.
- **`_make_iteration_logger(callback)`** — Returns an `ON_ITERATION` hook that forwards to `callback` so the sink can render progress.
- **`_make_thinking_logger(callback)`** — Returns an `ON_THINKING` hook that invokes `callback(thinking)` for each LLM response carrying reasoning text. Providers never put thinking into history messages (coreouto's `format_assistant_message` drops it), so this hook is the only surface for reasoning.
- **`_make_provider_error_logger(callback)`** — Returns an `ON_PROVIDER_ERROR` hook that forwards `status_code`, `error_message`, `reaction`, `reaction_message` (dropping the raw exception and the message list, which a sink can't render).
- **`_make_history_repair_hook(on_repair, on_removed)`** — Returns the `ON_PROVIDER_ERROR` repair hook paired with the retry rules in `core/error_rules.py` (see step 9 of `build_runtime` and the `core/error_rules.py` section). Uses `_repair_pairing` / `_cut_poisoned_turn`; both report the `str(id(message))` of every message they removed through `on_removed`, so the display record can be pruned beside the repair.
- **`_make_alarm_hook(session, on_messages)`** — Returns the `BEFORE_LLM_CALL` hook that drains `core/inbox.py` and appends the messages to the live message list. See its own section above.
- **`_make_stream_logger(callback)`** — Returns an `ON_STREAM_TEXT` / `ON_STREAM_THINKING` hook forwarding one incremental `text` fragment per firing (not the accumulated message). Display-only.
- **`_make_cancel_guard(cancel_event)`** — Returns the pair of `BEFORE_LLM_CALL` / `BEFORE_TOOL_CALL` hooks that raise `LoopCancelledError` once the event is set.
- **`_resolve_both_styles(style_name, overrides)`** — Calls `parse_style` on the raw style; returns `(outo_body, list[SubagentSpec])`. Each spec's prompt is later token-expanded by `build_runtime` through the same `expand_prompt_tokens` call as the outo body, so a role run gets exactly the same single layer.
- **`_read_raw_style(name, overrides)`** — Checks in-memory `overrides` first, then `style_store.read(name)`, then the builtin default.
- **`expand_prompt_tokens(text, *, session, style)`** — Substitutes the five style tokens into a style-derived body, and the result is the whole system prompt. `{cwd}` → `str(INVOCATION_CWD)`; `{skills}` / `{skills:<dir>…}` → the lazy-load skill catalog for the default roots (`<INVOCATION_CWD>/skills` first, then `~/.agents/skills`) or for the named roots (`~` expanded, relative paths against `INVOCATION_CWD`, missing roots skipped silently, entries ordered by root then name, duplicates listed once per root, `""` when nothing is found); `{this_session}` → the run's own session name (`runtime.session`, or `"default"` when empty; for a delegated run this is the explicitly carried guest name, invariant 5); `{style}` → the resolved style name (`runtime.style_name`); `{subagent_pm}` → the effective subagent trio in `--pm` spelling, **left literal** when it does not resolve. The parameterized `{skills…}` regex pass (`_SKILLS_TOKEN`) runs **first**, because the catalog text is itself brace-bearing; then the plain `str.replace` passes in source order (`{cwd}`, then `{this_session}` / `{style}`, then `{subagent_pm}`, which is only computed if the token survives the earlier passes). Applied to the outo body and to **every** role body. Any other `{...}` text is left verbatim: there is no escape mechanism and an unknown token is not an error. The model never sees the token syntax, only the expanded literal, which is what keeps a bundled style's delegation recipe copy-ready and Bash-idempotent (a `--alarm-session` that read `settings.session` behind the caller's back was not the same command twice). See `docs/styles.md` § Dynamic tokens.
- **`_replace_skills_token(match)`** / **`_resolve_skill_roots(arg)`** — The regex callback and the root resolver behind `{skills…}`. An empty argument (bare `{skills}` or `{skills:}`) means the two default roots, local first (`skill_store.default_roots(INVOCATION_CWD)`); entries are comma-separated, stripped, `~`-expanded, and made absolute against `INVOCATION_CWD` when relative. Duplicate roots are kept.
- **`_skills_catalog(roots)`** — Renders the lazy-load catalog: a `# Available Skills` heading, a note that each skill lives in its own directory under `<root>/<name>/` containing a `SKILL.md` to read via Bash when a task matches, then `- <name>: <description>` lines (each line names its root when more than one is listed). Reads each root through `storage.skills.list_skills(root)`. Skill bodies are NOT injected. Returns `""` when no root yields a visible skill.
- `_fallback_style(name)` is still used for unreadable style documents and for a role tag with an empty body.

### `resolve_runtime_from_settings(overrides=None) -> RuntimeConfig`

**Three lanes, per key, and the middle one is what makes many processes safe**: explicit override (`--pm` / `ChatOverrides`) > **this session's pin** > the global default.

1. Loads `settings_store.load()` and the optional `ChatOverrides`.
2. Reads the session's pin — `_pinned_for(s, session=session)` → `session_config.effective(overrides.session or s.session or "default", default=default_provider_config)`. `effective` **materializes** the pin: with no pin file it computes the current global default, writes it as the pin, and returns it, so a later global change (the TUI switching models in another process) can never redirect a session that is already running. The explicit `overrides.session` wins over `s.session` and is the same value the inbox hook drains and `{this_session}` expands; no global-session rewrite participates in resolution. Writes are atomic and a corrupt pin is treated as absent rather than raised over.
3. **Override invalidates a foreign pin.** If `overrides.provider` names a provider other than the pinned one, the pinned model/reasoning belong to the provider being left behind, so the whole outo trio is dropped (`dataclasses.replace(pinned, provider="", model="", reasoning="")`) and the global chain answers for the override's provider.
4. Provider: `overrides.provider or pinned.provider or s.provider`; raises `RuntimeError("No default provider set. …")` if all are missing.
5. Model: `overrides.model or pinned.model or provider.default_model`; raises `RuntimeError("No model specified for provider …")` if still missing. (`settings.model` is the outo half of the global default — the paired choice the TUI writes — and it answers where nothing else names a model, inside `default_provider_config`.)
6. Reasoning: `pinned.reasoning or None` — the per-call tier is `overrides`, and a `build_runtime(reasoning=…)` argument still wins over the pin.
7. Style: `overrides.style or pinned.style or s.style or "default"`. Role: `overrides.role or None` (`ChatOptions.role`, set only by `chat --role`).
8. Session: `overrides.session or s.session or "default"`.
9. Subagent (`_resolve_subagent(overrides, s, pinned)` — kept as a standalone helper because `cli/chat.py` calls it under `--use-subagent-provider` while assembling the run's `ChatOptions`; `build_runtime` no longer needs it, and it takes `pinned` as an argument so the caller resolves the pin **once per turn** against its own session):
   - Provider: `overrides.subagent_provider or pinned.subagent_provider or s.subagent_provider or None` — `None` means inherit outo's provider (`build_runtime`'s `runtime.subagent_provider or runtime.provider_name` fallback handles it). When a provider IS resolved but isn't configured in the provider store, raises `RuntimeError("Subagent provider … is not configured. …")`.
   - Model: `overrides.subagent_model or pinned.subagent_model or s.subagent_model or <subagent provider's default_model> or None`. When a subagent provider IS resolved but no model is, raises `RuntimeError("No model specified for subagent provider …")` telling the user to set one in the TUI's `subagent` popup or via `miniouto subagent set --model`. A model-only override (no subagent provider) is valid — the subagent then runs outo's provider with the overridden model. (`None` model only ever reaches `build_runtime` together with a `None` provider, where both inherit outo's.)
10. Subagent reasoning: `pinned.subagent_reasoning or s.subagent_reasoning or None` — populated **independently** of whether a subagent provider/model is set (a reasoning-only override on outo's provider+model is valid). `cli/chat.py` reads it under `--use-subagent-provider`, where an explicit `--pm` reasoning suffix wins and otherwise the pin answers (the run then falls back to its provider's `reasoning_effort`).

Returns a `RuntimeConfig` with `subagent_provider`/`subagent_model`/`subagent_reasoning` populated per the rules above.

**Seeding** is the other half of the pin's safety story: `session_config.seed_from(new, source)` is copy-if-absent, and every mint path calls it — a delegated run's `chat-`/`spawn-` name (`cli/chat.py:_resolve_session`), a summary hand-off's `cont-*` name (`tools/continue_session.py`), and the TUI's "new session". So a new session continues on the provider its source was configured with, instead of freezing whatever the global default happened to be at its first turn.

## External API calls & I/O

| Source | Target | Purpose | Failure mode |
|---|---|---|---|
| `core/modelslist.py` | `https://modelslist.blp.sh/` (root index) + the provider's `modelLists[source=modelslist].url` (GET, 15s timeout, `httpx`) | Discover providers, list models, derive context + max-output + reasoning metadata | `list_providers` / `list_models` / `get_model` propagate `httpx.HTTPError` (a 404 on a list URL → `[]`); `find_provider` swallows and returns `None`; 300-second in-process cache (`_CACHE`) |
| `core/context.py` | (via `core.modelslist.get_model`) | Fetch `context_window` + `max_output_tokens` for a model | Caught; a **transport failure is returned uncached** (the empty dict is never stored), so one blip can't pin a model to "no caps" for the process; a successful-but-empty answer IS cached. `_MODEL_CACHE` has no TTL; `clear_model_cache()` mirrors `modelslist.clear_cache()` |
| `core/providers.py` | `co.register_provider`, `co.clear_*` | coreouto global registry I/O | None caught |
| `core/runtime.py` | `tool_registry.register_all`, `co.register_agent_preset`, `co.register_tool`, `co.register_hook` | coreouto global registry I/O | None caught |
| `core/inbox.py` | `INBOX_DIR/<session>/<ts>-<6hex>.json` | Cross-process message hand-off: one atomically-renamed file per pending message | Insert validates (kind/text/meta) and raises `ValueError`; `drain` never raises — corrupt files are renamed `.bad` |
| `core/chat.py` | `session_store.begin_turn/update_turn_events/update_history/prune_turn_events/finish_turn`, `session_store.load` | JSON session persistence (schema v2, incremental) | Load is tolerant (never raises); write failures swallowed (`_TurnPersister`, `_finish_turn`) |
| `core/spawn_state.py` | `SPAWN_LOG_DIR/<id>.json` | Liveness marker for a detached `--bg` run, read by a monitor (nothing in `chat` waits on it) | Written atomically; `read_marker` never raises (missing/corrupt → `None`) |

| `core/owner.py` | `ROOT/owners/<session>.json` | Session ownership marker (`{session, pid, boot, kind, started, start_time}`) — the advisory "a live process will drain this inbox" record, written by the owner and removed by it on release | Written atomically (tmp + `os.replace`); a failed write is swallowed (it only costs a redundant wake); `read_owner` never raises (missing/corrupt → `None`) |
| `core/wake.py` | `SPAWN_LOG_DIR/wake-<id>.json` (+ the child's `.log`) + detached `Popen` | Automatic wake: the marker is written BEFORE the process with the writer's pid + start time (gating duplicates), then `python -m miniouto chat --alarms -c --name <s> --bg-child --job-id <id>` is detached with file stdio and `start_new_session=True`; `_forward_queued` renames a redirect chain's queued inbox files into the final session | `ensure_wake` never raises — a failed spawn closes its marker as `error` and reports "no wake"; the insert that triggered it is unaffected |
| `core/chat.py` | `_run_with_watchdog` → `agent.call(prompt, history=...)` | LLM call (network to configured provider) | Caught locally for diagnostics, re-raised |
| `core/chat.py` | `LOG_DIR/failure-<session>.log` (always) + `_fail_console.print(...)` (unless `quiet_diagnostics`) | Human-readable failure diagnostics: error line, last ≤5 tool calls, traceback | Log append is best-effort (`OSError` swallowed); stderr write is skipped for a TUI |

No file I/O directly inside `core/` — all disk access is delegated to `storage/` (providers, settings, sessions, styles, skills) and `tools/registry.py`. Session and config state is what that delegation is about: the cross-process **inbox and marker** files (`core/inbox.py`'s `inbox/<session>/`, `core/spawn_state.py`'s and `core/wake.py`'s `spawn-logs/`, `core/owner.py`'s `owners/<session>.json`) are written by `core/` directly, best-effort and never raised over.

## Error & exception patterns

| Class / Pattern | File | When |
|---|---|---|
| `ToolCallArgsError(Exception)` | `core/chat.py` | LLM tool call arrived with non-dict/`None` `arguments` |
| `ValueError("Unsupported api_format: …")` | `core/providers.py` | `build_coreouto_provider` given a format not in `SUPPORTED_FORMATS` |
| `ValueError("Unhandled api_format: …")` | `core/providers.py` | Defensive — `_instantiate` fallthrough (should be unreachable) |
| `RuntimeError("Provider … is not configured.")` | `core/runtime.py` | `provider_store.get(name)` returned `None` in `build_runtime` |
| `RuntimeError("Subagent provider … is not configured.")` / `RuntimeError("No model specified for subagent provider …")` | `core/runtime.py:_resolve_subagent` | The `subagent_*` trio does not resolve — `cli/chat.py` under `--use-subagent-provider` turns either into a clean `✗` + exit 1 |
| `ValueError("Unknown role … Available roles: …")` | `core/runtime.py` | `runtime.role` names a tag the parsed style does not declare (`cli/chat.py:_validate_role` pre-validates first) |
| `RuntimeError("No default provider set. …")` | `core/runtime.py` | Neither override nor settings has a provider |
| `RuntimeError("No model specified for provider …")` | `core/runtime.py` | Neither override nor `provider.default_model` is set |
| `httpx.HTTPError` / `JSONDecodeError` | `core/context.py` | Caught silently inside `_fetch_model_caps` |
| `Exception` from the inbox insert in the context monitor | `core/context.py` | Suppressed; the turn continues (the summary request is a courtesy, not a loop contract) |
| `Exception` from the turn (`_run_with_watchdog`) | `core/chat.py` | Caught to dump tool trace + traceback, then re-raised |
| `LoopStalledError` | `core/runtime.py` → `core/chat.py` | Watchdog exhausted its 3 wakeups — loop re-wedges deterministically; normal failure-diagnostics path |
| `LoopRepeatedError` | `core/runtime.py` → `core/chat.py` | Repetition budget exhausted (3 restarts) — the model kept repeating itself; own branch, not the cancel branch |
| `LoopCancelledError` | `core/runtime.py` → `core/chat.py` | The user's `cancel_event` was set at a hook boundary — clean stop, no failure dump |
| Provider exceptions matching an `ErrorRule` | `core/error_rules.py` + coreouto loop | Absorbed per rule reaction (retry / terminate / user_message); 400/422 tool-call rules additionally repair history via `_make_history_repair_hook` before retrying; surfaced via `ON_PROVIDER_ERROR` → `provider:` loop event, never raised (until repair attempts are exhausted) |

## Defensive patterns worth highlighting

1. **`core/summary.py` is text-only** — it holds the two pinned model-facing messages, the hand-off slot and the run contract, and touches no disk, provider or registry, so the words the model reads and the words the entry layer acts on cannot drift apart.
2. **`chat.py` ToolCallArgsError** — fires *before* coreouto's handler so the LLM sees a precise, single message about which argument is missing, and the user sees the tool name in the failure trace.
3. **`cli/chat.py:_detach`** — the `--bg` child gets `stdin=DEVNULL`, file stdio and `start_new_session=True`. `tools/bash.py` kills whole process groups and grace-kills pipe-holding children, so a background run survives only with **both** halves; without the new session the parent Bash call would take it down, and without file stdio a pipe would keep it attached.
4. **`core/inbox.py`** — file-per-message + `os.replace` makes insert-vs-drain safe without a lock (which a `.jsonl` would need across the read); corrupt content is quarantined as `.bad` instead of raising, exactly like session files; and one consumer per session is a deliberate constraint, not an oversight.
5. **`runtime.py` `_make_alarm_hook`** — appends drained messages directly to the live message list instead of using `Agent.inject_user_message`, whose queue is drained *before* this hook and would delay the alarm by a full round-trip; folds into a trailing user message because providers reject two consecutive user messages; and runs under `contextlib.suppress` so a broken sink can never break the provider path.
6. **`chat.py` `_RecordingSink.remove_events`** — prunes the event list **in place** (slice assignment) because `_TurnPersister` holds that exact list object, notifies the persister unconditionally (a repair can cut a message from an earlier turn of a resumed session, whose events live only in the file), and never fires for a summary hand-off: a hand-off switches sessions and must never erase the human-visible record.
