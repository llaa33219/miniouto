"""Automatic wake delivery: an inserted message never waits for a manual wakeup.

The rule under test (`core/wake.py:ensure_wake`): whoever inserts a message
into a session makes sure somebody will read it. When the session has a live
owner (`core/owner.py`) the owner's own loop drains the inbox, so nothing is
spawned. When nobody owns the session, ONE detached `miniouto chat --alarms -c
--name <session>` run is spawned per session — the explicit wakeup an operator
would type — and its `spawn-logs/wake-<id>.json` marker stops the next message
from spawning a second one.

Every test runs in a private ``MINIOUTO_HOME``: ownership and wake markers are
per-installation state, and a shared home would let one test's owner suppress
another test's wake.

NO MODEL IS EVER CALLED. An autouse fixture replaces `subprocess.Popen` with a
recording double for the whole module, so a test that (by accident) reaches the
spawn still starts no process — and a test asserting "no spawn" simply reads an
empty list.
"""

from __future__ import annotations

import io
import itertools
import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from miniouto.cli import app as cli_app
from miniouto.cli import chat as chat_mod
from miniouto.cli import message as message_mod
from miniouto.core import inbox, owner, spawn_state, wake
from miniouto.storage import sessions as session_store
from miniouto.storage import settings as settings_store

runner = CliRunner()

# The pid the Popen double reports. It is the test runner's OWN pid: alive for
# the whole run, so a marker carrying it reads as "a live wake run".
_CHILD_PID = os.getpid()


@pytest.fixture(autouse=True)
def _scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private ``MINIOUTO_HOME`` per test, bound into every path holder.

    `storage.paths` derives its directories at import time and `core.inbox` /
    `core.spawn_state` bind theirs from it, so a scratch home has to be pushed
    into each of them — the module constants are what the code reads.
    """

    home = tmp_path / "home"
    for name, sub in (
        ("ROOT", ""),
        ("INBOX_DIR", "inbox"),
        ("SPAWN_LOG_DIR", "spawn-logs"),
        ("SESSION_DIR", "sessions"),
        ("SUBAGENT_RESULTS_DIR", "subagent-results"),
        ("SESSION_CONFIG_DIR", "session-config"),
        ("LOG_DIR", "logs"),
    ):
        monkeypatch.setattr(f"miniouto.storage.paths.{name}", home / sub)
    monkeypatch.setattr(inbox, "INBOX_DIR", home / "inbox")
    monkeypatch.setattr(spawn_state, "SPAWN_LOG_DIR", home / "spawn-logs")
    monkeypatch.setattr(session_store, "SESSION_DIR", home / "sessions")
    monkeypatch.setattr(owner, "OWNERS_DIR", home / "owners")
    settings_store.save(settings_store.Settings(session="", style="default"))
    return home


@pytest.fixture(autouse=True)
def spawned(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record every detached wake spawn instead of starting a process."""

    calls: list[dict[str, Any]] = []

    def fake_popen(argv: list[str], **kwargs: Any) -> object:
        calls.append({"argv": argv, "kwargs": kwargs})
        return SimpleNamespace(pid=_CHILD_PID)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    return calls


def _session() -> str:
    """An existing session (one finished turn), so `--alarms` would accept it."""

    session = f"wake-{os.urandom(4).hex()}"
    session_store.begin_turn(session, "earlier")
    session_store.finish_turn(session, assistant="earlier answer")
    return session


def _insert(session: str, text: str = "hello", *, kind: str = "user", source: str = "cli"):
    """`miniouto message insert`, the door every external writer uses."""

    return runner.invoke(
        message_mod.app,
        ["insert", text, "--session", session, "--kind", kind, "--source", source],
    )


def _queued(session: str, text: str = "wake up") -> str:
    """A session with one message waiting — the state a wake is for."""

    inbox.insert(session, text, kind="alarm", source="spawn")
    return session


def _write_owner(session: str, *, pid: int, boot: str = "another-process-boot") -> None:
    """Write an ownership marker by hand, as some other process would have."""

    owner.claim(session, owner.TUI)
    path = owner.marker_path(session)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.update(pid=pid, boot=boot, start_time=spawn_state.process_start_time(pid))
    path.write_text(json.dumps(payload), encoding="utf-8")

# The real `Popen`, captured at import time: the `spawned` fixture replaces
# `subprocess.Popen` for every test, and `_dead_pid` needs the genuine one.
_REAL_POPEN = subprocess.Popen


def _dead_pid() -> int:
    """A pid that is provably gone: a finished, reaped child."""

    proc = _REAL_POPEN(["true"], stdin=subprocess.DEVNULL)
    proc.wait()
    return proc.pid


def _zombie() -> subprocess.Popen[bytes]:
    """A SIGKILLed child that is deliberately NOT reaped — kernel state `Z`.

    What a force-killed TUI / `chat` leaves behind when its parent never
    waits for it. `os.kill(pid, 0)` still succeeds for it, so a plain pid probe
    reads it as alive. The caller MUST reap it in a `finally` and keep the
    `Popen` referenced until then (see `tests/test_spawn_state.py:_zombie`).
    """

    proc = _REAL_POPEN([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL)
    proc.kill()
    # NEVER `proc.poll()` here: that is `waitpid(WNOHANG)`, which REAPS a child
    # that has already exited — it would dissolve the very zombie being waited
    # for. `/proc` alone decides.
    deadline = time.monotonic() + 10.0
    while True:
        try:
            stat_text = Path(f"/proc/{proc.pid}/stat").read_text(encoding="utf-8")
            state = stat_text[stat_text.rindex(")") + 2 :].split()[0]
        except OSError:
            pytest.fail("the SIGKILLed child was reaped by something else before it was seen")
        except (ValueError, IndexError):
            state = ""
        if state == "Z":
            return proc
        if time.monotonic() > deadline:
            proc.wait()
            pytest.fail("the SIGKILLed child did not become a zombie")
        time.sleep(0.01)


def _job_id(call: dict[str, Any]) -> str:
    return call["argv"][call["argv"].index("--job-id") + 1]


# ── ① an unowned session gets a wake run ────────────────────────────────────


def test_insert_into_an_unowned_session_spawns_one_wake_run(spawned: list) -> None:
    # Given: an existing session nobody is bound to
    session = _session()

    # When: a message is inserted through the CLI
    result = _insert(session)

    # Then: the message is on disk, exit 0, and exactly one wake run detached
    assert result.exit_code == 0
    assert inbox.pending_count(session) == 1
    assert len(spawned) == 1
    # `.output` joins both lanes on this CliRunner; the notice is on stderr in a
    # real process (see the `-a` / `--with-session` tests below), and the id is
    # STILL the first line, which is all a wrapper reads (the
    # TUI's bridge takes stdout's first non-empty line, `bridge.message_insert`)
    first_line = next(line for line in result.output.splitlines() if line.strip())
    assert (inbox.inbox_dir(session) / f"{first_line}.json").is_file()


def test_the_spawned_child_is_the_explicit_alarms_wakeup(spawned: list) -> None:
    # Given: a message inserted into an unowned session
    session = _session()
    _insert(session)

    # Then: the child is THIS interpreter's `miniouto chat`, the `--alarms`
    # wakeup with `-c` and NO prompt — the queued messages are the prompt
    argv = spawned[0]["argv"]
    assert argv[:4] == [sys.executable, "-m", "miniouto", "chat"]
    assert "--alarms" in argv and "-c" in argv
    assert argv[argv.index("--name") + 1] == session
    assert "--bg-child" in argv
    assert _job_id(spawned[0]).startswith("wake-")

    # And there is NO prompt: the command line is exactly the flags, spelled out
    assert argv[4:] == [
        "--alarms",
        "-c",
        "--name",
        session,
        "--bg-child",
        "--job-id",
        _job_id(spawned[0]),
    ]


def test_the_wake_child_is_detached_with_file_stdio_only(
    spawned: list, _scratch_home: Path
) -> None:
    # Given: a wake run was spawned
    session = _session()
    _insert(session)

    # Then: its own session and FILE stdio — never a pipe, never an inherited fd
    kwargs = spawned[0]["kwargs"]
    assert kwargs["start_new_session"] is True
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["stderr"] == subprocess.STDOUT
    log = Path(kwargs["stdout"].name)
    assert log == _scratch_home / "spawn-logs" / f"{_job_id(spawned[0])}.log"


def test_the_spawn_is_recorded_as_a_running_marker(spawned: list) -> None:
    # Given: a wake run just detached
    session = _session()
    _insert(session)
    job_id = _job_id(spawned[0])

    # Then: the marker says running, names the session, and carries the pid
    marker = spawn_state.read_marker(spawn_state.marker_path(job_id))
    assert marker is not None
    assert marker.status == spawn_state.RUNNING
    assert marker.alarm_session == session
    assert marker.session == session
    assert marker.pid == _CHILD_PID
    assert marker.log is not None and marker.log.endswith(f"{job_id}.log")


def test_a_failed_spawn_never_fails_the_insert(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a process that cannot be started at all
    session = _session()

    def boom(argv: list[str], **kwargs: Any) -> object:
        raise OSError("cannot spawn")

    monkeypatch.setattr(subprocess, "Popen", boom)

    # When: a message is inserted anyway
    result = _insert(session)

    # Then: the message IS delivered to the inbox and the command succeeded —
    # the wake is best effort, the insert is not
    assert result.exit_code == 0
    assert inbox.pending_count(session) == 1
    assert "Wake →" not in result.output


def test_an_empty_inbox_is_not_woken(spawned: list) -> None:
    # Given: an unowned, existing session with NOTHING waiting — the state
    # after another drainer took the messages between the insert and the check
    session = _session()

    # When / Then: no wake is spent on a turn `--alarms` would refuse to run
    assert wake.ensure_wake(session) is None
    assert spawned == []


# ── ② a live owner means no spawn ───────────────────────────────────────────


def test_a_session_with_a_live_owner_is_not_woken(spawned: list) -> None:
    # Given: another live process owns the session
    session = _session()
    _write_owner(session, pid=os.getppid())

    # When: a message is inserted
    result = _insert(session)

    # Then: nothing was spawned — that owner's own loop is the delivery
    assert result.exit_code == 0
    assert spawned == []
    assert "Wake →" not in result.output
    assert inbox.pending_count(session) == 1


def test_ensure_wake_is_a_no_op_while_the_owner_is_alive(spawned: list) -> None:
    # Given / When: a claimed session, then a wake requested for it
    session = _session()
    assert owner.claim(session, owner.TUI) is True
    assert wake.ensure_wake(session) is None

    # Then: no spawn, and the marker is still this process's
    assert spawned == []
    assert owner.owner_alive(session) is True


# ── ③ one wake at a time ────────────────────────────────────────────────────


def test_a_running_wake_marker_stops_a_second_spawn(spawned: list) -> None:
    # Given: one message already spawned a wake run, whose marker is running
    session = _session()
    _insert(session)
    _insert(session, "second")

    # Then: the burst cost ONE wake run, not one per message
    assert len(spawned) == 1
    assert inbox.pending_count(session) == 2


def test_ensure_wake_skips_while_a_wake_is_in_flight(spawned: list) -> None:
    # Given: a live wake marker for the session, written as `ensure_wake` does
    session = _queued(_session())
    assert wake.ensure_wake(session) is not None

    # When: it is asked again
    # Then: refused — the first run has the queue
    assert wake.ensure_wake(session) is None
    assert len(spawned) == 1


def test_a_concurrent_insert_sees_the_wake_before_the_process_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two writers inserting at the same instant cost ONE wake, not two.

    `wake_in_flight` reads the marker, so the marker has to exist before any
    other writer can reach the gate. It used to be written AFTER `Popen`:
    while the first writer was inside `Popen`, a second one found no marker,
    passed the gate, and spawned a second run for the same session — two
    drainers on one inbox (`core/inbox.py`: one consumer per session). The
    marker is now written first, carrying the writer's pid + start time.
    """

    # Given: a second writer arrives while the first is INSIDE `Popen`
    session = _queued(_session())
    spawns: list[str] = []

    def slow_popen(argv: list[str], **kwargs: Any) -> object:
        spawns.append(_job_id({"argv": argv}))
        # Re-entrant, like another process mid-insert: by now the first
        # writer has passed every gate and is starting its child.
        assert wake.ensure_wake(session) is None, "the second writer spawned too"
        assert wake.wake_in_flight(session) is True
        return SimpleNamespace(pid=_CHILD_PID)

    monkeypatch.setattr(subprocess, "Popen", slow_popen)

    # When: the first writer asks for a wake
    job_id = wake.ensure_wake(session)

    # Then: exactly one process, and its marker ended up with the real pid
    assert job_id is not None and spawns == [job_id]
    marker = spawn_state.read_marker(spawn_state.marker_path(job_id))
    assert marker is not None and marker.pid == _CHILD_PID
    assert marker.status == spawn_state.RUNNING


def test_the_wake_marker_is_alive_before_the_child_has_a_pid() -> None:
    # The window between the marker's first write and `Popen` returning must
    # still count as "in flight": a fresh `pid=None` legacy marker is in grace
    session = _queued(_session())
    job_id = wake.new_job_id()
    spawn_state.write_marker(
        spawn_state.SpawnMarker(
            id=job_id,
            alarm_session=session,
            session=session,
            started=datetime.now(timezone.utc).isoformat(),
            pid=None,
        )
    )
    assert wake.wake_in_flight(session) is True


def test_a_wake_writer_dying_before_popen_stops_blocking_wakes(
    spawned: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the writer dies between the marker write and `Popen`, its wake is not live."""

    session = _queued(_session())
    spawned: list = []

    def recording_popen(argv: list[str], **kwargs: Any) -> object:
        spawned.append({"argv": argv})
        return dead_writer_popen(argv, **kwargs)

    def dead_writer_popen(argv: list[str], **kwargs: Any) -> object:
        # The marker on disk must carry THIS writer's pid + start time, so
        # once this process is gone the marker reads dead immediately.
        marker = spawn_state.read_marker(
            spawn_state.marker_path(argv[argv.index("--job-id") + 1])
        )
        assert marker is not None
        assert marker.pid == os.getpid()
        assert marker.pid_start_time == spawn_state.process_start_time(os.getpid())
        # Simulate a legacy marker left by a writer that died long ago.
        stale = replace(
            marker,
            pid=None,
            pid_start_time=None,
            started=(datetime.now(timezone.utc) - timedelta(seconds=121)).isoformat(),
        )
        spawn_state.write_marker(stale)
        return SimpleNamespace(pid=_CHILD_PID)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    job_id = wake.ensure_wake(session)
    assert job_id is not None
    # Simulate a legacy marker left by a writer that died long ago.
    stale = replace(
        spawn_state.read_marker(spawn_state.marker_path(job_id)),  # type: ignore[arg-type]
        pid=None,
        pid_start_time=None,
        started=(datetime.now(timezone.utc) - timedelta(seconds=121)).isoformat(),
    )
    spawn_state.write_marker(stale)
    assert wake.wake_in_flight(session) is False
    assert wake.ensure_wake(session) is not None
    assert len(spawned) == 2


def test_a_failed_spawn_closes_the_marker_so_the_next_insert_is_not_blocked(
    spawned: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given: a process that cannot be started
    session = _queued(_session())

    def boom(argv: list[str], **kwargs: Any) -> object:
        raise OSError("cannot spawn")

    monkeypatch.setattr(subprocess, "Popen", boom)

    # When: a wake is asked for and the spawn fails
    assert wake.ensure_wake(session) is None

    # Then: no marker is left claiming a live wake — a `running` marker with
    # no pid would read as alive forever and silence this session for good
    assert wake.wake_in_flight(session) is False
    leftovers = [
        spawn_state.read_marker(path)
        for path in spawn_state.SPAWN_LOG_DIR.glob("wake-*.json")
    ]
    assert [m.status for m in leftovers if m] == ["error"]


def test_a_wake_marker_with_a_recycled_pid_does_not_block_the_next_wake(
    spawned: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given: a wake marker whose pid is alive but was reused by another process
    session = _queued(_session())
    first = wake.ensure_wake(session)
    assert first is not None
    real_reader = spawn_state.process_start_time
    marker = spawn_state.read_marker(spawn_state.marker_path(first))
    assert marker is not None and marker.pid_start_time is not None
    monkeypatch.setattr(
        spawn_state,
        "process_start_time",
        lambda pid: real_reader(pid) + 1 if pid == marker.pid else real_reader(pid),
    )

    # Then: neither `live_wakes` nor `wake_in_flight` reports it, and a new wake spawns
    assert wake.live_wakes(session) == []
    assert wake.wake_in_flight(session) is False
    assert wake.ensure_wake(session) is not None


def test_a_wake_marker_with_a_matching_start_time_stays_live() -> None:
    # Given: a wake marker stamped with the real start time of this process
    session = _queued(_session())
    start = spawn_state.process_start_time(os.getpid())
    spawn_state.write_marker(
        spawn_state.SpawnMarker(
            id=wake.new_job_id(),
            alarm_session=session,
            session=session,
            pid=os.getpid(),
            pid_start_time=start,
        )
    )
    assert wake.wake_in_flight(session) is True
    assert len(wake.live_wakes(session)) == 1


def test_a_finished_wake_marker_does_not_block_the_next_wake(spawned: list) -> None:
    # Given: a wake run that completed and stamped its marker done
    session = _queued(_session())
    job_id = wake.ensure_wake(session)
    spawn_state.finish_marker(job_id, "done")  # type: ignore[arg-type]

    # When: the next message needs a wake
    # Then: one is spawned — a finished run holds nothing
    assert wake.ensure_wake(session) is not None
    assert len(spawned) == 2


def test_a_wake_whose_process_died_does_not_block_the_next_wake(spawned: list) -> None:
    # Given: a wake marker still "running", but its process is gone for good
    session = _session()
    session = _queued(_session())
    first = wake.ensure_wake(session)
    marker = spawn_state.read_marker(spawn_state.marker_path(first))  # type: ignore[arg-type]
    spawn_state.write_marker(replace(marker, pid=_dead_pid()))  # type: ignore[type-var]

    # When: the next message needs a wake
    # Then: one is spawned — a crashed wake must not silence the session forever
    assert wake.ensure_wake(session) is not None
    assert len(spawned) == 2


def test_a_wake_for_another_session_does_not_block_this_one(spawned: list) -> None:
    # Given: a wake in flight for a DIFFERENT session
    other, session = _queued(_session()), _queued(_session())
    assert wake.ensure_wake(other) is not None

    # When: this session needs one too
    # Then: it gets its own — the in-flight check is per session
    assert wake.ensure_wake(session) is not None
    assert len(spawned) == 2


# ── ④ a session that does not exist is never woken ──────────────────────────


def test_a_session_with_no_file_is_not_woken(spawned: list) -> None:
    # Given: a session that was never written (its inbox alone exists)
    missing = f"wake-{os.urandom(4).hex()}"

    # When: a message is inserted into it
    result = _insert(missing)

    # Then: the message is kept, and no wake is spent — `--alarms` would
    # refuse the session ("nothing to wake"), so spawning one is pure waste
    assert result.exit_code == 0
    assert spawned == []
    assert inbox.pending_count(missing) == 1


def test_ensure_wake_without_a_session_file_is_a_no_op(spawned: list) -> None:
    missing = f"wake-{os.urandom(4).hex()}"
    assert wake.ensure_wake(missing) is None
    assert spawned == []


# ── a summarized session is woken where the work continues ───────────────────
#
# `message insert` into a summarized session used to spawn `--name <that
# session>` and tell the user "Wake → spawned" — but `--alarms` REFUSES a
# summarized session (no drain, exit 0), so the message stayed stranded behind
# a reassuring line. The wake goes to the FINAL session of the redirect chain.


def _redirect_chain(*names: str) -> tuple[str, str]:
    """`A→B→C…` from existing sessions; returns `(head, final)`."""

    for name in names:
        session_store.create(name)
    for source, target in itertools.pairwise(names):
        assert session_store.set_redirect(source, target) is True
    return names[0], names[-1]


def test_an_insert_into_a_summarized_session_wakes_the_final_session(spawned: list) -> None:
    # Given: A→B→C, and a message inserted straight into the summarized head
    head, final = _redirect_chain("wake-red-a", "wake-red-b", "wake-red-c")
    inbox.insert(head, "for the summarized session", kind="alarm", source="spawn")

    # When: a wake is asked for the session the message went INTO
    job_id = wake.ensure_wake(head)

    # Then: one wake, named for the session that accepts a wakeup — the one
    # the child would otherwise refuse with "Re-run with --name …"
    assert job_id is not None and len(spawned) == 1
    assert spawned[0]["argv"][spawned[0]["argv"].index("--name") + 1] == final


def test_the_woken_final_session_can_reach_the_summarized_sessions_messages(
    spawned: list,
) -> None:
    """The message is MOVED to where the woken run's drain looks.

    `inbox.drain(name)` follows the chain FROM `name`: the head drains the
    whole chain, the final session drains only itself. Since only the final
    session can be woken, its inbox is where the queued messages have to be
    by the time the child starts — otherwise the wake runs, drains nothing,
    and the message is stranded exactly as before, one directory over.
    """

    head, final = _redirect_chain("wake-mv-a", "wake-mv-b", "wake-mv-c")
    inbox.insert(head, "queued on the head", kind="alarm", source="spawn")
    mid = "wake-mv-b"
    inbox.insert(mid, "queued mid-chain", kind="alarm", source="spawn")

    assert wake.ensure_wake(head) is not None

    assert inbox.pending_count(head) == 0
    assert inbox.pending_count(mid) == 0
    assert [m.text for m in inbox.drain(final)] == ["queued on the head", "queued mid-chain"]


def test_a_live_owner_on_the_final_session_suppresses_the_wake(spawned: list) -> None:
    # Given: the continuing session has a live owner (a TUI is pinned to it)
    head, final = _redirect_chain("wake-own-a", "wake-own-b")
    inbox.insert(head, "hello", kind="alarm", source="spawn")
    assert owner.claim(final, owner.TUI) is True

    # When / Then: nothing is spent and nothing is moved — that owner is the
    # delivery, and a wake would race its poll for the same message
    assert wake.ensure_wake(head) is None
    assert spawned == []
    assert inbox.pending_count(head) == 1


def test_a_wake_already_going_for_the_final_session_is_not_doubled(spawned: list) -> None:
    # Given: a wake in flight for the continuing session
    head, final = _redirect_chain("wake-fly-a", "wake-fly-b")
    inbox.insert(final, "already being read", kind="alarm", source="spawn")
    assert wake.ensure_wake(final) is not None

    # When: a message lands on the summarized head and asks for its own wake
    inbox.insert(head, "another", kind="alarm", source="spawn")

    # Then: refused — one run per final session, whichever name was inserted into
    assert wake.ensure_wake(head) is None
    assert len(spawned) == 1


def test_a_summarized_session_whose_chain_is_all_empty_is_not_woken(spawned: list) -> None:
    head, _final = _redirect_chain("wake-empty-a", "wake-empty-b")

    assert wake.ensure_wake(head) is None
    assert spawned == []


def test_a_message_on_a_later_chain_member_wakes_the_final_session(spawned: list) -> None:
    # Given: the same chain, inserted into the MIDDLE session (it summarizes
    # too, so it is equally refused as a wake name)
    _head, final = _redirect_chain("wake-mid-a", "wake-mid-b", "wake-mid-c")
    inbox.insert("wake-mid-b", "queued mid-chain", kind="alarm", source="spawn")

    job_id = wake.ensure_wake("wake-mid-b")

    assert job_id is not None and len(spawned) == 1
    assert spawned[0]["argv"][spawned[0]["argv"].index("--name") + 1] == final
    assert inbox.pending_count(final) == 1


# ── ⑤ a dead owner is no owner ──────────────────────────────────────────────


def test_an_owner_marker_whose_pid_is_dead_does_not_suppress_the_wake(spawned: list) -> None:
    # Given: a TUI that owned the session and then exited without cleaning up
    session = _session()
    _write_owner(session, pid=_dead_pid())

    # When: a message is inserted
    result = _insert(session)

    # Then: it reads as unowned, and the wake is spawned
    assert result.exit_code == 0
    assert len(spawned) == 1
    assert owner.owner_alive(session) is False


def test_an_owner_marker_naming_a_zombie_does_not_suppress_the_wake(spawned: list) -> None:
    """A force-killed owner that nobody reaped is dead — not "somebody is awake".

    `os.kill(pid, 0)` succeeds for a zombie and `/proc/<pid>/stat` is still
    readable, so the owner marker passes both the pid probe AND the start-time
    identity check — the message then sat behind a process that will never
    drain it. Liveness is decided by the process's THREADS, so it reads as
    unowned and the message gets its wake.
    """

    # Given: an owner marker naming a SIGKILLed, unreaped child, stamped with
    # that child's real start time (a genuine identity match)
    proc = _zombie()
    try:
        session = _session()
        _write_owner(session, pid=proc.pid, boot="the-killed-tui")
        current = owner.read_owner(session)
        assert current is not None and current.start_time is not None  # identity IS intact

        # When: ownership is asked, and a message is inserted
        result = _insert(session)

        # Then: no owner — and the wake is spawned instead of being swallowed
        assert owner.owner_alive(session) is False
        assert result.exit_code == 0
        assert len(spawned) == 1
        assert inbox.pending_count(session) == 1
    finally:
        proc.wait()  # reap: never leak a zombie out of the suite


def test_an_owner_marker_with_a_recycled_live_pid_reads_as_unowned(
    spawned: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given: an owner marker naming a LIVE pid, but a stale start time (pid reuse)
    session = _session()
    _write_owner(session, pid=os.getppid())
    real_reader = spawn_state.process_start_time
    real_start = real_reader(os.getppid())
    assert real_start is not None
    monkeypatch.setattr(
        spawn_state,
        "process_start_time",
        lambda pid: real_start + 1 if pid == os.getppid() else real_reader(pid),
    )
    _queued(session)

    # When: ownership and a wake are asked for
    # Then: the recycled pid is NOT an owner, so a wake IS spawned
    assert owner.owner_alive(session) is False
    assert wake.ensure_wake(session) is not None
    assert len(spawned) == 1


def test_an_owner_marker_with_a_live_pid_and_unreadable_start_time_reads_alive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a live owner marker whose start time cannot be read on this host
    session = _session()
    _write_owner(session, pid=os.getppid())
    monkeypatch.setattr(spawn_state, "process_start_time", lambda _pid: None)
    assert owner.owner_alive(session) is True
    assert wake.ensure_wake(session) is None


def test_a_missing_owner_marker_is_no_owner(spawned: list) -> None:
    session = _session()
    assert owner.owner_alive(session) is False
    assert owner.read_owner(session) is None


def test_a_corrupt_owner_marker_is_no_owner(spawned: list) -> None:
    # Given: an ownership marker that is not JSON at all
    session = _queued(_session())
    owner.marker_path(session).parent.mkdir(parents=True, exist_ok=True)
    owner.marker_path(session).write_text("}{ not json", encoding="utf-8")

    # When / Then: it reads as unowned, never as a refusal to deliver
    assert owner.read_owner(session) is None
    assert owner.owner_alive(session) is False
    assert wake.ensure_wake(session) is not None
    assert len(spawned) == 1


# ── ⑥ the boot id: a recycled pid is not a resurrected owner ────────────────


def test_this_process_stale_marker_with_its_own_pid_reads_as_unowned() -> None:
    # Given: a marker that names THIS pid but was left by an EARLIER process
    # that had the same pid — the one case the pid probe cannot see
    session = _session()
    _write_owner(session, pid=os.getpid(), boot="an-earlier-process-with-my-pid")

    # Then: the boot mismatch is what makes it read "no owner"
    assert owner.owner_alive(session) is False


def test_this_process_current_marker_with_its_own_pid_reads_as_owned() -> None:
    # Given: a marker THIS process wrote (same pid, same boot)
    session = _session()
    assert owner.claim(session, owner.CHAT) is True

    # Then: this very process is a live owner, pid probe or no pid probe
    assert owner.read_owner(session) is not None
    assert owner.read_owner(session).pid == os.getpid()  # type: ignore[union-attr]
    assert owner.owner_alive(session) is True


def test_a_stale_marker_with_this_pid_is_taken_over_on_claim() -> None:
    # Given: a dead claim that happens to carry this process's pid
    session = _session()
    _write_owner(session, pid=os.getpid(), boot="an-earlier-process-with-my-pid")

    # When: this process claims the session
    # Then: the claim succeeds and the marker is now THIS process's
    assert owner.claim(session, owner.TUI) is True
    current = owner.read_owner(session)
    assert current is not None and current.boot != "an-earlier-process-with-my-pid"
    assert current.kind == owner.TUI


def test_the_boot_id_is_minted_once_per_process() -> None:
    # Given / When: two claims from the same process
    a, b = _session(), _session()
    owner.claim(a, owner.CHAT)
    owner.claim(b, owner.CHAT)

    # Then: they share one boot — it identifies the PROCESS, not the claim
    assert owner.read_owner(a).boot == owner.read_owner(b).boot  # type: ignore[union-attr]


# ── ⑦ a TUI interjection is never woken ────────────────────────────────────


def test_a_tui_interjection_does_not_spawn_a_wake(spawned: list) -> None:
    # Given: a session with NO owner marker at all — so the owner check alone
    # would let a wake through
    session = _session()

    # When: the TUI's own mid-turn interjection is inserted
    result = _insert(session, "stop that", kind="user", source="tui")

    # Then: no wake — the TUI owns the session and its poll (or the running
    # turn's inbox hook) delivers, so a wake would race it for the message
    assert result.exit_code == 0
    assert spawned == []
    assert "Wake →" not in result.output
    assert inbox.pending_count(session) == 1


def test_a_non_tui_user_message_still_wakes(spawned: list) -> None:
    # Given: the same kind, a different origin — a script's interjection
    session = _session()

    # When / Then: it IS woken, so the skip is about the TUI, not the kind
    _insert(session, "and also this", kind="user", source="script")
    assert len(spawned) == 1


def test_a_tui_sourced_alarm_is_still_woken(spawned: list) -> None:
    # Given: an alarm that happens to be labelled tui
    session = _session()

    # When / Then: it is woken — the skip is `kind=user AND source=tui`
    _insert(session, "job done", kind="alarm", source="tui")
    assert len(spawned) == 1


# ── ownership: claim / release ──────────────────────────────────────────────


def test_release_removes_only_this_process_own_marker() -> None:
    # Given: this process claimed a session, and ANOTHER process claimed another
    mine, theirs = _session(), _session()
    owner.claim(mine, owner.CHAT)
    _write_owner(theirs, pid=os.getppid())

    # When: both are released
    owner.release(mine)
    owner.release(theirs)

    # Then: mine is gone and theirs is untouched — a release never strips a
    # live owner of the record a message writer needs
    assert owner.marker_path(mine).exists() is False
    assert owner.read_owner(theirs) is not None


def test_release_of_an_unclaimed_session_is_a_no_op() -> None:
    session = _session()
    owner.release(session)  # must not raise
    assert owner.read_owner(session) is None


def test_claim_refuses_while_another_live_process_owns_the_session() -> None:
    # Given: another live process owns the session
    session = _session()
    _write_owner(session, pid=os.getppid(), boot="theirs")

    # When: this process claims it
    # Then: refused, and the other owner's marker is left exactly as it was
    assert owner.claim(session, owner.CHAT) is False
    current = owner.read_owner(session)
    assert current is not None and current.boot == "theirs" and current.pid == os.getppid()


def test_claim_replaces_a_dead_owner() -> None:
    # Given: a session whose owner died
    session = _session()
    _write_owner(session, pid=_dead_pid(), boot="theirs")

    # When / Then: the claim takes it over
    assert owner.claim(session, owner.CHAT) is True
    assert owner.read_owner(session).pid == os.getpid()  # type: ignore[union-attr]


def test_a_marker_is_written_atomically(tmp_path: Path) -> None:
    # Given: a claimed session
    session = _session()
    owner.claim(session, owner.CHAT)

    # Then: exactly one file, the final one — no leftover tmp
    files = sorted(p.name for p in owner.OWNERS_DIR.iterdir())
    assert files == [f"{session}.json"]


def test_read_owner_rejects_a_non_integer_pid() -> None:
    # Given: a marker whose pid is a string, as a hand-edit might leave it
    session = _session()
    owner.marker_path(session).parent.mkdir(parents=True, exist_ok=True)
    owner.marker_path(session).write_text(
        json.dumps({"session": session, "pid": "1234", "boot": "b"}), encoding="utf-8"
    )

    # Then: malformed reads as no owner, never as a TypeError
    assert owner.read_owner(session) is None
    assert owner.owner_alive(session) is False


# ── `chat` claims its session for the turn, and releases it after ────────────


def _answering(monkeypatch: pytest.MonkeyPatch, seen: list) -> None:
    """One turn, one answer — no model, no subprocess."""

    def fake_run_chat(opts: Any, sink: Any = None) -> str:
        seen.append(opts)
        return "ANSWER"

    monkeypatch.setattr(chat_mod, "run_chat", fake_run_chat)


def _chat(*args: str) -> tuple[int, str]:
    """Invoke the real entrypoint, `app(argv)` — argv normalisation included."""

    from miniouto.cli import app

    with runner.isolation() as streams:
        code = 0
        try:
            app(["chat", *args])
        except SystemExit as exit_signal:
            code = exit_signal.code if isinstance(exit_signal.code, int) else 1
        out = "".join(s.getvalue().decode("utf-8", "replace") for s in streams)
    return code, out


def test_a_chat_run_owns_its_session_only_while_the_turn_runs(
    monkeypatch: pytest.MonkeyPatch, spawned: list
) -> None:
    # Given: a session a chat run is about to turn in
    session = _session()
    seen: list[Any] = []
    owners_during_turn: list[bool] = []
    _answering(monkeypatch, seen)

    def recording(opts: Any, sink: Any = None) -> str:
        owners_during_turn.append(owner.owner_alive(opts.session))
        return "ANSWER"

    monkeypatch.setattr(chat_mod, "run_chat", recording)

    # When: the run goes through the CLI
    code, _ = _chat("do the work", "--name", session)

    # Then: owned DURING the turn, released once it is over
    assert code == 0
    assert owners_during_turn == [True]
    assert owner.owner_alive(session) is False
    assert owner.read_owner(session) is None


def test_the_chat_owner_marker_names_the_chat_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _session()
    seen: list[Any] = []
    kinds: list[str] = []
    _answering(monkeypatch, seen)

    def recording(opts: Any, sink: Any = None) -> str:
        current = owner.read_owner(opts.session)
        kinds.append(current.kind if current else "")
        return "ANSWER"

    monkeypatch.setattr(chat_mod, "run_chat", recording)
    _chat("do the work", "--name", session)
    assert kinds == [owner.CHAT]


def test_the_owner_marker_is_released_when_the_turn_raises(
    monkeypatch: pytest.MonkeyPatch, spawned: list
) -> None:
    # Given: a turn that blows up
    session = _session()

    def boom(opts: Any, sink: Any = None) -> str:
        raise RuntimeError("the model is down")

    monkeypatch.setattr(chat_mod, "run_chat", boom)

    # When: it runs (a plain run lets the turn's own exception propagate)
    with pytest.raises(RuntimeError, match="the model is down"):
        _chat("do the work", "--name", session)

    # Then: the marker did not outlive the failure — a crashed run must not
    # read as a live owner forever
    assert owner.read_owner(session) is None


# ── (e) a wake run re-checks its inbox before it exits ──────────────────────
#
# A message can land while the wake run's OWN turn is running — after the drain
# that built the prompt, before the process is gone. The run must not drain it
# itself (a one-shot never waits on its own inbox), so it asks for the NEXT wake
# run on its way out. The chain is bounded.


def _wake_run(session: str, depth: int = 0) -> Any:
    """The `_Run` a detached wake run resolves to, at `depth` in its chain."""

    return chat_mod._Run(
        prompt="earlier message",
        session=session,
        style="default",
        role=None,
        provider=None,
        model=None,
        reasoning=None,
        use_subagent_provider=False,
        max_tokens=None,
        temperature=None,
        continue_session=True,
        answer_only=False,
        with_session=False,
        job_id=wake.new_job_id(depth),
        bg_child=True,
    )


def _in_flight_marker(job_id: str, session: str) -> None:
    """The marker a wake run writes for ITSELF while it works (`_marker`)."""

    spawn_state.write_marker(
        spawn_state.SpawnMarker(
            id=job_id,
            alarm_session="",
            session=session,
            started="2026-01-01T00:00:00",
            pid=os.getpid(),
        )
    )


def test_a_wake_run_with_an_empty_inbox_chains_nothing(spawned: list) -> None:
    # Given: a wake run about to exit, with nothing left in its session
    session = _session()
    run = _wake_run(session)
    _in_flight_marker(run.job_id, session)

    # When: it checks before leaving
    note = chat_mod._rewake_before_exit(run, "done")

    # Then: no successor, no note
    assert note is None
    assert spawned == []


def test_a_wake_run_with_a_late_message_chains_one_more_wake(spawned: list) -> None:
    # Given: a wake run about to exit, and a message that arrived mid-turn
    session = _session()
    run = _wake_run(session)
    _in_flight_marker(run.job_id, session)
    inbox.insert(session, "arrived while you were answering", kind="alarm", source="spawn")

    # When: it checks before leaving
    note = chat_mod._rewake_before_exit(run, "done")

    # Then: its OWN marker is finished first (else the duplicate check would
    # refuse), and exactly one successor — one deeper — was detached
    assert note is None
    assert len(spawned) == 1
    finished = spawn_state.read_marker(spawn_state.marker_path(run.job_id))
    assert finished is not None and finished.status == "done"
    successor = _job_id(spawned[0])
    assert wake.chain_depth(successor) == 1
    assert spawned[0]["argv"][spawned[0]["argv"].index("--name") + 1] == session


def test_a_wake_run_that_still_holds_its_claim_chains_one_more_wake(spawned: list) -> None:
    """The PRODUCTION shape of the test above: the run owns its session.

    `_run_foreground` claims `run.session` before the turn and releases it in
    a `finally` that runs AFTER `_rewake_before_exit`. So the exit check sees
    its OWN live marker, and `ensure_wake`'s first gate ("a live owner drains
    it") used to read that as "somebody is awake here" and spawn nothing —
    a late message then sat until the next external insert. (Reviewer
    blocker: `claim_held=True spawned=0`.) The claim-free shape above stays
    green either way; this one is the path a real wake run takes.
    """

    # Given: a wake run mid-exit, with the claim `_run_foreground` left on it
    session = _session()
    run = _wake_run(session)
    _in_flight_marker(run.job_id, session)
    inbox.insert(session, "arrived while you were answering", kind="alarm", source="spawn")
    assert owner.claim(session, owner.CHAT) is True
    assert owner.owner_alive(session) is True  # the gate that swallowed the chain

    # When: it checks before leaving
    note = chat_mod._rewake_before_exit(run, "done")

    # Then: the successor IS detached, the claim is let go so it could be, and
    # a second check of the same run does not spawn a second successor
    assert note is None
    assert len(spawned) == 1
    assert wake.chain_depth(_job_id(spawned[0])) == 1
    assert owner.read_owner(session) is None
    # And `_run_foreground`'s own `finally` release is harmless on it
    owner.release(session)
    assert owner.read_owner(session) is None


def test_a_wake_run_giving_up_keeps_its_claim(spawned: list) -> None:
    """The give-up branch is not an exit into a successor: the claim stays.

    No wake is asked for there, so nothing is left waiting on an owner that
    is about to vanish — and the operator's manual `chat --alarms` is the
    next reader. Releasing here would only advertise "unowned" for the rest
    of this process's exit.
    """

    session = _session()
    run = _wake_run(session, depth=chat_mod.MAX_REWAKE_CHAIN)
    _in_flight_marker(run.job_id, session)
    inbox.insert(session, "still coming", kind="alarm", source="spawn")
    assert owner.claim(session, owner.CHAT) is True

    note = chat_mod._rewake_before_exit(run, "done")

    assert note is not None
    assert spawned == []
    assert owner.owner_alive(session) is True


def test_a_chained_wake_is_bounded_and_leaves_a_note(spawned: list) -> None:
    # Given: a wake run at the chain bound, with messages STILL arriving
    session = _session()
    run = _wake_run(session, depth=chat_mod.MAX_REWAKE_CHAIN)
    _in_flight_marker(run.job_id, session)
    inbox.insert(session, "still coming", kind="alarm", source="spawn")

    # When: it checks before leaving
    note = chat_mod._rewake_before_exit(run, "done")

    # Then: the loop stops — no successor — and the caller is handed the note
    assert spawned == []
    assert note is not None
    assert f"after {chat_mod.MAX_REWAKE_CHAIN} chained wake(s)" in note
    assert f"--name {session}" in note, "the note says how to drain it by hand"


def test_the_give_up_note_lands_in_the_wake_runs_log(spawned: list, _scratch_home: Path) -> None:
    # Given: a wake run that gave up on its chain
    session = _session()
    run = _wake_run(session, depth=chat_mod.MAX_REWAKE_CHAIN)
    _in_flight_marker(run.job_id, session)
    log = _scratch_home / "spawn-logs" / f"{run.job_id}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("the turn's output\n", encoding="utf-8")
    spawn_state.write_marker(
        replace(  # type: ignore[type-var]
            spawn_state.read_marker(spawn_state.marker_path(run.job_id)),  # type: ignore[arg-type]
            log=str(log),
        )
    )
    inbox.insert(session, "still coming", kind="alarm", source="spawn")
    note = chat_mod._rewake_before_exit(run, "done")
    assert note is not None

    # When: the caller stamps it
    chat_mod._stamp_note(run.job_id, note)

    # Then: the run's own output is still there, and the note follows it
    text = log.read_text(encoding="utf-8")
    assert text.startswith("the turn's output\n")
    assert note in text


def test_a_failed_wake_run_chains_nothing(spawned: list) -> None:
    # Given: a wake run whose turn FAILED, and a message still waiting
    session = _session()
    run = _wake_run(session)
    _in_flight_marker(run.job_id, session)
    inbox.insert(session, "still waiting", kind="alarm", source="spawn")

    # When: it checks before leaving
    # Then: no successor — re-spawning a wake that just failed is a retry loop
    # with nobody to stop it; the messages wait for the operator instead
    assert chat_mod._rewake_before_exit(run, "error") is None
    assert spawned == []


def test_an_ordinary_run_never_chains_a_wake(spawned: list) -> None:
    # Given: an ORDINARY run (not a wake) with a message that arrived mid-turn
    session = _session()
    run = chat_mod._Run(
        prompt="do the work",
        session=session,
        style="default",
        role=None,
        provider=None,
        model=None,
        reasoning=None,
        use_subagent_provider=False,
        max_tokens=None,
        temperature=None,
        continue_session=False,
        answer_only=False,
        with_session=False,
    )
    inbox.insert(session, "arrived late", kind="alarm", source="spawn")

    # When / Then: it answers and dies — the message is the next wakeup's
    # business, never this run's (`tests/test_chat_wakeup.py`)
    assert chat_mod._rewake_before_exit(run, "done") is None
    assert spawned == []


def test_chain_depth_reads_only_its_own_suffix() -> None:
    # A wake id is `wake-<ts>-<hex>`, optionally `#<depth>`; the timestamp and
    # the hex must never be mistaken for a depth
    assert wake.chain_depth(wake.new_job_id()) == 0
    assert wake.chain_depth(wake.new_job_id(2)) == 2
    assert wake.chain_depth("wake-20260101-000000-abc123") == 0
    assert wake.chain_depth("wake-20260101-000000-abc123#7") == 7
    assert wake.is_wake("wake-20260101-000000-abc123#7") is True
    assert wake.is_wake("abc123") is False


# ── (d) the TUI claims its pinned session, and lets go when it leaves ───────
#
# `_pin_session` is the ONE production pin (a picker pick, a hand-off, the
# mint, a redirect). The ownership marker moves with it, so a message writer
# sees a live owner on exactly the session this TUI polls.


@pytest.fixture
def tui(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A headless TUI whose publish lane is stubbed (it is a CLI subprocess)."""

    from miniouto.cli.tui import app as app_module
    from miniouto.cli.tui import bridge

    monkeypatch.setattr(bridge, "config_set_active_session", lambda name: None)
    monkeypatch.setattr(app_module.ChatTUI, "_publish_session", lambda self, name: None)
    return app_module.ChatTUI(terminal=None)


def _settle_inbox_cache(tui: Any, session: str) -> None:
    """Mark the session's inbox as listed-and-cached for the next poll tick.

    `_pending_inbox` compares the inbox directory against a cached signature,
    and on a difference hands the fresh listing to `run_worker` — an
    `asyncio.ensure_future`, which needs a running-policy loop. These tests
    drive the tick synchronously with no loop at all, and the claim under test
    is decided BEFORE the inbox is read, so the cache is set to whatever is on
    disk now: the tick takes the re-claim and returns without a worker.
    """

    from miniouto.cli.tui import app as app_module

    tui._inbox_signature[session] = app_module._inbox_signature(session)
    tui._inbox_cache[session] = []


def test_an_unpinned_tui_owns_nothing(tui: Any) -> None:
    # Given: a TUI that has not yet adopted a session
    # Then: it owns nothing — a message writer would see no owner
    assert owner.OWNERS_DIR.exists() is False or not any(owner.OWNERS_DIR.iterdir())


def test_pinning_a_session_claims_it_for_the_tui(tui: Any, spawned: list) -> None:
    # Given: an existing session nobody owns
    session = _session()

    # When: the TUI pins it
    tui._pin_session(session)

    # Then: this process is the live owner, and the marker says it is a TUI
    assert owner.owner_alive(session) is True
    current = owner.read_owner(session)
    assert current is not None and current.kind == owner.TUI and current.pid == os.getpid()
    # And a message inserted now is NOT woken: the TUI's own poll delivers
    _insert(session)
    assert spawned == []


def test_repinning_releases_the_previous_session(tui: Any) -> None:
    # Given: a TUI pinned to one session
    first, second = _session(), _session()
    tui._pin_session(first)

    # When: the operator picks another session
    tui._pin_session(second)

    # Then: the marker followed — the old one is unowned, the new one is not
    assert owner.read_owner(first) is None
    assert owner.owner_alive(second) is True


def test_a_refused_pin_is_reclaimed_on_the_next_poll_tick(tui: Any, spawned: list) -> None:
    """The hand-off shape: the child owns the new session when the pin lands.

    `_apply_handoff` has the chat child claim the new session, and the TUI
    pins it from the child's stdout marker WHILE that child is still alive —
    so `_pin_session`'s claim is refused. The child then exits and releases,
    leaving the session unowned under a TUI that keeps polling it: every
    later external insert would spawn a wake and race this poll for the
    drain. The poll tick takes the claim back once nobody holds it.
    """

    # Given: the pinned session is owned by ANOTHER live process (the child)
    session = _session()
    _write_owner(session, pid=os.getppid(), boot="the-chat-child")
    tui._pin_session(session)
    assert tui._session_assigned is True
    assert owner.read_owner(session).boot == "the-chat-child"  # type: ignore[union-attr]
    # …and an insert now is not woken (the child is the owner), as before
    _insert(session)
    assert spawned == []
    # The queued message is NOT this test's subject (the re-claim is decided
    # before the inbox is read), so the tick must not go looking for a worker.
    _settle_inbox_cache(tui, session)

    # When: the child exits (its marker is now a dead pid) and the poll ticks
    _write_owner(session, pid=_dead_pid(), boot="the-chat-child")
    tui._deliver_pending_messages()

    # Then: the session is this TUI's again — a writer sees the live owner
    current = owner.read_owner(session)
    assert current is not None and current.kind == owner.TUI and current.pid == os.getpid()

    # And the tick started no worker — the re-claim is the whole of this test,
    # so the tick must not need the event loop a headless TUI does not have.
    assert tui._workers._tasks == []


def test_a_poll_tick_does_not_rewrite_a_marker_the_tui_already_holds(tui: Any) -> None:
    # Given: a TUI holding its own claim, stamped with a start time to compare
    session = _session()
    tui._pin_session(session)
    _settle_inbox_cache(tui, session)
    marker = owner.marker_path(session)
    first = marker.read_text(encoding="utf-8")

    # When: the poll ticks twice more
    tui._deliver_pending_messages()
    tui._deliver_pending_messages()

    # Then: nothing was rewritten — the re-claim is gated on "no live owner"
    assert marker.read_text(encoding="utf-8") == first
    # And the ticks started no worker (see `_settle_inbox_cache`).
    assert tui._workers._tasks == []


def test_an_unassigned_tui_poll_tick_claims_nothing(tui: Any) -> None:
    # Given: a TUI that has not adopted a session yet (the pre-pin fallback)
    # When: the poll ticks
    tui._deliver_pending_messages()

    # Then: no session was claimed on the strength of a fallback name
    assert not owner.OWNERS_DIR.exists() or not any(owner.OWNERS_DIR.iterdir())
    # And it started no worker: the fallback inbox was never created, so the
    # cached signature (absent) already matches and there is nothing to list.
    assert tui._workers._tasks == []


def test_leaving_the_tui_releases_the_pinned_session(tui: Any, spawned: list) -> None:
    # Given: a TUI pinned to a session
    session = _session()
    tui._pin_session(session)
    assert owner.owner_alive(session) is True

    # When: the process is on its way out
    tui.release_session_ownership()

    # Then: the marker is gone, so a message inserted afterwards IS woken
    assert owner.read_owner(session) is None
    _insert(session)
    assert len(spawned) == 1


def test_leaving_an_unpinned_tui_touches_nothing(tui: Any) -> None:
    # Given: a TUI that never adopted a session
    # When / Then: releasing is a no-op and never raises
    tui.release_session_ownership()
    assert not owner.OWNERS_DIR.exists() or not any(owner.OWNERS_DIR.iterdir())


def test_run_tui_releases_the_session_it_pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    """`run_tui`'s `finally` is the exit path — it must let the session go."""

    from miniouto.cli.tui import app as app_module
    from miniouto.cli.tui import bridge

    session = _session()
    monkeypatch.setattr(bridge, "config_set_active_session", lambda name: None)
    monkeypatch.setattr(app_module.ChatTUI, "_publish_session", lambda self, name: None)

    async def pinned_then_exit(self: Any) -> None:
        self._pin_session(session)
        assert owner.owner_alive(session) is True
        self.exit()

    monkeypatch.setattr(app_module.ChatTUI, "run_async", pinned_then_exit)
    monkeypatch.setattr(app_module, "_write_terminal", lambda payload: None)

    # When: the real entrypoint runs and the loop returns
    app_module.run_tui()

    # Then: the pinned session is unowned once the process is done with it
    assert owner.read_owner(session) is None


# ── (f) the wake notice never touches stdout's data lane ────────────────────
#
# `--answer-only` prints the answer and nothing else; `--with-session` prints
# the session marker and the answer. A wake spawned by the alarm those runs
# deliver must not add a line to either.


def _delegated_chat(*args: str) -> tuple[int, str, str]:
    """Run `chat` with stdout and stderr as two REAL, separate lanes.

    `CliRunner.isolation` mixes them (`StreamMixer` hands the same buffer back
    for both), which is exactly the ambiguity this module has to settle: a
    notice that must never reach stdout reads as if it did. Swapping the two
    streams directly keeps them apart, the way a real process does.
    """

    out, err = io.StringIO(), io.StringIO()
    real_out, real_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    code = 0
    try:
        try:
            cli_app(["chat", *args])
        except SystemExit as exit_signal:
            code = exit_signal.code if isinstance(exit_signal.code, int) else 1
    finally:
        sys.stdout, sys.stderr = real_out, real_err
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def answering(monkeypatch: pytest.MonkeyPatch) -> None:
    """One turn, one answer — and a wake-able receiver with a message waiting."""

    def fake_run_chat(opts: Any, sink: Any = None) -> str:
        return "ANSWER"

    monkeypatch.setattr(chat_mod, "run_chat", fake_run_chat)


def test_an_answer_only_alarm_run_keeps_stdout_to_the_answer(
    answering: None, spawned: list
) -> None:
    # Given: a receiver that exists (so its alarm IS woken) and `-a`
    receiver = _session()

    # When: a delegated run delivers its alarm to it
    code, out, err = _delegated_chat(
        "do the work", "--name", _session(), "--alarm-session", receiver, "-a"
    )

    # Then: a wake was spawned, announced on stderr, and stdout is STILL the
    # answer alone — `-a` promises exactly that
    assert code == 0
    assert len(spawned) == 1
    assert out == "ANSWER\n"
    assert f"Wake → session '{receiver}' (no live owner; spawned wake-" in err


def test_a_with_session_alarm_run_keeps_stdout_to_marker_and_answer(
    answering: None, spawned: list
) -> None:
    # Given: a wake-able receiver and `--with-session`
    receiver = _session()
    worker = _session()

    # When / Then: a wake was spawned, and stdout is the marker + answer alone
    code, out, _ = _delegated_chat(
        "do the work", "--name", worker, "--alarm-session", receiver, "--with-session"
    )
    assert code == 0
    assert len(spawned) == 1
    assert out == f"------{worker}------\nANSWER\n"


def test_a_delegated_alarm_wakes_an_unowned_receiver(
    answering: None, spawned: list
) -> None:
    # Given: a receiver with a live owner (a TUI is pinned to it)
    receiver = _session()
    assert owner.claim(receiver, owner.TUI) is True

    # When / Then: the alarm is delivered but NO wake is spent — that owner's
    # own loop is the delivery
    code, out, err = _delegated_chat(
        "do the work", "--name", _session(), "--alarm-session", receiver, "-a"
    )
    assert code == 0
    assert spawned == []
    assert "Wake →" not in out + err
    assert inbox.pending_count(receiver) == 1
