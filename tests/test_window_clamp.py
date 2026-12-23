"""The window clamp: `input + max_tokens` can never exceed the context window.

The decision this file locks: when a provider validates `input + max_tokens`
against the window (wire-measured on MiniMax: 839,765 + 262,144 -> HTTP 2013;
839,765 + 16,384 -> HTTP 200), the ONE place to fix an overflow is the output
budget, right before the call. The hooks are handed the LIVE `settings` dict
and the LIVE `messages` list and shrink the output budget in place — never the
input (invariant 21: no message is dropped or rewritten).

It is the other half of the summary mechanism: the context monitor fires at
exactly `window - max_tokens`, which is also where the sum first overflows, so
without the clamp the request that asks for the summary is rejected before the
model can write a line.

HOW it measures — a GATED count (coreouto >= 0.12.5). Below the monitor's
effective input budget (`window - max_output_tokens`, 737,856 on the real
model) the cheap chars/4 estimator decides alone and NO counting call is made:
a count is a network round trip, and paying it on every iteration is a tax the
user rejected. At or above that budget the real count leads, through
`provider.count_tokens` from an ON_COUNT_TOKENS hook — and when counting is
absent, answers None, or raises, the estimator stands in so a counting outage
never takes the turn down.
"""

from __future__ import annotations

import asyncio
from typing import Any

import coreouto as co
import pytest

import harness
from miniouto.core import chat as chat_mod
from miniouto.core import context
from miniouto.core import runtime as rt

SESSION = "window-clamp"
WINDOW = 1_000_000
REQUESTED = 262_144  # the output cap the parent measured on MiniMax-M4
GATE = WINDOW - REQUESTED  # 737,856: the monitor's effective input budget


def _clamp(monkeypatch: pytest.MonkeyPatch, window: int | None = WINDOW):
    """A (clamp, count_and_clamp, note_usage) trio over `window`, from the real factory.

    The output cap is pinned to REQUESTED so the gate — derived from the SAME
    `get_max_output_tokens` lookup the monitor uses — is the real model's
    737,856, and every test here runs on the real numbers.
    """

    monkeypatch.setattr(context, "get_context_window", lambda *a, **k: window)
    monkeypatch.setattr(context, "get_max_output_tokens", lambda *a, **k: REQUESTED)
    return context.make_window_clamp(model="m", provider_name="p")


class CountingProvider:
    """A provider double exposing the optional `count_tokens` (anthropic-style).

    Answers `count` and records every call; `raises=True` makes the method
    RAISE instead. For the OpenAI Chat Completions shape — no counting API at
    all — use `NoCountingProvider`, which simply has no such attribute.
    """

    def __init__(self, count: int | None, *, raises: bool = False) -> None:
        self.count = count
        self.raises = raises
        self.calls: list[dict[str, Any]] = []

    async def count_tokens(
        self, messages: Any, *, model: str, tools: Any = None, system_prompt: Any = None, **kw: Any
    ) -> int | None:
        self.calls.append({"model": model, "tools": tools, "messages": messages})
        if self.raises:
            raise RuntimeError("counting endpoint is down")
        return self.count


class NoCountingProvider:
    """A provider with NO `count_tokens` — the OpenAI Chat Completions shape.

    `getattr(provider, "count_tokens", None)` is None here, which is the only
    way the hook may discover the method (it is not part of the coreouto
    Provider protocol).
    """


def run(
    hooks: tuple[Any, ...],
    provider: Any,
    messages: Any,
    tools: Any = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fire the hooks exactly as coreouto's loop does, on ONE iteration.

    BEFORE_PROVIDER_CALL (`clamp`, sync) fires first, then ON_COUNT_TOKENS
    (`count_and_clamp`, awaited) with the provider added — the order and the
    objects `_resolve_provider_settings` uses, so what a test asserts on is
    the dict the provider would have received.
    """

    clamp, count_and_clamp = hooks[0], hooks[1]
    settings = settings if settings is not None else {"max_tokens": REQUESTED}
    clamp(messages=messages, tools=tools, settings=settings)
    asyncio.run(
        count_and_clamp(
            provider=provider, messages=messages, model="m", tools=tools, settings=settings
        )
    )
    return settings


def _msg(text: str) -> co.Message:
    return co.Message(role="user", content=text)


def _input_of(tokens: int) -> list[co.Message]:
    """Messages whose chars/4 estimate is exactly `tokens` (no tool schemas)."""

    return [_msg("x" * (tokens * context._CHARS_PER_TOKEN))]


def _response(prompt_tokens: int) -> co.LLMResponse:
    return co.LLMResponse(
        content="ok",
        usage=co.Usage(
            prompt_tokens=prompt_tokens, completion_tokens=1, total_tokens=prompt_tokens + 1
        ),
    )


def _set_window(monkeypatch: pytest.MonkeyPatch, window: int, max_output: int) -> None:
    """Give the harness provider real caps, the way the TUI editor would."""

    from miniouto.storage import providers as provider_store

    current = provider_store.get(harness.PROVIDER_NAME)
    assert current is not None
    provider_store.upsert(
        provider_store.Provider(
            **{**current.__dict__, "max_context_window": window, "max_output_tokens": max_output}
        )
    )


# ── (a) the clamp ────────────────────────────────────────────────────────────


def test_an_overflowing_request_is_clamped_to_exactly_the_headroom(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: 738,190 input tokens on a 1,000,000 window — the parent's
    # measured trigger point — asking for the full 262,144-token output. That
    # is above the gate, so the provider's count is what drives the clamp.
    hooks = _clamp(monkeypatch)
    provider = CountingProvider(738_190)
    settings = {"max_tokens": REQUESTED}

    # When: one iteration runs both hooks as coreouto's loop does
    run(hooks, provider, _input_of(738_190), tools=[], settings=settings)

    # Then: max_tokens is the headroom over the COUNTED input, so the sum is
    # exactly the window — and the count was taken through the provider's API
    assert settings["max_tokens"] == WINDOW - 738_190 == 261_810
    assert len(provider.calls) == 1
    assert provider.calls[0]["model"] == "m"


def test_the_clamp_never_lets_input_plus_max_tokens_exceed_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hooks = _clamp(monkeypatch)
    # The brief's second case: 800,000 input needs a 200,000 ceiling
    settings = run(hooks, CountingProvider(800_000), _input_of(800_000), tools=[])
    assert settings["max_tokens"] == 200_000
    assert 800_000 + settings["max_tokens"] == WINDOW
    # ...and the wire probe's own numbers: 839,765 in, 160,235 out
    settings = run(hooks, CountingProvider(839_765), _input_of(839_765), tools=[])
    assert 839_765 + settings["max_tokens"] == WINDOW


def test_above_the_gate_the_real_count_leads_not_the_estimate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The reason for counting at all. The estimator reads this prompt at
    # 738,190; the provider measures the SAME prompt at 740,000 (it can see
    # the tool schemas the estimator cannot). The clamp must follow the
    # provider's number, exactly — window minus the COUNTED input.
    hooks = _clamp(monkeypatch)
    provider = CountingProvider(740_000)
    settings = {"max_tokens": REQUESTED}
    run(hooks, provider, _input_of(738_190), tools=[], settings=settings)
    assert settings["max_tokens"] == WINDOW - 740_000 == 260_000


def test_above_the_gate_the_estimate_cannot_refuse_what_the_count_says_fits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The estimator over-counts prose ~1.4x. A prompt it reads at 990,000
    # (headroom 10,000, BELOW the floor) is measured by the provider at
    # 740,000 and fits with room to spare. The sync hook must NOT raise on
    # the estimator alone above the gate; the real count decides.
    hooks = _clamp(monkeypatch)
    settings = {"max_tokens": REQUESTED}
    run(hooks, CountingProvider(740_000), _input_of(990_000), tools=[], settings=settings)
    assert settings["max_tokens"] == WINDOW - 740_000


# ── (b) a request that fits is untouched ─────────────────────────────────────


def test_a_request_that_already_fits_is_left_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = _clamp(monkeypatch)
    settings = {"max_tokens": REQUESTED, "temperature": 0.3}

    run(hooks, CountingProvider(600_000), _input_of(600_000), tools=[], settings=settings)

    # Byte-for-byte the same dict — a normal turn pays nothing
    assert settings == {"max_tokens": REQUESTED, "temperature": 0.3}


def test_below_the_gate_no_count_is_made_and_a_fitting_request_is_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # THE GATE. A prompt estimated one token BELOW the monitor's effective
    # input budget is comfortably inside the window: the counting call — a
    # network round trip — must not be made at all, and the request is left
    # exactly as the caller wrote it.
    hooks = _clamp(monkeypatch)
    provider = CountingProvider(999_999)  # would clamp hard if it were asked
    settings = {"max_tokens": REQUESTED, "temperature": 0.3}

    run(hooks, provider, _input_of(GATE - 1), tools=[], settings=settings)

    assert provider.calls == []  # zero counting calls below the gate
    assert settings == {"max_tokens": REQUESTED, "temperature": 0.3}


def test_at_the_gate_the_count_is_made_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The boundary. One token higher — AT the effective input budget, where
    # the monitor starts asking for a summary — the count is taken.
    hooks = _clamp(monkeypatch)
    provider = CountingProvider(GATE)
    settings = {"max_tokens": REQUESTED}

    run(hooks, provider, _input_of(GATE), tools=[], settings=settings)

    assert len(provider.calls) == 1
    # The count confirms the prompt fits (headroom 262,144 == the request):
    # the real count leads, and a fitting request is still left untouched
    assert settings["max_tokens"] == REQUESTED


def test_the_gate_is_the_monitors_own_effective_input_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    # Not a second constant: the gate is window - max_output_tokens, derived
    # from the same lookup the monitor uses — here the real model's 737,856.
    assert GATE == 737_856
    # ...and it follows the output cap, so the two can never disagree: a
    # smaller cap moves both the monitor's trigger and the gate together.
    monkeypatch.setattr(context, "get_context_window", lambda *a, **k: WINDOW)
    monkeypatch.setattr(context, "get_max_output_tokens", lambda *a, **k: 400_000)
    hooks = context.make_window_clamp(model="m", provider_name="p")
    assert hooks is not None
    provider = CountingProvider(100)
    # With the cap at 400,000 the gate is 600,000, so this prompt IS gated
    # (it would be below the 737,856 gate of the 262,144 cap).
    settings = {"max_tokens": 400_000}
    run(hooks, provider, _input_of(650_000), tools=[], settings=settings)
    assert len(provider.calls) == 1


def test_exactly_fitting_is_not_touched_either(monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = _clamp(monkeypatch)
    settings = {"max_tokens": REQUESTED}
    run(hooks, CountingProvider(WINDOW - REQUESTED), _input_of(WINDOW - REQUESTED), settings=settings)
    assert settings["max_tokens"] == REQUESTED


# ── (c) below the floor: refuse, and never reach the provider ────────────────


def test_headroom_below_the_floor_raises_and_the_provider_is_never_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # This prompt is above the gate, so the refusal is the counter's — taken
    # on the REAL count, which agrees there is no room. A ValueError from the
    # hook propagates out of Agent.call() and the provider is never reached.
    hooks = _clamp(monkeypatch)
    settings = {"max_tokens": REQUESTED}
    # 16,383 tokens of headroom: one below the floor
    messages = _input_of(WINDOW - (context.MIN_MAX_TOKENS - 1))
    provider = CountingProvider(WINDOW - (context.MIN_MAX_TOKENS - 1))

    with pytest.raises(ValueError, match="no room to answer"):
        run(hooks, provider, messages, tools=[], settings=settings)
    # The refusal never rewrote the request either
    assert settings == {"max_tokens": REQUESTED}


def test_headroom_exactly_at_the_floor_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = _clamp(monkeypatch)
    provider = CountingProvider(WINDOW - context.MIN_MAX_TOKENS)
    settings = run(hooks, provider, _input_of(WINDOW - context.MIN_MAX_TOKENS), tools=[])
    assert settings["max_tokens"] == context.MIN_MAX_TOKENS


def test_below_the_gate_the_estimator_still_refuses_a_prompt_with_no_room(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Below the gate the estimator has the final word, and it must still
    # refuse: a small output cap makes the gate high while the floor stays at
    # 16K, so a prompt can be below the gate yet leave less than the floor.
    monkeypatch.setattr(context, "get_context_window", lambda *a, **k: WINDOW)
    monkeypatch.setattr(context, "get_max_output_tokens", lambda *a, **k: 8_000)
    hooks = context.make_window_clamp(model="m", provider_name="p")
    assert hooks is not None
    provider = CountingProvider(1)  # must never be reached
    settings = {"max_tokens": 8_000}
    # Gate is 992,000; this prompt is below it with only 16,383 tokens of room
    with pytest.raises(ValueError, match="no room to answer"):
        run(hooks, provider, _input_of(WINDOW - (context.MIN_MAX_TOKENS - 1)), settings=settings)
    assert provider.calls == []


def test_the_floor_is_the_16k_output_floor_invariant_4_pins() -> None:
    assert context.MIN_MAX_TOKENS == context.DEFAULT_MAX_OUTPUT_TOKENS == 16_384


def test_a_window_smaller_than_the_floor_clamps_instead_of_bricking_every_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A 1,000-token window can never leave 16,384 for output, so the floor
    # drops to half the window (500): a prompt that fits in half the window is
    # sendable — refusing would kill every turn of such a model — and the sum
    # still never exceeds the window.
    # The cap (262,144) exceeds this window, so the gate falls back to the RAW
    # window — 1,000 — and a 400-token prompt is below it: the estimator path.
    hooks = _clamp(monkeypatch, window=1_000)
    provider = CountingProvider(1)  # must never be reached
    settings = {"max_tokens": 800}
    run(hooks, provider, _input_of(400), tools=[], settings=settings)
    assert settings == {"max_tokens": 600}  # 1,000 - 400, exactly the headroom
    assert provider.calls == []


def test_a_real_turn_below_the_floor_fails_loudly_without_a_second_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A REAL turn: build_runtime wires the hook, and the scripted provider
    # reports a prompt so large that the NEXT request cannot leave the floor.
    calls: list[harness.Request] = []
    window, out_cap = 65_536, 4_096

    async def handler(req: harness.Request) -> co.LLMResponse:
        calls.append(req)
        # A prompt the provider measures at 65,536 - 16,383 = 49,153: with the
        # tail of one tool call it leaves less than the 16,384 floor. The
        # tool call is what forces a second iteration.
        return co.LLMResponse(
            content="working",
            usage=_response(window - (context.MIN_MAX_TOKENS - 1)).usage,
            tool_calls=[co.ToolCall(id="c1", name="Bash", arguments={"command": "true"})],
        )

    harness.install(monkeypatch, handler, session=SESSION)
    _set_window(monkeypatch, window, out_cap)
    sink = harness.CaptureSink()

    # The refusal propagates out of the turn (chat.py re-raises a loop
    # exception after recording its failure log) — the turn fails LOUDLY
    with pytest.raises(ValueError, match="no room to answer"):
        chat_mod.run_chat(chat_mod.ChatOptions(prompt="go", session=SESSION), sink)

    # Exactly ONE provider call happened (the one that reported the usage);
    # the request that could not fit was never sent
    assert len(calls) == 1


# ── (d) unknown window: a no-op ──────────────────────────────────────────────


def test_an_unknown_window_builds_no_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    # (f) An unknown window is a no-op: no hook at all, so nothing is ever
    # counted, clamped or refused for a cap nobody published.
    assert _clamp(monkeypatch, window=None) is None


def test_without_a_window_nothing_is_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    async def handler(_req: harness.Request) -> co.LLMResponse:
        return _response(1)

    harness.install(monkeypatch, handler, session=SESSION)
    monkeypatch.setattr(context, "get_context_window", lambda *a, **k: None)
    rt.build_runtime(
        rt.RuntimeConfig(
            provider_name=harness.PROVIDER_NAME,
            model="m",
            style_name=harness.STYLE_NAME,
            session=SESSION,
        )
    )
    # (f) Nothing is registered on any of the three events
    assert co.get_hooks(co.BEFORE_PROVIDER_CALL) == []
    assert co.get_hooks(co.ON_COUNT_TOKENS) == []


def test_a_known_window_registers_all_three_hooks(monkeypatch: pytest.MonkeyPatch) -> None:
    async def handler(_req: harness.Request) -> co.LLMResponse:
        return _response(1)

    harness.install(monkeypatch, handler, session=SESSION)
    rt.build_runtime(
        rt.RuntimeConfig(
            provider_name=harness.PROVIDER_NAME,
            model="m",
            style_name=harness.STYLE_NAME,
            session=SESSION,
        )
    )
    assert len(co.get_hooks(co.BEFORE_PROVIDER_CALL)) == 1
    # ...the ON_COUNT_TOKENS counter, which coreouto fires right after it —
    # a genuine coroutine function, since trigger() awaits only those
    (counter,) = co.get_hooks(co.ON_COUNT_TOKENS)
    assert counter.__name__ == "count_and_clamp"
    assert __import__("inspect").iscoroutinefunction(counter)
    # ...and the AFTER_LLM_CALL recorder that feeds the estimator
    assert any(h.__name__ == "note_usage" for h in co.get_hooks(co.AFTER_LLM_CALL))


# ── the estimator: measured where the provider measured, estimated elsewhere ──
#
# Every test in this section runs with a provider that has NO `count_tokens`
# (OPENAI below — the Chat Completions shape). Above the gate that is exactly
# the FALLBACK path (brief item c): getattr finds nothing, the estimator's
# reading leads, and the turn is not failed. Below it, it is the only path.
# Either way these pin the estimator's arithmetic, which the clamp still
# relies on — so each test keeps its exact meaning.


OPENAI = NoCountingProvider()  # no counting API at all


def test_count_tokens_absent_falls_back_to_the_estimator_without_failing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # (c) The OpenAI Chat Completions shape. The prompt is above the gate, so
    # the counter runs — finds no count_tokens — and clamps on the estimator
    # instead, exactly as before. Nothing raises.
    hooks = _clamp(monkeypatch)
    assert getattr(OPENAI, "count_tokens", None) is None
    settings = {"max_tokens": REQUESTED}
    run(hooks, OPENAI, _input_of(800_000), tools=[], settings=settings)
    assert settings["max_tokens"] == 200_000


def test_count_tokens_raising_falls_back_instead_of_failing_the_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # (d) A counting outage: the method exists but the endpoint is down. The
    # estimator's reading is used and the request still goes out clamped.
    hooks = _clamp(monkeypatch)
    provider = CountingProvider(None, raises=True)
    settings = {"max_tokens": REQUESTED}
    run(hooks, provider, _input_of(800_000), tools=[], settings=settings)
    assert len(provider.calls) == 1  # it was tried ...
    assert settings["max_tokens"] == 200_000  # ... and the estimate stood in


def test_count_tokens_answering_none_falls_back_to_the_estimator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The server answered but with no count (coreouto's contract allows None).
    hooks = _clamp(monkeypatch)
    settings = {"max_tokens": REQUESTED}
    run(hooks, CountingProvider(None), _input_of(800_000), tools=[], settings=settings)
    assert settings["max_tokens"] == 200_000


def test_count_tokens_answering_zero_or_negative_is_not_trusted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A non-positive count would read as "all the room in the world" and send
    # an unclamped overflow; it is treated as no answer, not as a measurement.
    hooks = _clamp(monkeypatch)
    settings = {"max_tokens": REQUESTED}
    run(hooks, CountingProvider(0), _input_of(800_000), tools=[], settings=settings)
    assert settings["max_tokens"] == 200_000


def test_the_system_prompt_is_counted_because_it_is_in_the_live_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # coreouto carries the system prompt in messages[0]; settings["system_prompt"]
    # is None. The hook must therefore measure the LIVE list, not the settings.
    hooks = _clamp(monkeypatch)
    system = co.Message(role="system", content="s" * (738_190 * 4))
    settings = {"max_tokens": REQUESTED, "system_prompt": None}
    run(hooks, OPENAI, [system, _msg("hi")], tools=[], settings=settings)
    # "hi" is 2 chars: below one token, so the estimate is still 738,190
    assert settings["max_tokens"] == WINDOW - 738_190


def test_tool_schemas_are_counted_even_though_no_message_carries_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hooks = _clamp(monkeypatch)
    tool = co.Tool(
        name="Bash",
        description="run a shell command",
        parameters={"type": "object", "properties": {"command": {"type": "string"}}},
        handler=None,
    )
    settings = {"max_tokens": REQUESTED}
    run(hooks, OPENAI, _input_of(738_190), tools=[tool], settings=settings)

    schema_tokens = context._tool_schema_tokens([tool])
    assert schema_tokens > 0
    assert settings["max_tokens"] == WINDOW - 738_190 - schema_tokens


def test_tool_schema_tokens_measures_the_real_tool_set() -> None:
    # MEASURED: the real tools are ~8.1K chars of schema, ~2K tokens at chars/4
    from miniouto.core import providers as providers_mod
    from miniouto.tools import registry

    providers_mod.clear_coreouto_state()
    registry.register_all(api_format="openai")
    tools = [t for t in (co.get_tool(n) for n in co.list_tools()) if t is not None]
    assert len(tools) >= 5
    assert 1_500 < context._tool_schema_tokens(tools) < 2_500


def test_the_provider_reported_prompt_tokens_lead_and_only_the_tail_is_estimated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The scenario that makes the measurement essential. A true 738K-token
    # prompt of English prose is ~1.05M tokens at chars/4 — OVER the window —
    # so a pure estimate (or max(estimate, measured)) would REFUSE a request
    # that fits with 261,810 tokens to spare.
    hooks = _clamp(monkeypatch)
    note_usage = hooks[2]

    # Iteration 1: the provider answers a prompt it measures at 738,190
    first = _input_of(1_000)
    run(hooks, OPENAI, first, tools=[], settings={"max_tokens": REQUESTED})
    note_usage(response=_response(738_190), messages=first)

    # Iteration 2: the transcript gained 2,000 chars (500 tokens at chars/4).
    # The provider measured the prefix; the hook must add just the tail.
    grown = [_msg("x" * (1_000 * 4 + 2_000))]
    settings = {"max_tokens": REQUESTED}
    run(hooks, OPENAI, grown, tools=[], settings=settings)

    assert settings["max_tokens"] == WINDOW - (738_190 + 500)


def test_without_a_provider_measurement_the_whole_transcript_is_estimated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A provider that reports no usage at all: chars/4 stands in for everything
    hooks = _clamp(monkeypatch)
    hooks[2](response=co.LLMResponse(content="x", usage=None), messages=_input_of(100))
    settings = {"max_tokens": REQUESTED}
    run(hooks, OPENAI, _input_of(800_000), tools=[], settings=settings)
    assert settings["max_tokens"] == 200_000


def test_a_shrunk_transcript_never_subtracts_from_the_measured_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The history-repair hook can REMOVE messages; the delta must then read 0,
    # never a negative number that would under-count the measured prompt.
    hooks = _clamp(monkeypatch)
    before = _input_of(800_000)
    run(hooks, OPENAI, before, tools=[], settings={"max_tokens": REQUESTED})
    hooks[2](response=_response(800_000), messages=before)
    settings = {"max_tokens": REQUESTED}
    run(hooks, OPENAI, _input_of(100), tools=[], settings=settings)
    assert settings["max_tokens"] == WINDOW - 800_000 == 200_000


def test_estimate_tokens_counts_tool_call_arguments_and_serializes_list_blocks() -> None:
    # MEASURED facts about the estimator the hook reuses (confirmed):
    # tool_calls arguments are str()-ed and counted ...
    call = co.ToolCall(id="c1", name="Bash", arguments={"command": "x" * 400})
    assistant = co.Message(role="assistant", content="", tool_calls=[call])
    assert context._estimate_tokens([assistant]) == len(str(call.arguments)) // 4
    # ... list content blocks are str()-ed, which over-counts the raw text ...
    block_msg = co.Message(role="user", content=[co.TextBlock(type="text", text="hello")])
    assert context._estimate_tokens([block_msg]) == len(str(block_msg.content)) // 4 > 1
    # ... and an empty transcript reads as None, which the hook treats as 0
    assert context._estimate_tokens([]) is None


def test_chars_per_token_stays_at_four_the_conservative_reading() -> None:
    # Kept at 4, not the measured 5.7: it is used only for the UNMEASURED tail,
    # where over-counting reserves less output (never more) — and a 5.7 ratio
    # would under-count dense content (JSON tool arguments, CJK).
    assert context._CHARS_PER_TOKEN == 4


# ── the settings key is the provider's, not the canonical name ─────────────


def test_the_clamp_writes_the_key_the_provider_actually_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # coreouto renames max_tokens -> max_output_tokens for openai-response/google
    hooks = _clamp(monkeypatch)
    # Driven by the REAL count on the counting path: the renamed key is what
    # the counter writes too (openai-response and google both have count_tokens)
    settings = {"max_output_tokens": REQUESTED}
    run(hooks, CountingProvider(800_000), _input_of(800_000), tools=[], settings=settings)
    assert settings == {"max_output_tokens": 200_000}


def test_a_request_without_a_clampable_max_tokens_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hooks = _clamp(monkeypatch)
    settings = {"temperature": 0.5}
    run(hooks, CountingProvider(800_000), _input_of(800_000), tools=[], settings=settings)
    assert settings == {"temperature": 0.5}


# ── a real turn: the provider receives a request that fits ───────────────────


class _RecordingProvider(harness.ScriptedProvider):
    """The scripted provider, also recording the max_tokens each call carried."""

    def __init__(self, handler: Any) -> None:
        super().__init__(handler)
        self.max_tokens: list[Any] = []

    async def create(self, messages: Any, **kwargs: Any) -> Any:
        key = next((k for k in ("max_tokens", "max_output_tokens") if k in kwargs), None)
        self.max_tokens.append(kwargs.get(key) if key else None)
        return await super().create(messages, **kwargs)


def test_a_real_turn_sends_a_max_tokens_that_fits_the_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The exact bug, end to end. The provider reports a prompt AT the window
    # minus the requested output (where the context monitor fires), and then
    # the transcript grows: the next request would overflow. With the clamp
    # the provider is called with a max_tokens that fits, and the turn ends.
    window, out_cap = 65_536, 32_768  # cap >> the 16,384 floor, like the real model
    budget = window - out_cap  # 32,768: where the monitor fires
    answers = iter(["working", "done"])

    async def handler(req: harness.Request) -> co.LLMResponse:
        if req.index == 0:
            return co.LLMResponse(
                content=next(answers),
                usage=_response(budget).usage,
                tool_calls=[co.ToolCall(id="c1", name="Bash", arguments={"command": "true"})],
            )
        return co.LLMResponse(content=next(answers), usage=_response(budget).usage)

    provider = _RecordingProvider(handler)
    harness.install(monkeypatch, handler, session=SESSION)
    monkeypatch.setattr(
        rt, "build_coreouto_provider", lambda p: co.register_provider(p.name, provider)
    )
    _set_window(monkeypatch, window, out_cap)
    sink = harness.CaptureSink()

    answer = chat_mod.run_chat(
        chat_mod.ChatOptions(prompt="build the thing", session=SESSION), sink
    )

    assert answer == "done"
    assert len(provider.max_tokens) == 2
    # Call 1: no measurement yet — the ~2K-token prompt leaves ample room, so
    # the requested cap is sent untouched: a normal turn pays nothing.
    assert provider.max_tokens[0] == out_cap
    # Call 2: the provider measured the prefix at 32,768; the tail (the Bash
    # call and its result) is a few hundred tokens at chars/4. That pushes the
    # input past `window - out_cap`, so the sum would overflow by exactly the
    # tail — and the clamp shrinks the request to EXACTLY the headroom.
    sent = provider.max_tokens[1]
    assert isinstance(sent, int)
    assert window - (budget + 2_000) <= sent < out_cap
    # The invariant, on the real number the provider was handed: the measured
    # input plus the clamped output cannot exceed the window.
    assert budget + sent <= window


class _CountingRecordingProvider(_RecordingProvider):
    """`_RecordingProvider` with a real `count_tokens` — the anthropic shape.

    The count answers whatever `count` says (the server's number, which the
    estimator cannot know) and records every counting call, so a test can
    prove the gate: NO count on the iterations below it, one on those above.
    """

    def __init__(self, handler: Any, count: int) -> None:
        super().__init__(handler)
        self.count = count
        self.count_calls = 0

    async def count_tokens(
        self, messages: Any, *, model: str, tools: Any = None, system_prompt: Any = None, **kw: Any
    ) -> int:
        self.count_calls += 1
        return self.count


def test_a_real_turn_counts_only_once_the_gate_is_crossed_and_the_count_drives_the_clamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The gate and the count, end to end through coreouto's REAL loop and its
    # REAL trigger() — which is what proves the async hook is actually awaited.
    # Three iterations. Iteration 1 has no measurement yet and a ~2K-token
    # prompt: far below the gate, so no count. Every response reports the
    # prompt at the gate, so iterations 2 and 3 are each estimated AT it and
    # each is counted once.
    window, out_cap = 65_536, 32_768
    budget = window - out_cap  # 32,768: the gate, where the monitor fires
    counted = 40_000  # what the SERVER says — 7,232 more than the estimator can see
    answers = iter(["working", "working", "done"])

    async def handler(req: harness.Request) -> co.LLMResponse:
        usage = _response(budget).usage
        if req.index < 2:
            return co.LLMResponse(
                content=next(answers),
                usage=usage,
                tool_calls=[co.ToolCall(id=f"c{req.index}", name="Bash", arguments={"command": "true"})],
            )
        return co.LLMResponse(content=next(answers), usage=usage)

    provider = _CountingRecordingProvider(handler, counted)
    harness.install(monkeypatch, handler, session=SESSION)
    monkeypatch.setattr(
        rt, "build_coreouto_provider", lambda p: co.register_provider(p.name, provider)
    )
    _set_window(monkeypatch, window, out_cap)
    sink = harness.CaptureSink()

    answer = chat_mod.run_chat(
        chat_mod.ChatOptions(prompt="build the thing", session=SESSION), sink
    )

    assert answer == "done"
    assert len(provider.max_tokens) == 3
    # Iteration 1: a ~2K-token prompt, far below the gate. No counting call
    # was made, and the requested cap went out untouched.
    assert provider.max_tokens[0] == out_cap
    # Iterations 2 and 3: the provider's usage put occupancy AT the gate, so
    # each was counted through the provider's own API — exactly two calls.
    assert provider.count_calls == 2
    # ...and on both the clamp is the headroom over the SERVER's count, not
    # over the estimator's (which would have left the full cap alone).
    assert provider.max_tokens[1] == provider.max_tokens[2] == window - counted
    assert counted + provider.max_tokens[1] == window
