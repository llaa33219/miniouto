"""The context monitor asks for a summary; nothing summarizes implicitly.

The decision this file locks: miniouto never compacts a conversation on its
own. When a turn's usage reaches the EFFECTIVE input budget (the window minus
the model's max output tokens, i.e. the point at which the provider starts
refusing requests), the monitor inserts ONE request into the session inbox
(core/summary.py owns the
text), the existing BEFORE_LLM_CALL delivery hook hands it to the model as a
user message, and the model decides: write the summary documents, then call
`continue_session`.

Two properties matter equally, and they pull in opposite directions: the
request must arrive before the window runs out, and it must arrive exactly
once — a per-iteration message would train the model to ignore the alarm.
"""

from __future__ import annotations

import coreouto as co
import pytest

import harness
from miniouto.core import chat as chat_mod
from miniouto.core import context, inbox
from miniouto.core import runtime as rt

SESSION = "ctx-trigger"
WINDOW = 1_000


def _usage(prompt_tokens: int) -> co.Usage:
    return co.Usage(
        prompt_tokens=prompt_tokens,
        completion_tokens=1,
        total_tokens=prompt_tokens + 1,
    )


def _response(prompt_tokens: int | None) -> co.LLMResponse:
    return co.LLMResponse(content="ok", usage=None if prompt_tokens is None else _usage(prompt_tokens))


def _monitor(
    monkeypatch: pytest.MonkeyPatch,
    window: int | None = WINDOW,
    max_output: int | None = None,
):
    """A monitor over `window`, whose model's output cap is `max_output`.

    `max_output=None` leaves `get_max_output_tokens` alone: the stubbed
    modelslist answers nothing, so the cap resolves to the 16K floor — which
    is never below a 1000-token window, i.e. every pre-existing test here runs
    in the guard's raw-window fallback and keeps its exact meaning.
    """
    monkeypatch.setattr(context, "get_context_window", lambda *a, **k: window)
    if max_output is not None:
        monkeypatch.setattr(context, "get_max_output_tokens", lambda *a, **k: max_output)
    return context.make_context_monitor(model="m", session=SESSION, provider_name="p")


def _drained() -> list[inbox.InboxMessage]:
    return inbox.drain(SESSION)


# ── the trigger ──────────────────────────────────────────────────────────────


def test_it_stays_silent_below_the_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a monitor whose input budget is 1000 tokens (the 16K output cap
    # does not fit in that window, so the guard's raw-window fallback applies)
    hook = _monitor(monkeypatch)
    assert hook is not None

    # When: an iteration reports one token below the budget
    hook(iteration=1, messages=[co.Message(role="user", content="hi")], response=_response(999))

    # Then: the model is told nothing — there is NO margin: a request of this
    # size still fits, so asking now would be early for early's sake
    assert _drained() == []


def test_at_the_ceiling_it_inserts_exactly_one_summary_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a monitor whose input budget is 1000 tokens
    hook = _monitor(monkeypatch)
    assert hook is not None

    # When: an iteration lands exactly on the budget
    hook(iteration=1, messages=[co.Message(role="user", content="hi")], response=_response(1000))

    # Then: one alarm-kind inbox message, carrying summary.py's header and
    # stamped so a receiver can tell it apart from a delegated run's alarm
    (message,) = _drained()
    assert message.kind == inbox.ALARM_KIND
    assert message.source == context.SUMMARY_SOURCE
    assert message.text.splitlines()[0] == inbox.ALARM_HEADER
    assert message.text.splitlines()[1].startswith("Context budget: 100%")
    assert "(1000/1000 tokens)" in message.text


def test_the_reported_percentage_is_the_measured_one(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a monitor whose input budget is 1000 tokens
    hook = _monitor(monkeypatch)
    assert hook is not None

    # When: the reading overshoots the budget — usage is sampled once per
    # iteration, so the turn can be well past the ceiling by the time the
    # hook sees it
    hook(iteration=1, messages=[], response=_response(1100))

    # Then: the model is told 110%, NOT a flat 100 — an honest over-100
    # reading says the very next request may be refused, which a flat
    # "100% (1100/1000)" would paper over. The figures reconcile with it.
    (message,) = _drained()
    assert message.text.splitlines()[0] == inbox.ALARM_HEADER
    assert message.text.splitlines()[1].startswith("Context budget: 110%")
    assert "(1100/1000 tokens)" in message.text


def test_it_fires_once_per_turn_even_as_usage_keeps_growing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a monitor that already fired
    hook = _monitor(monkeypatch)
    assert hook is not None
    hook(iteration=1, messages=[], response=_response(WINDOW))

    # When: three more iterations report the budget reached again
    for iteration in (2, 3, 4):
        hook(iteration=iteration, messages=[], response=_response(WINDOW))

    # Then: the turn asked exactly once — a repeated alarm is one the model
    # learns to skim
    assert len(_drained()) == 1


def test_a_fresh_turn_gets_its_own_request(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: the previous turn's monitor, which already fired
    first = _monitor(monkeypatch)
    assert first is not None
    first(iteration=1, messages=[], response=_response(WINDOW))

    # When: the next turn builds its own monitor (as build_runtime does)
    second = _monitor(monkeypatch)
    assert second is not None
    second(iteration=1, messages=[], response=_response(WINDOW))

    # Then: the new turn is warned too — the guard is per turn, not per session
    assert len(_drained()) == 2


def test_without_a_window_the_monitor_is_not_registered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: no modelslist answer and no provider override for the window
    monkeypatch.setattr(context, "get_context_window", lambda *a, **k: None)

    # When / Then: no hook exists, because there is no threshold to measure
    assert context.make_context_monitor(model="m", session=SESSION, provider_name="p") is None


def test_the_estimate_stands_in_when_the_provider_reports_no_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a provider that returns no usage at all, and a window of 1000
    hook = _monitor(monkeypatch)
    assert hook is not None
    messages = [co.Message(role="user", content="x" * 4_000)]

    # When: an iteration reports nothing
    hook(iteration=1, messages=messages, response=_response(None))

    # Then: the live transcript is measured instead (4000 chars / 4 = 1000)
    (message,) = _drained()
    assert message.text.splitlines()[0] == inbox.ALARM_HEADER
    assert message.text.splitlines()[1].startswith("Context budget: 100%")


# ── the trigger fires AT the effective input budget, with no margin ──────────
#
# A provider rejects a request as soon as input + max_tokens exceeds the window,
# so the real input ceiling is `window - max_output_tokens` (wire-measured). The
# monitor fires when occupancy reaches that ceiling itself — NOT at a percentage
# of it. A percentage gate double-discounted: it took a fraction of an
# already-reduced ceiling (for MiniMax-M4, 80% of 737,856 = 590,284 — 147,572
# tokens before the provider would have refused anything). The output that
# writes the summary documents is already reserved inside max_tokens, so a
# request at the ceiling still fits and the next one can still answer.


def test_it_fires_on_the_effective_budget_while_still_below_the_raw_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a 1000-token window whose model may emit 300 output tokens, so the
    # provider's real input ceiling is 700 (70% of the raw window)
    hook = _monitor(monkeypatch, window=1000, max_output=300)
    assert hook is not None

    # When: usage reaches that ceiling — only 70% of the raw window, which a
    # raw-window trigger of any kind would never have reached in time
    hook(iteration=1, messages=[], response=_response(700))

    # Then: the request goes out now, exactly at the provider's limit
    (message,) = _drained()
    assert message.text.splitlines()[1].startswith("Context budget: 100%")
    assert "(700/700 tokens)" in message.text


def test_it_stays_silent_just_below_the_effective_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the same 700-token effective budget
    hook = _monitor(monkeypatch, window=1000, max_output=300)
    assert hook is not None

    # When: usage is ONE token below the effective budget
    hook(iteration=1, messages=[], response=_response(699))

    # Then: nothing yet — there is no margin to eat into, but a request of this
    # size still fits, so the turn is not interrupted a single token early
    assert _drained() == []


def test_the_reported_budget_is_the_effective_one_the_percentage_was_taken_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a 1000-token window with a 300-token output cap
    hook = _monitor(monkeypatch, window=1000, max_output=300)
    assert hook is not None

    # When: the reading overshoots the budget (usage is sampled per iteration)
    hook(iteration=1, messages=[], response=_response(770))

    # Then: the figures name the effective budget, so a model reading
    # "110% (770/700)" can reconcile the percentage with the denominator —
    # "110% (770/1000)" would contradict itself
    (message,) = _drained()
    assert message.text.splitlines()[1].startswith("Context budget: 110%")
    assert "(770/700 tokens)" in message.text


# The real model this change was made for. Window and max_tokens are the
# provider's published caps; the budget is their difference, not a derived
# fraction. Pinning the exact boundary here is what keeps a future "safety
# margin" from quietly creeping back in.
_MINIMAX_M4_WINDOW = 1_000_000
_MINIMAX_M4_MAX_TOKENS = 262_144
_MINIMAX_M4_BUDGET = _MINIMAX_M4_WINDOW - _MINIMAX_M4_MAX_TOKENS  # 737,856


def test_the_real_model_fires_exactly_at_its_measured_ceiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: MiniMax-M4 — a 1,000,000 window with a 262,144 max_tokens
    hook = _monitor(monkeypatch, window=_MINIMAX_M4_WINDOW, max_output=_MINIMAX_M4_MAX_TOKENS)
    assert hook is not None
    assert _MINIMAX_M4_BUDGET == 737_856

    # When: usage sits one token under the measured ceiling
    hook(iteration=1, messages=[], response=_response(_MINIMAX_M4_BUDGET - 1))

    # Then: silent — 737,855 still fits, so the turn is left alone
    assert _drained() == []

    # When: usage reaches the measured ceiling — the last input the provider
    # accepts alongside max_tokens
    hook(iteration=2, messages=[], response=_response(_MINIMAX_M4_BUDGET))

    # Then: it fires, reporting 100% of the effective budget with figures
    # the model can reconcile
    (message,) = _drained()
    assert message.text.splitlines()[1].startswith("Context budget: 100%")
    assert "(737856/737856 tokens)" in message.text


def test_the_real_model_does_not_fire_at_the_old_80_percent_mark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the same model, and the occupancy the old gate used to fire at —
    # 80% of the effective budget, 147,572 tokens below the real ceiling
    old_gate = _MINIMAX_M4_BUDGET * 80 // 100
    assert old_gate == 590_284
    hook = _monitor(monkeypatch, window=_MINIMAX_M4_WINDOW, max_output=_MINIMAX_M4_MAX_TOKENS)
    assert hook is not None

    # When: an iteration reports that occupancy, and then some more
    hook(iteration=1, messages=[], response=_response(old_gate))
    hook(iteration=2, messages=[], response=_response(_MINIMAX_M4_BUDGET - 1))

    # Then: still silent — the old margin is gone, and the turn keeps its
    # context until the provider's actual limit
    assert _drained() == []


# ── the guard: an output cap that does not fit the window ────────────────────
#
# `window - max_output` is only a budget when the cap is smaller than the
# window. Otherwise the monitor falls back to the RAW window (not to `None`):
# the window is known, so a ceiling exists. The trigger is still that ceiling
# itself — no percentage, no margin.


def test_an_output_cap_equal_to_the_window_falls_back_to_the_raw_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a window so small the output cap does not fit inside it
    hook = _monitor(monkeypatch, window=1000, max_output=1000)
    assert hook is not None

    # When / Then: the monitor is NOT disabled — it measures against the raw
    # window, and fires when usage reaches it, rather than going dark
    hook(iteration=1, messages=[], response=_response(1000))
    (message,) = _drained()
    assert message.text.splitlines()[1].startswith("Context budget: 100%")
    assert "(1000/1000 tokens)" in message.text


def test_an_output_cap_above_the_window_falls_back_to_the_raw_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the cap exceeds the window outright — the subtraction would be
    # negative, an "absurdly small" budget that must never become a denominator
    hook = _monitor(monkeypatch, window=1000, max_output=4000)
    assert hook is not None

    # When: usage is one token below the raw window
    hook(iteration=1, messages=[], response=_response(999))

    # Then: silent — the fallback ceiling is the RAW window itself, so a
    # negative budget did not make every iteration count as "over"
    assert _drained() == []


def test_the_turn_keeps_its_one_shot_when_the_insert_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a monitor at its ceiling, whose inbox insert fails once
    hook = _monitor(monkeypatch)
    assert hook is not None
    real_insert = inbox.insert
    attempts: list[int] = []

    def flaky_insert(*args: object, **kwargs: object) -> str:
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("disk full")
        return real_insert(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(inbox, "insert", flaky_insert)

    # When: the next two iterations both report a full window
    hook(iteration=1, messages=[], response=_response(WINDOW))
    assert _drained() == []  # the failed insert dropped nothing into the inbox
    hook(iteration=2, messages=[], response=_response(WINDOW))

    # Then: the second iteration retried and landed the request — the turn's
    # one shot is spent on a request that EXISTS, not on one that was lost
    (message,) = _drained()
    assert message.text.splitlines()[1].startswith("Context budget: 100%")
    assert len(attempts) == 2

    # And: the retry is still bounded by the once-per-turn guard
    hook(iteration=3, messages=[], response=_response(WINDOW))
    assert len(_drained()) == 0 and len(attempts) == 2


# ── nothing summarizes implicitly any more ────────────────────────────────────

# The deleted compaction machinery, named indirectly so this guard survives a
# repo-wide grep for the stale symbols it is here to forbid.
_REMOVED = ("make_" + "summarize_hook", "SUMMARIZE_" + "THRESHOLD")


def test_the_implicit_summarizer_is_gone() -> None:
    # Given / When / Then: the compaction hook and its threshold no longer
    # exist — the module keeps the caps lookups and the trigger, nothing else
    assert not hasattr(context, _REMOVED[0])
    assert not hasattr(context, _REMOVED[1])
    assert context.DEFAULT_MAX_OUTPUT_TOKENS == 16_384


def test_no_hook_rewrites_the_live_message_list(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a runtime built for a session with plenty of headroom
    harness.install(monkeypatch, lambda _req: _response(10), session=SESSION)
    rt.build_runtime(
        rt.RuntimeConfig(
            provider_name=harness.PROVIDER_NAME, model="m", style_name=harness.STYLE_NAME,
            session=SESSION,
        )
    )
    messages = [
        co.Message(role="user", content="go"),
        co.Message(role="assistant", content="sure"),
        co.Message(role="user", content="go on"),
    ]
    before = list(messages)
    payload = {
        "iteration": 1,
        "messages": messages,
        "response": _response(10),
        "name": "Bash",
        "arguments": {},
        "result": co.ToolResult(tool_call_id="c1", content="ok"),
        "status_code": None,
        "error_message": "",
        "reaction": "retry",
    }

    # When: every hook that is handed the message list fires on it, repeatedly
    for _ in range(3):
        for event in (co.BEFORE_LLM_CALL, co.ON_ITERATION):
            for hook in co.get_hooks(event):
                hook(**payload)

    # Then: the transcript the model sees is byte-identical afterwards — the
    # only thing this harness writes into a message list is a delivered
    # request, and that arrives through the inbox like any other message
    assert messages == before


def test_continue_session_is_advertised_to_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a freshly built runtime
    harness.install(monkeypatch, lambda _req: _response(10), session=SESSION)
    rt.build_runtime(
        rt.RuntimeConfig(
            provider_name=harness.PROVIDER_NAME, model="m", style_name=harness.STYLE_NAME,
            session=SESSION,
        )
    )

    # Then: the preset carries the tool the summary request tells it to call
    assert "continue_session" in rt.BASE_TOOLS
    assert "continue_session" in co.get_agent_preset("outo").tools


# ── end to end: the request reaches the model as a user message ─────────────


def test_a_full_turn_delivers_the_request_to_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a real turn whose scripted usage reaches the effective input
    # budget on its first response. The window must also hold the prompt with
    # room to answer: the window clamp (BEFORE_PROVIDER_CALL, coreouto 0.12.3)
    # now refuses a request whose input leaves less than the 16,384-token
    # floor, and it trusts the provider's own prompt count — so the output cap
    # must be at least that floor for a turn AT the budget to still be sent.
    # A 32,768 window with a 20,480 cap: budget 12,288, and a prompt reported
    # at exactly the budget leaves 20,480 for the tail the turn then appends
    # (the tool call, its result, the delivered alarm) and still clears the
    # floor. (A 1,000-token window can
    # no longer carry this turn at all.)
    provider_store_window = 32_768
    provider_store_output = 20_480
    budget = provider_store_window - provider_store_output  # the monitor's measure
    answers = iter(["done", "done", "done"])

    async def handler(req: harness.Request) -> co.LLMResponse:
        if req.actor == "outo" and req.index == 0:
            return co.LLMResponse(
                content="working",
                usage=_usage(budget),
                tool_calls=[co.ToolCall(id="c1", name="Bash", arguments={"command": "true"})],
            )
        return co.LLMResponse(content=next(answers), usage=_usage(10))

    provider = harness.install(monkeypatch, handler, session=SESSION)
    _shrink_window(provider_store_window, provider_store_output)
    sink = harness.CaptureSink()

    # When: the turn runs
    answer = chat_mod.run_chat(
        chat_mod.ChatOptions(prompt="build the thing", session=SESSION), sink
    )

    # Then: the request is one of the user messages the model was actually
    # sent, and it was delivered exactly once
    assert answer == "done"
    asked = [t for r in provider.for_actor("outo") for t in r.user_texts()]
    requests = [t for t in asked if t.startswith(inbox.ALARM_HEADER)]
    assert len(requests) == 1
    assert requests[0].splitlines()[0] == inbox.ALARM_HEADER
    assert requests[0].splitlines()[1].startswith("Context budget: 100%")
    assert "continue_session" in requests[0]
    assert inbox.pending_count(SESSION) == 0


def _shrink_window(window: int, max_output: int = 4_096) -> None:
    from miniouto.storage import providers as provider_store

    current = provider_store.get(harness.PROVIDER_NAME)
    assert current is not None
    provider_store.upsert(
        provider_store.Provider(
            **{**current.__dict__, "max_context_window": window, "max_output_tokens": max_output}
        )
    )
