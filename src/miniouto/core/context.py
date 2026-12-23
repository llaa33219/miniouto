"""Context window monitoring: model caps, and the explicit summary trigger.

Two duties, deliberately kept apart:

* **Caps** — the modelslist-backed lookups (`get_max_output_tokens`,
  `get_context_window`) that pin the output floor and the window size. This
  is invariant 4's machinery and is unchanged.
* **The summary trigger** — this harness never summarizes *implicitly*: no
  compaction, no silent history rewrite, no second LLM rewriting the
  transcript behind the model's back. Instead :func:`make_context_monitor`
  watches how full the EFFECTIVE input budget is and, the moment occupancy
  reaches it, drops **one** request into the session inbox. The existing
  BEFORE_LLM_CALL inbox hook delivers it to the model as a user message; the
  text itself (what to write, where, and the `continue_session` follow-up)
  belongs to `core/summary.py`.

Delivery through the inbox rather than a direct `messages.append` is what
makes the request visible: it is recorded, replayed and rendered exactly
like any other alarm.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable
from typing import Any

from . import inbox
from . import modelslist as modelslist_api
from .summary import build_summary_request, summary_dir_for

# Kept for import compatibility ONLY — it no longer gates the trigger. The
# monitor fires at the effective input budget itself (see
# `make_context_monitor`), because the tokens that write the summary
# documents are already reserved inside max_tokens: any margin below that
# ceiling is headroom the turn pays for on every request and never uses.
# Its one remaining reader is the terminate path in `core/chat.py`, which has
# no usage reading to report and borrows the value as a placeholder.
CONTEXT_SUMMARY_TRIGGER_PCT = 80

# Source stamped on the injected summary request, so a receiver can tell a
# context trigger apart from a delegated run's completion alarm.
SUMMARY_SOURCE = "context"

# Rough chars-per-token ratio used ONLY by the estimate fallback in
# `_estimate_tokens` (for providers that report no usage at all).
_CHARS_PER_TOKEN = 4

# Hard floor for max_output_tokens. Some providers (Anthropic in particular)
# default to 1024 if you don't set it explicitly, which is far too small
# for a file-writing tool call (a 4KB JS file blows past 1024 output
# tokens and silently truncates mid-line, leaving a half-written file on
# disk). We always inject at
# least this many tokens unless the API tells us the real cap is lower.
DEFAULT_MAX_OUTPUT_TOKENS = 16384

# The smallest `max_tokens` the window clamp will ever send. Below this the
# request is REFUSED (ValueError) rather than sent: the provider would accept
# it, but the answer could only be a truncated stub. The floor is the SAME
# 16K invariant 4 already pins as the output a file-writing tool call needs,
# which is exactly what the summary request asks for: a real session's
# `00-overview.md` is ~11K chars (2-3K tokens), the format spec asks for that
# file plus topic files, and the heredoc tool-call wrapping adds more. The
# parent's wire probe also showed 16,384 is accepted on an 839,765-token
# prompt. Example 35's 1,000 would let through a request that can emit a
# half-written document and then stop — the failure this hook exists to avoid.
MIN_MAX_TOKENS = DEFAULT_MAX_OUTPUT_TOKENS

# Cache: (model, provider) → {contextWindow, maxOutputTokens}. A cached
# `{}` is meaningful — it means "modelslist answered, and had no info for this
# key" — and we should not re-hit it every turn. A *failed* fetch is NOT
# cached: caching the `{}` a transport error produced would pin the key
# to "no caps" for the life of the process (compaction off, 16K floor
# applied) off a single network blip. Same rule as modelslist's own `_CACHE`
# (see AGENTS.md invariant 13).
_MODEL_CACHE: dict[tuple[str, str], dict[str, int]] = {}


def clear_model_cache() -> None:
    """Drop every cached model-cap lookup (mirror of `modelslist.clear_cache()`)."""
    _MODEL_CACHE.clear()


def _fetch_model_caps(model: str, provider_name: str | None = None) -> dict[str, int]:
    key = (model or "", (provider_name or "").lower())
    cached = _MODEL_CACHE.get(key)
    if cached is not None:
        return cached
    result: dict[str, int] = {}
    try:
        info = modelslist_api.get_model(model, provider_name)
    except Exception:
        # Uncached fallback: the caller gets the 16K floor and no context
        # window for this call, and the next call retries modelslist.
        return {}
    if info:
        cw = info.get("context_window")
        mo = info.get("max_output_tokens")
        if isinstance(cw, int) and cw > 0:
            result["contextWindow"] = cw
        if isinstance(mo, int) and mo > 0:
            result["maxOutputTokens"] = mo
    _MODEL_CACHE[key] = result
    return result


def _provider_caps_override(provider_name: str | None) -> dict[str, int]:
    # Read fresh on every call — the TUI is long-lived and edits these
    # mid-session, so caching here would freeze stale overrides.
    if not provider_name:
        return {}
    try:
        from ..storage import providers as provider_store

        p = provider_store.get(provider_name)
    except Exception:
        return {}
    if p is None:
        return {}
    out: dict[str, int] = {}
    if isinstance(p.max_context_window, int) and p.max_context_window > 0:
        out["contextWindow"] = p.max_context_window
    if isinstance(p.max_output_tokens, int) and p.max_output_tokens > 0:
        out["maxOutputTokens"] = p.max_output_tokens
    return out


def get_context_window(model: str, provider_name: str | None = None) -> int | None:
    override = _provider_caps_override(provider_name).get("contextWindow")
    if override:
        return override
    return _fetch_model_caps(model, provider_name).get("contextWindow")


def get_max_output_tokens(model: str, provider_name: str | None = None) -> int:
    """Returns the model's max output token cap.

    Order of preference:
    1. The per-provider `max_output_tokens` override set in the TUI
       custom-model editor.
    2. modelslist's `max_output_tokens` for the (model, provider) pair.
    3. modelslist's `context_window` (most APIs cap output at the context
       window; if a separate cap isn't published, this is a proxy).
    4. `DEFAULT_MAX_OUTPUT_TOKENS` (16K) — a hard floor because some
       providers (Anthropic) default to 1024 otherwise, which silently
       truncates long tool calls (e.g. file writes) and corrupts files.
    """

    override = _provider_caps_override(provider_name).get("maxOutputTokens")
    if override:
        return override
    caps = _fetch_model_caps(model, provider_name)
    return caps.get("maxOutputTokens") or caps.get("contextWindow") or DEFAULT_MAX_OUTPUT_TOKENS

def _text_chars(messages: Any) -> int:
    """Characters of text a transcript carries: contents plus tool-call arguments.

    The one yardstick both estimates share. `tool_calls` arguments are
    `str()`-ed (so a dict of arguments is counted with Python's repr
    punctuation, which slightly OVER-counts — the safe direction), and a list
    of content blocks is `str()`-ed the same way. Zero for anything that is
    not a list or carries no text.
    """

    if not isinstance(messages, list):
        return 0
    chars = 0
    for message in messages:
        content = getattr(message, "content", None)
        if isinstance(content, str):
            chars += len(content)
        elif content is not None:
            chars += len(str(content))
        for call in getattr(message, "tool_calls", None) or []:
            chars += len(str(getattr(call, "arguments", None) or ""))
    return chars


def _estimate_tokens(messages: Any) -> int | None:
    """Fallback occupancy estimate when a provider reports no usage at all.

    Counts the characters actually in the live transcript (`_text_chars`) and
    divides by `_CHARS_PER_TOKEN`. `None` when the messages carry no text, so
    the caller stays silent rather than guessing.
    """

    chars = _text_chars(messages)
    return chars // _CHARS_PER_TOKEN if chars else None


def _tokens_used(response: Any, messages: Any) -> int | None:
    """How full the context window is, in tokens — provider accounting first.

    `response.usage.prompt_tokens` is the size of the request that was
    just sent, i.e. the true occupancy; `total_tokens` (prompt +
    completion) is the next best and is what providers that omit the split
    still report. Only when neither exists does the chars/4 estimate over
    the live messages stand in.
    """

    usage = getattr(response, "usage", None)
    if usage is not None:
        for attr in ("prompt_tokens", "total_tokens"):
            value = getattr(usage, attr, None)
            if isinstance(value, int) and value > 0:
                return value
    return _estimate_tokens(messages)


def make_context_monitor(
    *, model: str, session: str, provider_name: str | None = None
) -> Callable[..., None] | None:
    """Build the ON_ITERATION hook that ASKS for a summary at the input ceiling.

    Returns `None` when the window size is unknown — without it there is no
    ceiling to measure against, and inventing a window would fire the
    request at an arbitrary moment.

    The trigger fires AT the EFFECTIVE input budget, not below it: a provider
    rejects a request as soon as input + max_tokens exceeds the window (a
    wire-measured fact, not a guess), so the real input ceiling is
    `window - max_output_tokens` — 737,856 on a model with a 1,000,000 window
    and a 262,144 output cap. There is deliberately NO margin, percentage or
    headroom factor below that ceiling: the output that writes the summary
    documents is already reserved inside `max_tokens`, so a request at the
    ceiling still fits and the next one can still answer. An 80% gate on top
    of the subtraction fired at 590,284 — 147,572 tokens early — i.e. it
    took a fraction of an already-reduced ceiling. `CONTEXT_SUMMARY_TRIGGER_PCT`
    therefore no longer gates this hook.

    The request reports that same budget as its denominator, so the
    percentage and the `used/window` figures always agree.

    Guard: when the output cap is not known to be smaller than the window
    (`max_output_tokens >= window`, which also covers a window smaller than the
    16K floor), the subtraction yields no usable budget. The monitor then falls
    back to the RAW window rather than returning `None`: the window is known, so
    a threshold exists, and measuring against it is merely early-or-late, whereas
    disabling the monitor would leave the turn with no request at all.

    Fires at most once per hook instance, and `build_runtime` builds a fresh
    one per turn (the same lifecycle the watchdog trackers have), so the
    guard is per turn without any module-level state to reset.
    """

    window = get_context_window(model, provider_name)
    if not window or not session or not session.strip():
        return None

    max_output = get_max_output_tokens(model, provider_name)
    # The input ceiling the trigger compares against — see the guard in the
    # docstring for why an unusable difference falls back to the window.
    budget = window - max_output if max_output < window else window

    fired = False

    def hook(*, messages: Any = None, response: Any = None, **_kwargs: Any) -> None:
        nonlocal fired
        if fired:
            return
        used = _tokens_used(response, messages)
        if used is None:
            return
        # The ceiling itself, with no margin: anything below it still fits a
        # request, so the turn is told nothing yet.
        if used < budget:
            return
        # The MEASURED percentage is reported, not `CONTEXT_SUMMARY_TRIGGER_PCT`:
        # at the ceiling it is exactly 100, and above it (the reading is only
        # taken per iteration) it honestly reads over 100 — a flat value would
        # hide that the turn is already past what the provider will accept.
        pct = used * 100 // budget
        # A broken inbox must not take the turn down with it (the same
        # rule the delivery hook follows) — the request is a courtesy, not
        # part of the loop's contract. `fired` is set ONLY once the insert
        # succeeded: marking it first would consume the turn's one shot on a
        # request that never landed, and the next iteration — the very one
        # with room to retry — would stay silent for the rest of the turn.
        with contextlib.suppress(Exception):
            inbox.insert(
                session,
                build_summary_request(
                    session=session,
                    pct=pct,
                    # The EFFECTIVE budget, which is also the denominator the
                    # percentage was computed against — the two must agree.
                    window_tokens=budget,
                    used_tokens=used,
                    summary_dir=summary_dir_for(session),
                ),
                kind=inbox.ALARM_KIND,
                source=SUMMARY_SOURCE,
            )
            fired = True

    return hook


def _tool_schema_tokens(tools: Any) -> int:
    """Estimate the tokens the provider spends on the tool schemas.

    The wire request carries `name`, `description` and `parameters` for every
    tool, and the provider bills them as input — but they are NOT in
    `messages`, so `_estimate_tokens` never sees them. Measured on the real
    tool set (Bash, Image, Video, Audio, continue_session, Computer): 8,138
    chars, i.e. ~2K tokens at chars/4 — small against a 1M window, but a
    clamp that ignores it under-reserves by exactly that much on every call.
    """
    total = 0
    for tool in tools or []:
        for part in (
            getattr(tool, "name", None),
            getattr(tool, "description", None),
            getattr(tool, "parameters", None),
        ):
            if part is None:
                continue
            total += len(part) if isinstance(part, str) else len(json.dumps(part, default=str))
    return total // _CHARS_PER_TOKEN


def make_window_clamp(
    *, model: str, provider_name: str | None = None
) -> tuple[Callable[..., Any], Callable[..., Any], Callable[..., None]] | None:
    """Build the hooks that keep `input + max_tokens` inside the window.

    Returns `(clamp, count_and_clamp, note_usage)` — three closures over one
    per-turn cell — or `None` when the window size is unknown: with no ceiling
    to measure against there is nothing to clamp, and the turn must pay nothing
    (and must never fail) for a cap nobody published. This is coreouto example 35's
    `clamp_max_tokens`, with the estimator made honest (see below).

    The contract (coreouto >= 0.12.5): TWO hooks over one cell, both handed the
    LIVE `settings` dict (the exact kwargs `provider.create()` is about to
    receive) and the LIVE `messages` list, once per loop iteration. `trigger()`
    discards return values, so the only way to act is to mutate
    `settings["max_tokens"]` in place. A `ValueError` here propagates out of
    `Agent.call()` and the provider is never reached. On an `error_handling`
    retry coreouto reuses the same already-mutated objects, so the clamp is
    never applied twice.

    * `clamp` — BEFORE_PROVIDER_CALL. Synchronous, cheap: the chars/4
      estimator. Acts alone below the gate; above it, it steps aside.
    * `count_and_clamp` — ON_COUNT_TOKENS (coreouto >= 0.12.5), which fires
      immediately AFTER `before_provider_call` and BEFORE that iteration's
      first `provider.create()`, handing the hook the same live objects PLUS the
      `provider` itself. It is a genuine `async def` because coreouto's
      `trigger()` awaits only what `inspect.iscoroutinefunction` recognises —
      a sync function returning a coroutine would be discarded unawaited.

    Why it exists: the provider validates `input + max_tokens` against the
    window (wire-measured: 839,765 + 262,144 = 1,101,909 -> HTTP 2013
    "context window exceeds limit"; 839,765 + 16,384 -> HTTP 200). The context
    monitor fires at exactly `window - max_tokens`, so the summary request it
    delivers lands on the very iteration where input + max_tokens first
    overflows — without the clamp, the turn that is asked to WRITE the
    summary documents is rejected before the model can answer.

    This is shrink-the-OUTPUT-to-fit, never shrink-the-input: no message is
    ever dropped, shortened or rewritten (invariant 21).

    The estimator (see `_input_tokens`) — the part that must never under-count:

    * The provider's own `usage.prompt_tokens` of the PREVIOUS request, which
      `note_usage` (an AFTER_LLM_CALL hook) records. The loop only ever appends
      to `messages`, so the previous prompt is a PREFIX of the one about to be
      sent, and the provider's number is the exact size of that prefix.
    * PLUS an estimate of just the tail — what was appended since: the last
      assistant message, its tool results, maybe an inbox message — measured at
      `_CHARS_PER_TOKEN` over the characters the transcript gained.
    * PLUS `_tool_schema_tokens(tools)`, ONLY on the estimate path: the
      provider bills the tool schemas as input, so its `prompt_tokens`
      already carries them, but no message does, so a transcript estimate
      alone would miss them.
    * With no measurement yet (the first call, or a provider that reports no
      usage) the whole transcript is estimated at chars/4 instead. That list's
      first entry is the system prompt (coreouto puts it in `messages[0]`;
      `settings["system_prompt"]` is `None`), so the ~61K-token coding-work
      prompt IS counted — by the live list, not by the settings dict.

    Why the provider's number must lead. `_CHARS_PER_TOKEN = 4` over-counts
    English prose — the wire-measured MiniMax ratio is 5.68-5.74 chars/token,
    and the coding-work body's own numbers agree (102,971 chars / 18,065
    tokens = 5.70) — so on its own chars/4 reads a true 738K-token prompt as
    ~1.05M: OVER the window, and the clamp would raise on the very request
    that fits with 261,810 tokens to spare. Taking `max(estimate, measured)`
    does not help: the inflated estimate simply wins. So the measured prefix
    leads and chars/4 is used only for the tail, where it is the conservative
    reading: it over-counts prose, and even where dense content (indented JSON
    tool arguments, CJK text) tokenizes below 4 chars/token the error is
    bounded by the tail, which is one iteration's growth and a tiny fraction of
    a prompt near the window. Over-counting reserves a little less output and
    never more — the safe direction for a clamp. It is NOT exact, and above the
    gate (below) the real count takes over.

    THE GATE — what it costs and what it saves. `provider.count_tokens()` is
    the exact reading: it runs the SAME wire builder as `create()`, so the
    system prompt and the tool schemas are counted too (the estimator cannot
    see the schemas at all). But it is a network round trip, and paying that on
    EVERY loop iteration is a tax the user rejected: a long turn runs hundreds
    of iterations, nearly all of them nowhere near the window. So the counting
    call is made only once the estimator says the session has reached the
    context monitor's own EFFECTIVE INPUT BUDGET — `window - max_output_tokens`
    (737,856 on a 1M window with a 262,144 output cap). That is exactly where
    the monitor starts asking for a summary and where the clamp first matters,
    and it is derived from the same two lookups the monitor uses, so the two
    can never disagree about where "imminent" begins. Below the gate: zero
    counting calls, the cheap estimator decides alone (it may clamp, and it
    never clamps a request that already fits). At or above it: the real count
    leads, once per iteration, for the handful of iterations a summary actually
    takes. The gate decides only WHETHER TO COUNT — never whether to clamp.

    Above the gate a counting failure must not take the turn down. When
    `count_tokens` is absent (OpenAI Chat Completions has no counting API, so
    `getattr` returns `None`), returns `None`, or raises, the estimator's
    reading is used instead — the pre-gate behaviour, which is safe in the
    conservative direction. The refusal below the floor is likewise deferred to
    the counter above the gate, so an estimator that over-counts a prompt near
    the window can never raise on a request the real count says fits.

    The cell is a closure, not a module-level slot: `build_runtime` builds a
    fresh trio per turn (the lifecycle `make_context_monitor` already has), so
    the usage of one turn can never leak into the next and there is no global
    for anything to reset.
    """

    window = get_context_window(model, provider_name)
    if not window:
        return None
    # The floor can never exceed what the window can hold. On a window that
    # cannot fit MIN_MAX_TOKENS of output, a fixed floor would refuse EVERY
    # turn of such a model (no prompt could ever leave it), so the floor
    # becomes half the window instead: any prompt that fits in half the
    # window is sendable, and the sum still never exceeds the window. The
    # hard refusal is thus reserved for a real window that is genuinely full.
    # (The monitor makes the same call when its subtraction yields no usable
    # budget.) On any realistic window this leaves MIN_MAX_TOKENS untouched.
    floor = min(MIN_MAX_TOKENS, window // 2)

    # THE GATE: the occupancy at which counting through the provider becomes
    # worth a network round trip. It is the context monitor's own effective
    # input budget — the SAME `get_max_output_tokens` lookup and the SAME
    # subtraction `make_context_monitor` performs, so the clamp starts paying
    # for exact counts on the very iteration the monitor starts asking for a
    # summary, and never before. (The monitor already ran this lookup in
    # `build_runtime`, so here it is a cache hit.) While the estimator reads
    # below this, no counting call is made at all — that is the whole saving:
    # a turn of N iterations near the window costs one count per iteration
    # only for the few that are AT it, and zero for the rest.
    max_output = get_max_output_tokens(model, provider_name)
    gate = window - max_output if max_output < window else window

    # The provider's count of the prompt it last answered, paired with the
    # character count of that SAME prompt, so the next call can measure what
    # was appended since with the yardstick the estimate already uses.
    last_prompt: tuple[int, int] | None = None  # (prompt_tokens, text_chars)

    def note_usage(*, response: Any = None, messages: Any = None, **_kwargs: Any) -> None:
        """AFTER_LLM_CALL: remember the provider's own count of the prompt it just answered."""
        nonlocal last_prompt
        usage = getattr(response, "usage", None)
        value = getattr(usage, "prompt_tokens", None)
        if isinstance(value, int) and value > 0:
            last_prompt = (value, _text_chars(messages))

    def _input_tokens(messages: Any, tools: Any) -> int:
        """The prompt about to be sent, measured where the provider has measured it.

        With a provider measurement: `prompt_tokens + estimate(delta)`. The
        previous prompt is a PREFIX of this one (the loop only appends), so
        the provider's number is exact for everything but the tail, and only
        the tail — the last assistant message, its tool results, maybe an
        inbox message — is estimated at chars/4. Without one (the first call,
        or a provider that reports no usage): the whole transcript at chars/4.
        Tool schemas are added only on the estimate path: the provider bills
        them as input, so a measured prompt_tokens already carries them.
        """

        chars = _text_chars(messages)
        if last_prompt is not None:
            measured, measured_chars = last_prompt
            return measured + max(0, chars - measured_chars) // _CHARS_PER_TOKEN
        return chars // _CHARS_PER_TOKEN + _tool_schema_tokens(tools)

    def _apply(input_tokens: int, settings: dict[str, Any]) -> None:
        """Refuse or clamp `settings` for a prompt of `input_tokens` — the one writer.

        Shared by both hooks so the floor, the key resolution and the
        "already fits" rule can never differ between them; only the READING
        of `input_tokens` differs (estimated below the gate, counted above).
        """
        headroom = window - input_tokens
        if headroom < floor:
            raise ValueError(
                f"prompt leaves no room to answer: about {input_tokens:,} input tokens in a "
                f"{window:,}-token window leave {headroom:,} for output, below the "
                f"{floor:,}-token floor. Start a new session (summarize, then "
                f"`continue_session`) — no max_tokens value can make this request useful."
            )
        # The key is provider-dependent: coreouto's `normalize_provider_config`
        # renames the canonical `max_tokens` to `max_output_tokens` for the
        # openai-response and google formats, and `settings` holds the RENAMED
        # key. Resolve it from `settings` itself so the clamp writes the one
        # kwarg the provider actually reads (writing `max_tokens` on a google
        # provider would add an unknown kwarg and leave the real cap unclamped).
        key = next((k for k in ("max_tokens", "max_output_tokens") if k in settings), None)
        requested = settings.get(key) if key else None
        # Only an int is clampable: an absent or exotic value is the caller's
        # business, and writing one in would be a silent change of the request.
        if not isinstance(requested, int) or requested <= 0:
            return
        # A request that already fits is left byte-for-byte alone: a normal
        # turn pays nothing but this comparison.
        if requested <= headroom:
            return
        settings[key] = headroom

    def clamp(*, messages: Any = None, tools: Any = None, settings: Any = None, **_kwargs: Any) -> None:
        """BEFORE_PROVIDER_CALL: the cheap estimator, and the gate itself.

        Below the gate the estimator has the final word — it may clamp, and it
        never clamps a request that already fits. At or above the gate this
        hook does NOTHING, not even refuse: the estimator over-counts prose by
        ~1.4x and cannot see the tool schemas, so raising here would refuse a
        request the real count (which `count_and_clamp` is about to take) says
        fits. The decision costs one chars/4 scan and no network call.
        """
        if not isinstance(settings, dict):
            return
        estimated = _input_tokens(messages, tools)
        if estimated >= gate:
            return
        _apply(estimated, settings)

    async def count_and_clamp(
        *,
        provider: Any = None,
        messages: Any = None,
        model: Any = None,
        tools: Any = None,
        settings: Any = None,
        **_kwargs: Any,
    ) -> None:
        """ON_COUNT_TOKENS: the real count, only once the gate is crossed.

        coreouto fires this right after `clamp`, with the same live objects
        plus `provider`. Re-running the estimator here (rather than stashing
        the gate verdict in shared state) keeps the two hooks independent and
        the cell stateless: it is a chars/4 scan, negligible beside the
        network call it decides on.
        """
        if not isinstance(settings, dict):
            return
        estimated = _input_tokens(messages, tools)
        # Below the gate: no count is made and nothing is written. This is the
        # path nearly every iteration of every turn takes, and it is free.
        if estimated < gate:
            return
        # Above the gate: the real count leads. `count_tokens` is deliberately
        # NOT part of coreouto's provider protocol, so discover it with getattr
        # — it exists on anthropic, openai-response and google, and is ABSENT on
        # OpenAI Chat Completions (None here). A counting outage (an absent
        # method, a None answer, or a raised error) falls back to the
        # estimator's reading rather than failing the turn: the estimator is
        # conservative, and losing one exact reading is far cheaper than
        # losing the request that was about to be summarized.
        count = getattr(provider, "count_tokens", None)
        input_tokens = estimated
        if count is not None:
            try:
                counted = await count(messages, model=model, tools=tools)
            except Exception:
                counted = None
            if isinstance(counted, int) and counted > 0:
                input_tokens = counted
        _apply(input_tokens, settings)

    return clamp, count_and_clamp, note_usage
