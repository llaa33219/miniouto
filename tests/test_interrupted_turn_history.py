"""An interrupted or failed turn keeps the transcript the model was already sent.

History used to be snapshotted only at `ON_ITERATION`, which fires AFTER the
assistant message is appended — and a cancelled or failed turn kept that last
snapshot. So everything appended after the last completed iteration vanished:
a message the `BEFORE_LLM_CALL` inbox hook drained (`inbox.drain` unlinks, so
there is no re-delivery), and the turn's own prompt when no iteration ever
completed. The next turn then started from a transcript missing what the model
had already been shown.

Every test here runs a REAL `core.chat.run_chat` turn against the scripted
provider (`tests/harness.py`) — real runtime, hooks, inbox and session file —
and asserts on `provider.requests[i].user_texts()` (what the model was actually
sent) and on `harness.history(session)` (what the next turn will reload).

A turn is stopped deterministically: the scripted handler sets a
`threading.Event` passed as `ChatOptions.cancel_event` once the model has been
sent the message under test, and the supervisor's fast poll
(`WATCHDOG_CHECK_SECONDS = 0.01`) is what observes it. Never a fixed sleep.
"""

from __future__ import annotations

import asyncio
import itertools
import select
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import coreouto as co
import pytest

import harness
from miniouto.core import chat as chat_mod
from miniouto.core import inbox, repetition
from miniouto.core import runtime as rt
from miniouto.core.chat import ChatOptions, LoopCancelledError
from miniouto.storage import sessions as session_store

TOOL_CALL = co.ToolCall(id="c1", name="Bash", arguments={"command": "true"})


@pytest.fixture(autouse=True)
def _fast_watchdog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rt, "WATCHDOG_CHECK_SECONDS", 0.01)


def _tool_step(req: harness.Request) -> co.LLMResponse:
    return co.LLMResponse(content="running a tool", tool_calls=[TOOL_CALL])


async def _park_until_stopped(cancel: threading.Event) -> None:
    """Park inside the LLM call; only the cancel event can end this attempt."""

    cancel.set()
    for _ in range(2_000):
        await asyncio.sleep(0.005)
    raise AssertionError("the supervisor never stopped the parked attempt")



async def _answer(_req: harness.Request) -> co.LLMResponse:
    """The scripted provider's reply once a test's next turn should just finish."""

    return co.LLMResponse(content="answered")


def _stopped_turn(session: str, prompt: str, cancel: threading.Event) -> None:
    with pytest.raises(LoopCancelledError):
        chat_mod.run_chat(
            ChatOptions(prompt=prompt, session=session, cancel_event=cancel), harness.CaptureSink()
        )


def _run_again(provider: harness.ScriptedProvider, session: str, prompt: str) -> str:
    """Continue `session` with a provider that now simply answers.

    The scripted handler is swapped on purpose: the one that parked the
    interrupted turn would park this turn too.
    """

    provider.handler = _answer
    return chat_mod.run_chat(
        ChatOptions(prompt=prompt, session=session, continue_session=True), harness.CaptureSink()
    )


# ── 1. a message drained after the last snapshot, then the turn is cut ────────


def test_a_drained_message_cut_with_the_turn_is_in_the_next_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a tool call, and a message queued the moment its result lands —
    # AFTER the ON_ITERATION snapshot, so only the live list carries it
    session = "itoh-drained-then-cut"
    cancel = threading.Event()
    queued = "please also read the README"

    def after_tool_call(**_kwargs: object) -> None:
        inbox.insert(session, queued, kind=inbox.USER_KIND, source="test")

    async def handler(req: harness.Request) -> co.LLMResponse:
        if req.index == 0:
            return _tool_step(req)
        await _park_until_stopped(cancel)

    provider = harness.install(
        monkeypatch, handler, session=session, after_tool_call=after_tool_call
    )

    # When: the turn is stopped DURING the call that carried the drained message
    _stopped_turn(session, "list the files", cancel)

    # Then: the model WAS sent it (drained at BEFORE_LLM_CALL, so it is unlinked)
    assert provider.for_actor("outo")[1].user_texts() == ["list the files", queued]
    assert inbox.pending_count(session) == 0

    # And it survived the stop: it is in the persisted history …
    assert harness.user_history(session) == ["list the files", queued]

    # … and the NEXT turn's create() carries it. That transcript ends in a user
    # message (the drained one), so the next prompt is FOLDED into it rather
    # than appended — never two consecutive user messages — with the drained
    # message first.
    _run_again(provider, session, "and the tests?")
    assert provider.for_actor("outo")[-1].user_texts() == [
        "list the files", f"{queued}\n\nand the tests?"
    ]


# ── 2. the turn's own prompt, cut before its first response ──────────────────


def test_a_prompt_cut_before_the_first_response_is_in_the_next_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a turn stopped during its very first LLM call — no iteration ever
    # completed, so the ON_ITERATION snapshot never ran
    session = "itoh-prompt-cut"
    cancel = threading.Event()

    async def handler(req: harness.Request) -> co.LLMResponse:
        await _park_until_stopped(cancel)

    provider = harness.install(monkeypatch, handler, session=session)

    # When: the turn is stopped before any response
    _stopped_turn(session, "THE LOST PROMPT", cancel)

    # Then: the prompt was sent, and it is persisted rather than rolled back
    assert provider.for_actor("outo")[0].user_texts() == ["THE LOST PROMPT"]
    assert harness.user_history(session) == ["THE LOST PROMPT"]

    # And the next turn still has it — folded into, since the transcript ends
    # in a user message, so there are never two consecutive user messages
    _run_again(provider, session, "try that again")
    assert provider.for_actor("outo")[-1].user_texts() == ["THE LOST PROMPT\n\ntry that again"]


def test_a_failed_turn_persists_the_transcript_the_model_was_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a turn that FAILS (not a user stop) during the call that carried a
    # drained message
    session = "itoh-failed"
    queued = "the build broke"

    def after_tool_call(**_kwargs: object) -> None:
        inbox.insert(session, queued, kind=inbox.USER_KIND, source="test")

    async def handler(req: harness.Request) -> co.LLMResponse:
        if req.index == 0:
            return _tool_step(req)
        raise RuntimeError("provider exploded")

    provider = harness.install(
        monkeypatch, handler, session=session, after_tool_call=after_tool_call
    )

    # When: the turn fails
    with pytest.raises(RuntimeError, match="provider exploded"):
        chat_mod.run_chat(
            ChatOptions(prompt="run the build", session=session), harness.CaptureSink()
        )

    # Then: the drained message is kept, and the turn is recorded interrupted
    assert provider.for_actor("outo")[1].user_texts() == ["run the build", queued]
    assert harness.user_history(session) == ["run the build", queued]
    assert session_store.load(session).turns[-1].status == session_store.STATUS_INTERRUPTED


# ── 3. KeyboardInterrupt: the TUI stops its chat child with SIGINT ────────────

# A real SIGINT to the MAIN thread is the production shape: `future.result()`
# of run_coroutine_threadsafe raises KeyboardInterrupt there at once while the
# coroutine keeps running. It is raised in a child process so this test can
# never wedge the suite, and the child reports what it saw on disk. The child
# gets its own MINIOUTO_HOME (under the test's tmp_path) so no directory leaks.
_SIGINT_CHILD_SETUP = """
import asyncio, os, sys
os.environ["MINIOUTO_HOME"] = {home!r}
sys.path.insert(0, {tests!r}); sys.path.insert(0, {src!r})
import coreouto as co, pytest, harness
from miniouto.core import chat as chat_mod
from miniouto.core import runtime as rt
from miniouto.storage import sessions as session_store
"""

_SIGINT_CHILD = textwrap.dedent(
    """
    {}
    session = "itoh-sigint"
    async def handler(req):
        print("PARKED", flush=True)
        await asyncio.sleep(3600)
    mp = pytest.MonkeyPatch()
    harness.install(mp, handler, session=session)
    mp.setattr(rt, "WATCHDOG_CHECK_SECONDS", 0.01)
    try:
        chat_mod.run_chat(chat_mod.ChatOptions(prompt="SIGINT PROMPT", session=session))
    except BaseException as exc:
        print("ESCAPED", type(exc).__name__, flush=True)
    turns = session_store.load(session).turns
    print("STATUS", [t.status for t in turns], flush=True)
    print("HISTORY", harness.user_history(session), flush=True)
    os._exit(0)
    """
)


def _write_child(tmp_path: Path, source: str) -> subprocess.Popen[bytes]:
    """Write a SIGINT child script and start it, stdout+stderr piped to us."""

    tests_dir = Path(__file__).resolve().parent
    src_dir = tests_dir.parent / "src"
    home = tmp_path / "home"
    home.mkdir()
    setup = _SIGINT_CHILD_SETUP.format(
        home=str(home), tests=str(tests_dir), src=str(src_dir)
    )
    script = tmp_path / "sigint_child.py"
    script.write_text(source.format(setup), encoding="utf-8")
    # Unbuffered BYTES on purpose: `_read_until` selects on the raw pipe fd,
    # which a text-wrapped, block-buffered stream would hide data from.
    return subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )


def test_a_keyboard_interrupt_persists_the_transcript_and_stamps_the_turn(
    tmp_path: Path,
) -> None:
    # Given: a real run_chat turn parked in its provider call, in a child process
    child = _write_child(tmp_path, _SIGINT_CHILD)
    try:
        # When: the parent sends SIGINT once the child is parked (the TUI's stop)
        assert _read_until(child, "PARKED"), "the child never reached its LLM call"
        child.send_signal(signal.SIGINT)

        # Then: the interrupt still propagates (never swallowed) …
        out = _read_rest(child)
        assert "ESCAPED KeyboardInterrupt" in out

        # … the turn is stamped interrupted NOW rather than left "running" …
        assert "STATUS ['interrupted']" in out, out

        # … and the prompt the model was sent is on disk for the next turn
        assert "HISTORY ['SIGINT PROMPT']" in out, out
    finally:
        _kill(child)


# The RACE an independent review found: the interrupt reaches the main thread
# while a tool result lands, so a message is queued at the very moment of the
# stop. The still-running coroutine used to go on to another LLM call, drain
# the queued message, and write a late answer into the history that had just
# been persisted. The `except BaseException` branch now STOPS the turn before
# persisting (cancel event, future cancel, bounded wait) and the persister
# refuses late writes.
#
# The child's `after_tool_call` hook inserts the message and SIGINTs itself,
# so the two happen in the same instant. Its second provider call PARKS — it
# never answers — so a loop that ran on could only ever surface as a drain or
# a late write, never as a misleading "answer". The child is bounded: the
# parked call is abandoned by `os._exit`, which it always reaches.
_SIGINT_RACE_CHILD = textwrap.dedent(
    """
    {}
    import time
    from miniouto.core import inbox
    session = "itoh-sigint-race"
    TOOL_CALL = co.ToolCall(id="c1", name="Bash", arguments={{"command": "true"}})
    def after_tool_call(**_kwargs):
        inbox.insert(session, "QUEUED-AT-INTERRUPT", kind=inbox.USER_KIND, source="test")
        os.kill(os.getpid(), 2)
    async def handler(req):
        if req.index == 0:
            return co.LLMResponse(content="running a tool", tool_calls=[TOOL_CALL])
        print("SECOND_CALL", flush=True)
        await asyncio.sleep(3600)
    mp = pytest.MonkeyPatch()
    harness.install(mp, handler, session=session, after_tool_call=after_tool_call)
    mp.setattr(rt, "WATCHDOG_CHECK_SECONDS", 0.01)
    try:
        chat_mod.run_chat(chat_mod.ChatOptions(prompt="SIGINT PROMPT", session=session))
    except BaseException as exc:
        print("ESCAPED", type(exc).__name__, flush=True)
    time.sleep(0.5)
    print("STATUS", [t.status for t in session_store.load(session).turns], flush=True)
    print("ROLES", [m["role"] for m in harness.history(session)], flush=True)
    print("USERS", harness.user_history(session), flush=True)
    print("INBOX", inbox.pending_count(session), flush=True)
    os._exit(0)
    """
)


def test_a_sigint_racing_a_tool_result_stops_the_turn_before_persisting(
    tmp_path: Path,
) -> None:
    # Given: a tool result that queues a message and raises SIGINT in the same
    # instant, in a child process
    child = _write_child(tmp_path, _SIGINT_RACE_CHILD)
    try:
        out = _read_rest(child)

        # Then: the interrupt propagated, and the turn was stamped interrupted
        # rather than left "running" on disk
        assert "ESCAPED KeyboardInterrupt" in out, out
        assert "STATUS ['interrupted']" in out, out

        # The turn did NOT outlive its caller: the second (parked) call never
        # answered, so no assistant message landed after the stop — the
        # transcript's last message is the queued one, not a late answer.
        assert "ROLES ['user', 'assistant', 'tool', 'user']" in out, out

        # And the message queued at the interruption is in the persisted
        # transcript — the loss the review measured (drained, then never
        # persisted) cannot recur.
        assert "USERS ['SIGINT PROMPT', 'QUEUED-AT-INTERRUPT']" in out, out
    finally:
        _kill(child)


def test_a_sigint_works_when_the_process_inherited_sig_ign(tmp_path: Path) -> None:
    # Given: a child whose launcher left SIGINT ignored (a shell background job
    # `miniouto chat ... &` without job control, `nohup`, or a non-interactive
    # launcher that never resets SIGINT). Python keeps an inherited SIG_IGN, so
    # a naive SIGINT is dropped by the kernel and the TUI turn stays busy.
    child_src = _SIGINT_CHILD.replace(
        'session = "itoh-sigint"',
        'import signal as _sig\n_sig.signal(_sig.SIGINT, _sig.SIG_IGN)\nsession = "itoh-sigint"',
    )
    child = _write_child(tmp_path, child_src)
    try:
        # When: the TUI's stop (SIGINT) arrives while the turn is parked
        assert _read_until(child, "PARKED"), "the child never reached its LLM call"
        child.send_signal(signal.SIGINT)
        out = _read_rest(child)

        # Then: the child still exits on the interrupt and stamps the turn
        assert "ESCAPED KeyboardInterrupt" in out, out
        assert "STATUS ['interrupted']" in out, out
    finally:
        _kill(child)


def _kill(child: subprocess.Popen[bytes]) -> None:
    if child.poll() is None:
        child.kill()
        child.wait(timeout=10)


def _read_until(child: subprocess.Popen[bytes], marker: str, timeout: float = 30.0) -> bool:
    """True once the child prints a line carrying `marker`; bounded by `timeout`.

    A child that never prints it (a wedged run) must FAIL the test rather
    than hang the suite, so the read is a select() loop on the raw pipe with
    a deadline. Reads bytes because the child's stdout is unbuffered.
    """

    assert child.stdout is not None
    deadline = time.monotonic() + timeout
    line = b""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([child.stdout], [], [], 0.1)
        if not ready:
            continue
        ch = child.stdout.read(1)
        if not ch:
            return False  # EOF: the child died without saying it
        line += ch
        if ch == b"\n":
            if marker in line.decode("utf-8", "replace"):
                return True
            line = b""
    return False


def _read_rest(child: subprocess.Popen[bytes]) -> str:
    try:
        rest, _ = child.communicate(timeout=30)
    except subprocess.TimeoutExpired as exc:
        child.kill()
        rest, _ = child.communicate()
        raise AssertionError(f"the SIGINT'd child never exited; output so far:\n{rest!r}") from exc
    return rest.decode("utf-8", "replace")


# ── 4. the fold: never two consecutive user messages, on ANY attempt ──────────


def _consecutive_user_pairs(messages: list[co.Message]) -> int:
    return sum(
        1
        for a, b in itertools.pairwise(messages)
        if a.role == "user" and b.role == "user"
    )


def test_the_next_prompt_is_folded_into_a_transcript_ending_in_a_user_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a session whose persisted history ends in a user message — here an
    # interrupted turn whose prompt was never answered
    session = "itoh-fold-next-turn"
    cancel = threading.Event()

    async def handler(req: harness.Request) -> co.LLMResponse:
        await _park_until_stopped(cancel)

    provider = harness.install(monkeypatch, handler, session=session)
    _stopped_turn(session, "first ask", cancel)

    # When: the next turn continues that session and is answered normally
    assert _run_again(provider, session, "second ask") == "answered"

    # Then: ONE user message, the earlier one first — never two in a row
    sent = provider.for_actor("outo")[-1]
    assert sent.user_texts() == ["first ask\n\nsecond ask"]
    assert _consecutive_user_pairs(sent.messages) == 0

    # And the persisted transcript carries the fold forward
    assert harness.user_history(session) == ["first ask\n\nsecond ask"]


def test_a_stall_restart_never_carries_two_consecutive_user_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: an attempt whose first iteration is a tool call (so the loop goes
    # on), which then WEDGES inside its second LLM call — nothing happens for
    # longer than API_STALL_TIMEOUT_SECONDS, so only the stall watchdog can end
    # it. It resumes transcript-only from the sanitized live list.
    session = "itoh-fold-stall-restart"
    # NON-zero on purpose: with 0.0 a poll landing in the microsecond between
    # AFTER_TOOL_CALL and the next BEFORE_LLM_CALL counts as a stall and
    # cancels the healthy first iteration. 50 ms is far below the parked
    # call's silence and far above that gap.
    monkeypatch.setattr(rt, "API_STALL_TIMEOUT_SECONDS", 0.05, raising=False)
    calls = 0

    async def handler(req: harness.Request) -> co.LLMResponse:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _tool_step(req)
        if calls == 2:
            for _ in range(2_000):
                await asyncio.sleep(0.005)
            raise AssertionError("never restarted")
        return co.LLMResponse(content="resumed")

    provider = harness.install(monkeypatch, handler, session=session)

    # When: the watchdog cancels the wedged attempt and restarts it
    answer = chat_mod.run_chat(
        ChatOptions(prompt="keep going", session=session), harness.CaptureSink()
    )

    # Then: the resumed attempt finished the turn, and every attempt the model
    # was sent is free of consecutive user messages
    assert answer == "resumed"
    assert calls == 3
    for request in provider.for_actor("outo"):
        assert _consecutive_user_pairs(request.messages) == 0, request.user_texts()
    assert provider.for_actor("outo")[0].user_texts() == ["keep going"]


def test_a_stream_cut_repetition_restart_merges_the_alarm_into_the_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a model that streams the same phrase right up to the phrase
    # threshold and then PARKS — the call never returns, so the assistant
    # message is never appended. The verdict trips mid-flight and the
    # supervisor force-stops the attempt, leaving a live transcript that
    # still ends in the USER prompt.
    session = "itoh-fold-stream-cut-restart"
    fragment = "let me check the parser again. "
    final = "I read the AST instead of grepping."
    calls = 0

    async def handler(req: harness.Request) -> co.LLMResponse:
        nonlocal calls
        if req.actor != "outo":
            return co.LLMResponse(content="unused")
        if any(t.startswith(inbox.ALARM_HEADER) for t in req.user_texts()):
            return co.LLMResponse(content=final)
        calls += 1
        for _ in range(repetition.REPEAT_PHRASE_THRESHOLD):
            await req.stream(fragment)
        for _ in range(2_000):
            await asyncio.sleep(0.005)
        raise AssertionError("the supervisor never force-stopped the runaway stream")

    provider = harness.install(monkeypatch, handler, session=session)
    prompt = "find the bug"

    # When: the turn runs, is cut mid-stream and resumed with the alarm
    answer = chat_mod.run_chat(
        ChatOptions(prompt=prompt, session=session), harness.CaptureSink()
    )

    # Then: the resumed attempt answered, and it was sent ONE user message —
    # the alarm merged into the prompt, never two consecutive user messages
    assert answer == final
    assert calls == 1
    resumed = provider.for_actor("outo")[-1]
    assert _consecutive_user_pairs(resumed.messages) == 0, resumed.user_texts()
    assert len(resumed.user_texts()) == 1
    # And the alarm contract holds: the header is the FIRST line of the merged
    # message, with the original prompt kept behind it
    merged = resumed.user_texts()[0]
    assert merged.splitlines()[0] == inbox.ALARM_HEADER
    assert merged.startswith(inbox.ALARM_HEADER + "\n")
    assert prompt in merged
    assert merged.index(inbox.ALARM_HEADER) < merged.index(prompt)


# ── 5. a message still QUEUED at the interruption is not drained ──────────────


def test_a_message_queued_at_the_interruption_stays_queued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a turn stopped while a message sits in the inbox — queued AFTER the
    # last BEFORE_LLM_CALL drained it, so nothing has delivered it yet
    session = "itoh-still-queued"
    cancel = threading.Event()

    async def handler(req: harness.Request) -> co.LLMResponse:
        inbox.insert(session, "queued at the cut", kind=inbox.USER_KIND, source="test")
        await _park_until_stopped(cancel)

    provider = harness.install(monkeypatch, handler, session=session)
    _stopped_turn(session, "a prompt", cancel)

    # Then: the interrupted turn did NOT drain it — it is neither in what the
    # model was sent nor in the history, and it is still waiting on disk
    assert provider.for_actor("outo")[0].user_texts() == ["a prompt"]
    assert harness.user_history(session) == ["a prompt"]
    assert inbox.pending_count(session) == 1

    # And the next wakeup / TUI poll finds it
    (delivered,) = inbox.drain(session)
    assert delivered.text == "queued at the cut"


# ── 6. a persisted interrupted history has no dangling assistant tool call ────


def test_no_dangling_assistant_tool_call_is_persisted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a turn cut WHILE a tool runs — the assistant message with its tool
    # call is appended, but the result never lands
    session = "itoh-no-dangling"
    cancel = threading.Event()

    async def handler(req: harness.Request) -> co.LLMResponse:
        return _tool_step(req)

    def after_tool_call(**_kwargs: object) -> None:
        cancel.set()

    provider = harness.install(
        monkeypatch, handler, session=session, after_tool_call=after_tool_call
    )

    # When: the turn is stopped right after the tool result
    _stopped_turn(session, "use the tool", cancel)

    # Then: the persisted history carries no assistant tool call without its
    # result — sanitize_history's rule — so the next turn is a valid request
    history = harness.history(session)
    tool_call_ids = {
        tc["id"] for m in history if m["role"] == "assistant" for tc in m.get("tool_calls") or []
    }
    answered = {m["tool_call_id"] for m in history if m["role"] == "tool"}
    assert tool_call_ids <= answered

    # And it reloads into a request the next turn is sent without complaint
    assert _run_again(provider, session, "continue") == "answered"


# ── 7. `_interrupted_history`: the two branches a live list never reaches ─────


def test_a_turn_failing_before_its_first_llm_call_persists_the_loaded_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a session with a finished turn on disk, continued with a prompt —
    # and a runtime whose tool list names a tool that was never registered, so
    # `agent.call` raises BEFORE the first BEFORE_LLM_CALL. No live list is
    # ever captured, so the fallback fold is the only thing that can persist.
    session = "itoh-fallback-fold"
    provider = harness.install(monkeypatch, _answer, session=session)
    assert chat_mod.run_chat(
        ChatOptions(prompt="earlier ask", session=session), harness.CaptureSink()
    ) == "answered"
    assert harness.user_history(session) == ["earlier ask"]
    monkeypatch.setattr(rt, "BASE_TOOLS", ["NoSuchTool"], raising=False)

    # When: the continued turn fails inside agent.call, before any LLM call
    with pytest.raises(KeyError, match="NoSuchTool"):
        chat_mod.run_chat(
            ChatOptions(prompt="the cut prompt", session=session, continue_session=True),
            harness.CaptureSink(),
        )

    # Then: the loop never reached an LLM call (no live list) …
    assert len(provider.for_actor("outo")) == 1

    # … the persisted history is the LOADED history with the prompt folded in
    # — it ends in an assistant message, so the prompt is appended, and the
    # turn is recorded interrupted
    assert harness.user_history(session) == ["earlier ask", "the cut prompt"]
    assert [m["role"] for m in harness.history(session)] == ["user", "assistant", "user"]
    assert session_store.load(session).turns[-1].status == session_store.STATUS_INTERRUPTED


def test_an_interrupted_turn_with_nothing_to_persist_leaves_the_disk_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a session with a finished turn, and `live_messages` reporting no
    # live list — so `_interrupted_history` folds the prompt into a history
    # that is empty too, and there is nothing at all to persist (None)
    session = "itoh-nothing-to-persist"
    provider = harness.install(monkeypatch, _answer, session=session)
    assert chat_mod.run_chat(
        ChatOptions(prompt="earlier ask", session=session), harness.CaptureSink()
    ) == "answered"
    before = harness.history(session)
    monkeypatch.setattr(chat_mod, "live_messages", lambda *_a, **_k: [])
    cancel = threading.Event()

    async def handler(req: harness.Request) -> co.LLMResponse:
        await _park_until_stopped(cancel)

    provider.handler = handler

    # When: a FRESH (not continued) turn on that session is interrupted
    _stopped_turn(session, "a prompt", cancel)

    # Then: nothing was persisted over the existing transcript — the
    # on-disk history is byte-for-byte what it was (`history=None`)
    assert harness.history(session) == before
    assert harness.user_history(session) == ["earlier ask"]
