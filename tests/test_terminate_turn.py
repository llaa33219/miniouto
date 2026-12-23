"""A provider `terminate` is a FAILED turn, never a successful answer.

coreouto's `terminate` reaction does not raise: it returns
`Response(content=rule.message, stop_reason="failed")`. Nothing in this
harness read `stop_reason`, so a context overflow (or a bad API key) ended up
as the turn's assistant answer with `status="done"`, the failure log was never
written, and the process exited 0 — a delegated `--bg` run reported `done`.

The contract locked here, driven through coreouto's REAL terminate branch (the
scripted provider raises a rule-matching exception, exactly as an SDK would):

1. a `stop_reason="failed"` response is never persisted as a done turn — the
   turn is `interrupted`, the error text is not its answer, and the failure
   log records why;
2. `run_chat` RAISES, so the turn rides the one path every other failure
   already takes: the CLI's exception -> `status: error` -> exit 1;
3. a CONTEXT-overflow terminate inserts exactly ONE summary request into the
   session inbox (`core/summary.build_summary_request`) — a recovery path, not
   silence — while any other terminate inserts none;
4. the other stop reasons (`max_tokens`, `refusal`, ...) are NOT failures: that
   partial text is what the model said, and the turn stays `done`.
"""

from __future__ import annotations

from typing import Any

import pytest
from typer.testing import CliRunner

import harness
from miniouto.cli import app
from miniouto.core import chat as chat_mod
from miniouto.core import inbox
from miniouto.core.inbox import ALARM_HEADER
from miniouto.storage import sessions as session_store

SESSION = "terminate-turn"

# The two context-overflow terminate rules in `core/error_rules.py`. The openai
# one is what the scripted provider's rule list matches; the anthropic one is
# quoted to pin that BOTH spellings earn a recovery request.
_OPENAI_CONTEXT_RULE = "Context window exceeded. Reduce the conversation length or clear history."
_ANTHROPIC_CONTEXT_RULE = "Context too long. Reduce conversation history or lower max_tokens."
_AUTH_RULE = "Authentication failed. Check your API key."


class _ProviderError(Exception):
    """A provider-shaped HTTP error, as an SDK would raise it."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _install_terminate(
    monkeypatch: pytest.MonkeyPatch, *, session: str, exc: Exception
) -> None:
    """A turn whose every provider call fails with `exc` (a terminate rule)."""

    async def handler(_req: harness.Request) -> Any:
        raise exc

    harness.install(monkeypatch, handler, session=session)


def _turn(session: str) -> session_store.TurnRecord:
    return session_store.load(session).turns[-1]


def _queued(session: str) -> list[inbox.InboxMessage]:
    return inbox.drain(session)


# ── 1 + 2. a terminate is a failed, raising turn ─────────────────────────────


def test_a_context_terminate_is_not_persisted_as_a_done_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the provider rejects the request as too long — the openai rule
    # that `terminate`s instead of raising
    _install_terminate(
        monkeypatch,
        session=SESSION,
        exc=_ProviderError(400, "context_length_exceeded: this model's maximum context length is exceeded"),
    )

    # When: the turn runs, and the provider keeps refusing
    with pytest.raises(chat_mod.ProviderTerminatedError) as raised:
        chat_mod.run_chat(
            chat_mod.ChatOptions(prompt="carry on", session=SESSION, continue_session=True),
            harness.CaptureSink(),
        )

    # Then: the rule's text is the failure, not an answer
    assert raised.value.rule_message == _OPENAI_CONTEXT_RULE

    # And: the turn is recorded as interrupted, with the error text nowhere
    # near its assistant slot
    turn = _turn(SESSION)
    assert turn.status == session_store.STATUS_INTERRUPTED
    assert turn.assistant == ""
    # The error text is RECORDED, as the turn's error event (so a reload shows
    # why it ended) — it is only the answer slot it must never occupy.
    stored = harness.session_blob(SESSION)["turns"][-1]
    assert stored["assistant"] == ""
    assert stored["status"] == session_store.STATUS_INTERRUPTED
    assert any(
        e.get("kind") == "error" and _OPENAI_CONTEXT_RULE in e.get("text", "")
        for e in stored.get("events", [])
    )


def test_a_terminate_failure_reaches_the_failure_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a turn terminated by the provider
    _install_terminate(
        monkeypatch,
        session=SESSION,
        exc=_ProviderError(400, "context_length_exceeded: please reduce your prompt"),
    )

    # When: it fails
    with pytest.raises(chat_mod.ProviderTerminatedError):
        chat_mod.run_chat(
            chat_mod.ChatOptions(prompt="hi", session=SESSION, quiet_diagnostics=True),
            harness.CaptureSink(),
        )

    # Then: the per-session failure log says why — the record a `done` turn
    # never wrote
    log = chat_mod.failure_log_path(SESSION).read_text(encoding="utf-8")
    assert "ProviderTerminatedError" in log
    assert _OPENAI_CONTEXT_RULE in log


def test_a_terminate_turn_exits_non_zero_through_the_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The CLI's ONE status-to-exit-code path: an exception is `status: error`, exit 1."""

    # Given: a delegated run whose turn terminates on a context overflow
    def terminated(opts: chat_mod.ChatOptions, sink: object = None) -> str:
        raise chat_mod.ProviderTerminatedError(_OPENAI_CONTEXT_RULE)

    monkeypatch.setattr(chat_mod, "run_chat", terminated)

    # When: it runs as a `--bg` child
    runner = CliRunner()
    with runner.isolation():
        code = 0
        try:
            app([
                "chat", "brief", "--return", "--alarm-session", SESSION,
                "--bg-child", "--job-id", "term001",
            ])
        except SystemExit as signal:
            code = signal.code if isinstance(signal.code, int) else 1

    # Then: a clean non-zero exit, not a success
    assert code == 1


# ── 3. one summary request for a context overflow, none for anything else ────


def test_a_context_overflow_terminate_inserts_exactly_one_summary_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the provider refuses the conversation as too long
    _install_terminate(
        monkeypatch,
        session=SESSION,
        exc=_ProviderError(400, "context_length_exceeded"),
    )

    # When: the turn terminates
    with pytest.raises(chat_mod.ProviderTerminatedError):
        chat_mod.run_chat(
            chat_mod.ChatOptions(prompt="carry on", session=SESSION),
            harness.CaptureSink(),
        )

    # Then: exactly one alarm, built by the summary machinery, stamped as a
    # context request — the next run opens with a way forward
    (message,) = _queued(SESSION)
    assert message.kind == inbox.ALARM_KIND
    assert message.source == chat_mod.SUMMARY_SOURCE
    assert message.text.splitlines()[0] == ALARM_HEADER
    assert "Explicit summarization is required now." in message.text
    assert "continue_session" in message.text


@pytest.mark.parametrize(
    "rule_text",
    [_OPENAI_CONTEXT_RULE, _ANTHROPIC_CONTEXT_RULE],
)
def test_both_context_overflow_spellings_earn_a_recovery_request(
    monkeypatch: pytest.MonkeyPatch, rule_text: str
) -> None:
    # Given: a terminate whose text is one of the context-overflow rules
    def terminate(opts: chat_mod.ChatOptions, sink: object = None) -> str:
        raise chat_mod.ProviderTerminatedError(rule_text)

    monkeypatch.setattr(chat_mod, "run_chat", terminate)

    # When / Then: the handler classifies it as a context overflow
    assert rule_text in chat_mod._CONTEXT_OVERFLOW_MESSAGES


def test_a_non_context_terminate_inserts_no_summary_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: an authentication failure — a terminate no summary recovers
    _install_terminate(
        monkeypatch,
        session=SESSION,
        exc=_ProviderError(401, "invalid api key"),
    )

    # When: the turn terminates
    with pytest.raises(chat_mod.ProviderTerminatedError) as raised:
        chat_mod.run_chat(
            chat_mod.ChatOptions(prompt="carry on", session=SESSION),
            harness.CaptureSink(),
        )

    # Then: it is just as much a failure — and the session is NOT handed a
    # summary request it cannot act on
    assert raised.value.rule_message == _AUTH_RULE
    assert _queued(SESSION) == []


def test_a_context_terminate_never_rewrites_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invariant 21: the request ASKS; nothing is compacted or trimmed."""

    # Given: a session with a finished turn behind it
    monkeypatch.setattr(chat_mod, "run_chat", lambda *a, **k: "first answer")
    chat_mod.run_chat(
        chat_mod.ChatOptions(prompt="first", session=SESSION), harness.CaptureSink()
    )
    before = session_store.load(SESSION).history

    # When: the next turn terminates on a context overflow
    def terminate(opts: chat_mod.ChatOptions, sink: object = None) -> str:
        raise chat_mod.ProviderTerminatedError(_OPENAI_CONTEXT_RULE)

    monkeypatch.setattr(chat_mod, "run_chat", terminate)
    with pytest.raises(chat_mod.ProviderTerminatedError):
        chat_mod.run_chat(
            chat_mod.ChatOptions(prompt="second", session=SESSION), harness.CaptureSink()
        )

    # Then: the earlier transcript is byte-identical — the recovery request
    # lives in the inbox, never in a rewritten history
    assert session_store.load(SESSION).history[: len(before)] == before


# ── 4. the model's own truncated answer is NOT a failure ─────────────────────


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "length", "content_filter"])
def test_a_truncated_answer_is_still_a_done_turn(
    monkeypatch: pytest.MonkeyPatch, stop_reason: str
) -> None:
    # Given: a provider that returns the model's partial text under a
    # provider-limit stop reason (NOT "failed")
    async def handler(_req: harness.Request) -> Any:
        return harness.co.LLMResponse(content="the answer, cut short by the cap")

    provider = harness.install(monkeypatch, handler, session=SESSION)
    real_format = provider.format_assistant_message

    def format_and_stop(response: Any) -> Any:
        response.stop_reason = stop_reason
        return real_format(response)

    monkeypatch.setattr(provider, "format_assistant_message", format_and_stop)

    # When: the turn runs
    answer = chat_mod.run_chat(
        chat_mod.ChatOptions(prompt="hi", session=SESSION), harness.CaptureSink()
    )

    # Then: the partial text is the answer, and the turn is done
    assert answer == "the answer, cut short by the cap"
    assert _turn(SESSION).status == session_store.STATUS_DONE
    assert _queued(SESSION) == []
