"""Lock the spawn-marker contract from src/miniouto/core/spawn_state.py.

Markers are the ONLY liveness signal a separate process can read, so the three
properties that matter are: a written marker reads back intact, nothing about a
missing or corrupt file ever raises to the caller, and a marker whose `pid` is
gone is not pending — that last one is what lets a waiter stop waiting for a
crashed run instead of burning its whole time bound.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from miniouto.core import spawn_state
from miniouto.core.spawn_state import SpawnMarker

SESSION = "spawn-state-test"

@pytest.fixture(autouse=True)
def _clean_markers():
    """Markers outlive a test on purpose, so drop this module's own leftovers."""

    for path in spawn_state.SPAWN_LOG_DIR.glob("*.json"):
        marker = spawn_state.read_marker(path)
        if marker is None or marker.alarm_session == SESSION:
            path.unlink(missing_ok=True)


def _dead_pid() -> int:
    """A pid that is provably gone: a finished, reaped child."""

    proc = subprocess.Popen(["true"], stdin=subprocess.DEVNULL)
    proc.wait()
    return proc.pid


def _marker(
    session: str = SESSION, status: str = "running", *, pid: int | None = None
) -> SpawnMarker:
    return SpawnMarker(
        id=uuid.uuid4().hex[:6],
        alarm_session=session,
        session="spawn-20260101-000000-abcdef",
        started="2026-01-01T00:00:00",
        role="editor",
        style="coding",
        return_path="/tmp/result.md",
        status=status,
        log="/tmp/spawn.log",
        pid=os.getpid() if pid is None else pid,
    )

# The leader thread exiting (`pthread_exit`) while a worker keeps running: the
# PROCESS is alive, while `/proc/<pid>/stat` (the leader) already says `Z`.
_LEADER_EXITED_WORKER_RUNNING = """\
import ctypes, sys, threading, time
threading.Thread(target=lambda: time.sleep(60), daemon=True).start()
sys.stdout.write("ready\\n")
sys.stdout.flush()
ctypes.CDLL("libc.so.6").pthread_exit(None)
"""


def _zombie() -> subprocess.Popen[bytes]:
    """A child that was SIGKILLed and deliberately NOT reaped — kernel state `Z`.

    `os.kill(pid, 0)` still succeeds on it and `/proc/<pid>/stat` is still
    readable, which is exactly why a pid probe alone cannot see its death.
    The caller MUST reap it in a `finally` (`proc.wait()`) and keep `proc`
    referenced meanwhile: an unreferenced, still-running `Popen` is reaped by
    the next `subprocess.Popen` (`subprocess._cleanup`), which would dissolve
    the zombie under the test.
    """

    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL
    )
    proc.kill()
    # NEVER `proc.poll()` here: that is `waitpid(WNOHANG)`, which REAPS a child
    # that has already exited — it would dissolve the very zombie being waited
    # for (measured: about one run in six). `/proc` alone decides.
    deadline = time.monotonic() + 10.0
    while True:
        try:
            if _proc_state(proc.pid) == "Z":
                return proc
        except OSError:
            pytest.fail("the SIGKILLed child was reaped by something else before it was seen")
        if time.monotonic() > deadline:
            proc.wait()
            pytest.fail("the SIGKILLed child did not become a zombie")
        time.sleep(0.01)


def _proc_state(pid: int) -> str:
    """`/proc/<pid>/stat` field 3 — the leader thread's scheduler state."""

    stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    return stat_text[stat_text.rindex(")") + 2 :].split()[0]


def test_write_then_read_round_trips_every_field() -> None:
    # Given: a marker with every field populated
    marker = _marker()

    # When: it is written to disk
    path = spawn_state.write_marker(marker)

    # Then: it is named <job-id>.json under the spawn-log dir and reads back whole
    assert path.name == f"{marker.id}.json"
    assert path.parent == spawn_state.SPAWN_LOG_DIR
    read_back = spawn_state.read_marker(path)
    assert read_back == marker
    # And the run's own session survives, distinct from the alarm target
    assert read_back.session == "spawn-20260101-000000-abcdef"
    assert read_back.session != read_back.alarm_session


def test_a_marker_written_before_the_session_existed_reads_back_empty() -> None:
    # Given: a payload from a run whose marker predates the `session` field
    marker = _marker()
    spawn_state.write_marker(marker)
    path = spawn_state.marker_path(marker.id)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.pop("session")
    path.write_text(json.dumps(payload), encoding="utf-8")

    # When: it is read
    read_back = spawn_state.read_marker(path)

    # Then: it still parses, with no session — never a KeyError
    assert read_back is not None
    assert read_back.session == ""


def test_finish_marker_stamps_a_finish_time() -> None:
    # Given: a running marker
    path = spawn_state.write_marker(_marker())

    # When: the detached run finishes
    spawn_state.finish_marker(path.stem, "done")

    # Then: it no longer claims to be running and carries a finish timestamp
    finished = spawn_state.read_marker(path)
    assert finished.status == "done"
    assert finished.finished is not None


def test_finish_marker_is_idempotent_and_ignores_missing_job_ids() -> None:
    # Given: a marker finished once with an explicit timestamp
    path = spawn_state.write_marker(_marker())
    spawn_state.finish_marker(path.stem, "error", finished="2026-01-01T00:00:01")

    # When: it is finished again, and an unknown job id is finished too
    spawn_state.finish_marker(path.stem, "error", finished="2026-01-01T00:00:01")
    spawn_state.finish_marker("nosuch", "error")

    # Then: nothing changed and nothing raised
    finished = spawn_state.read_marker(path)
    assert (finished.status, finished.finished) == ("error", "2026-01-01T00:00:01")


def test_pending_spawns_filters_by_session_and_running_status() -> None:
    # Given: markers of this session and another, running and finished
    running_a, running_b = _marker(), _marker()
    spawn_state.write_marker(running_a)
    spawn_state.write_marker(running_b)
    spawn_state.write_marker(_marker(session="another-session"))
    spawn_state.write_marker(_marker(status="done"))

    # When: this session's pending runs are asked for
    pending = {m.id for m in spawn_state.pending_spawns(SESSION)}

    # Then: only its own still-running markers come back
    assert pending == {running_a.id, running_b.id}


def test_a_finished_marker_stops_being_pending() -> None:
    # Given: a marker that is running, then finished
    marker = _marker()
    spawn_state.write_marker(marker)

    # When: the run finishes
    spawn_state.finish_marker(marker.id, "done")

    # Then: it is no longer owed to the session
    assert marker.id not in {m.id for m in spawn_state.pending_spawns(SESSION)}


def test_corrupt_and_missing_markers_read_as_none() -> None:
    # Given: a marker file that is not JSON at all
    path = spawn_state.write_marker(_marker())
    path.write_text("}{ not json", encoding="utf-8")

    # When / Then: unreadable content and a missing file both yield None
    assert spawn_state.read_marker(path) is None
    assert spawn_state.read_marker(path.with_name("nosuch.json")) is None


def test_pending_spawns_skips_corrupt_marker_files() -> None:
    # Given: a corrupt marker file in the spawn-log dir
    corrupt = spawn_state.SPAWN_LOG_DIR / "corrupt.json"
    corrupt.parent.mkdir(parents=True, exist_ok=True)
    corrupt.write_text("not json", encoding="utf-8")

    # When / Then: it never surfaces and never raises
    assert all(m.id != "corrupt" for m in spawn_state.pending_spawns(SESSION))


# ── liveness: the pid is the proof behind "running" ──────────────────────────


def test_the_pid_round_trips_through_the_payload() -> None:
    # Given: a marker stamped with the detached process's pid
    marker = _marker(pid=os.getpid())

    # When: it is written and read back
    path = spawn_state.write_marker(marker)
    payload = json.loads(path.read_text(encoding="utf-8"))

    # Then: the pid survives the round trip as an int, not a string
    assert payload["pid"] == os.getpid()
    assert spawn_state.read_marker(path) == marker


def test_a_payload_written_before_the_pid_existed_reads_back_unknown() -> None:
    # Given: a marker file from a run whose format predates `pid`, started just now
    marker = replace(_marker(), started=datetime.now(timezone.utc).isoformat())
    path = spawn_state.write_marker(marker)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.pop("pid")
    payload.pop("pid_start_time")
    path.write_text(json.dumps(payload), encoding="utf-8")

    # When: it is read
    read_back = spawn_state.read_marker(path)

    # Then: it parses with no pid — never a KeyError
    assert read_back is not None
    assert read_back.pid is None
    assert read_back.pid_start_time is None

    # And unknown reads as ALIVE within its pre-spawn grace: never a dropped waiter
    assert spawn_state.is_pid_alive(read_back.pid) is True
    assert spawn_state.marker_is_live(read_back) is True
    assert marker.id in {m.id for m in spawn_state.pending_spawns(SESSION)}


def test_a_stranded_pid_none_marker_stops_reading_alive_after_its_grace() -> None:
    # Given: a pre-Popen marker whose writer died before stamping a pid
    now = datetime.now(timezone.utc)
    fresh = replace(_marker(), pid=None, pid_start_time=None, started=now.isoformat())
    stale = replace(
        _marker(),
        pid=None,
        pid_start_time=None,
        started=(now - timedelta(seconds=spawn_state.PRE_SPAWN_GRACE_SECONDS + 1)).isoformat(),
    )
    for marker in (fresh, stale):
        payload = marker.to_payload()
        payload.pop("pid")
        payload.pop("pid_start_time")
        spawn_state.SPAWN_LOG_DIR.mkdir(parents=True, exist_ok=True)
        (spawn_state.SPAWN_LOG_DIR / f"{marker.id}.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    # When: liveness is asked about both
    # Then: the fresh one holds its waiter, the stranded one expires, and nothing is written
    assert spawn_state.marker_is_live(fresh, now=now) is True
    assert spawn_state.marker_is_live(stale, now=now) is False
    assert {m.id for m in spawn_state.pending_spawns(SESSION)} == {fresh.id}
    on_disk = spawn_state.read_marker(spawn_state.marker_path(stale.id))
    assert on_disk is not None and on_disk.status == "running" and on_disk.finished is None


def test_is_pid_alive_distinguishes_a_live_process_from_a_reaped_one() -> None:
    # Given: this very process, and a child that has finished and been reaped
    dead = _dead_pid()

    # When / Then: the probe agrees with the process table in both directions
    assert spawn_state.is_pid_alive(os.getpid()) is True
    assert spawn_state.is_pid_alive(dead) is False


def test_is_pid_alive_treats_an_unknown_pid_as_alive() -> None:
    # When / Then: no pid is a question we cannot answer, never a dropped waiter
    assert spawn_state.is_pid_alive(None) is True


def test_a_running_marker_whose_process_died_is_not_pending() -> None:
    # Given: a crashed run — still "running" on disk, but its process is gone
    crashed = _marker(pid=_dead_pid())
    alive = _marker()
    spawn_state.write_marker(crashed)
    spawn_state.write_marker(alive)

    # When: the session's pending runs are asked for
    pending = {m.id for m in spawn_state.pending_spawns(SESSION)}

    # Then: only the run still backed by a process is owed to it
    assert crashed.id not in pending
    assert pending == {alive.id}

    # And the filter is pure: the dead marker is untouched on disk

    assert spawn_state.read_marker(spawn_state.marker_path(crashed.id)).status == "running"


# ── liveness: a force-killed, unreaped (zombie) child is DEAD ───────────────
#
# A detached run that dies by SIGKILL never calls `finish_marker`, and nobody
# reaps it either: its parent (`ensure_wake` / `_detach`) exits without
# waiting, so the pid lingers as a zombie. `os.kill(pid, 0)` SUCCEEDS on a
# zombie and `/proc/<pid>/stat` stays readable, so a pid probe alone keeps
# reporting it alive forever — a dead run listed as awake, and its marker
# suppressing the next wake. Liveness therefore asks the THREADS.


def test_a_zombie_child_is_not_alive_even_though_kill_zero_succeeds() -> None:
    # Given: a child that was SIGKILLed and not reaped — `os.kill(pid, 0)`
    # still succeeds for it
    proc = _zombie()
    try:
        os.kill(proc.pid, 0)  # the probe the old liveness relied on: no raise

        # When / Then: every liveness entry point says DEAD, because no thread
        # of that process can run again
        assert spawn_state.is_pid_alive(proc.pid) is False
        start = spawn_state.process_start_time(proc.pid)  # still readable: a zombie
        assert isinstance(start, int)
        assert spawn_state.process_matches(proc.pid, start) is False
        assert spawn_state.process_matches(proc.pid, None) is False  # the pid-only fallback too
    finally:
        proc.wait()  # reap: never leak a zombie out of the suite


def test_a_running_marker_backed_by_a_zombie_is_not_live_and_not_pending() -> None:
    # Given: a marker naming the zombie, stamped with its real start time
    proc = _zombie()
    try:
        zombie = replace(_marker(pid=proc.pid), pid_start_time=spawn_state.process_start_time(proc.pid))
        spawn_state.write_marker(zombie)

        # When / Then: it is neither live nor owed to the session as a waiter
        assert spawn_state.marker_is_live(zombie) is False
        assert zombie.id not in {m.id for m in spawn_state.pending_spawns(SESSION)}

        # And settling stamps it `error` — the status commands' one write
        spawn_state.settle_dead_markers()
        settled = spawn_state.read_marker(spawn_state.marker_path(zombie.id))
        assert settled is not None and settled.status == "error" and settled.finished is not None
    finally:
        proc.wait()


def test_a_process_whose_leader_thread_exited_but_with_a_live_worker_is_alive() -> None:
    # Given: a child whose MAIN thread called `pthread_exit` while a worker
    # keeps running — the leader already reads `Z`, the process does not
    proc = subprocess.Popen(
        [sys.executable, "-c", _LEADER_EXITED_WORKER_RUNNING],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None and proc.stdout.readline() == "ready\n"
        # "ready" is printed just BEFORE `pthread_exit`, so wait for the leader
        # to have actually exited — otherwise this proves nothing about a `Z` leader
        deadline = time.monotonic() + 10.0
        while _proc_state(proc.pid) != "Z" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert _proc_state(proc.pid) == "Z"  # the leader alone would read as dead

        # When / Then: liveness is decided by the THREADS, so it stays alive
        assert spawn_state.is_pid_alive(proc.pid) is True
        start = spawn_state.process_start_time(proc.pid)
        assert spawn_state.process_matches(proc.pid, start) is True
        marker = replace(_marker(pid=proc.pid), pid_start_time=start)
        assert spawn_state.marker_is_live(marker) is True
    finally:
        proc.kill()
        proc.wait()


def test_liveness_stays_alive_when_the_thread_table_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: an EXISTING pid whose thread table answers nothing — no `/proc`
    # (a non-Linux host), an unreadable task directory, or not one readable
    # thread stat
    pid = os.getpid()

    def probe_must_not_run(_pid: int) -> bool | None:
        raise AssertionError("the thread probe must not run for a pid that does not exist")

    monkeypatch.setattr(spawn_state, "_has_running_thread", probe_must_not_run)
    assert spawn_state.is_pid_alive(_dead_pid()) is False  # `os.kill` said gone: final

    monkeypatch.setattr(spawn_state, "_has_running_thread", lambda _pid: None)
    assert spawn_state.is_pid_alive(pid) is True  # unknown keeps the `os.kill` answer
    assert spawn_state.is_pid_alive(None) is True

    # And the probe itself answers "unknown" — never a guess — when `/proc`
    # cannot be listed at all
    monkeypatch.setattr(spawn_state.os, "listdir", lambda _p: (_ for _ in ()).throw(OSError("no /proc")))
    assert spawn_state._has_running_thread(pid) is None


def test_process_start_time_matches_procfs_and_parses_a_tricky_comm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: this live process, and a stat line whose comm has spaces and parens
    start = spawn_state.process_start_time(os.getpid())
    assert isinstance(start, int)
    assert spawn_state.process_matches(os.getpid(), start) is True
    assert spawn_state.process_start_time(_dead_pid()) is None
    assert spawn_state.process_start_time(None) is None

    fields = ["S", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12",
              "13", "14", "15", "16", "17", "18", "424242"]
    stat_line = f"123 (my (weird) name) {' '.join(fields)}\n"
    monkeypatch.setattr(
        spawn_state.Path,
        "read_text",
        lambda self, encoding="utf-8": stat_line if self.name == "stat" else "",
    )
    assert spawn_state.process_start_time(123) == 424242


def test_process_matches_rejects_a_recycled_pid_and_tolerates_unreadable_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a live pid whose current start time differs from the recorded one
    pid = os.getpid()
    real_start = spawn_state.process_start_time(pid)
    monkeypatch.setattr(spawn_state, "process_start_time", lambda _pid: real_start + 1)
    assert spawn_state.process_matches(pid, real_start) is False

    # And: a live pid whose start time cannot be read counts as alive
    monkeypatch.setattr(spawn_state, "process_start_time", lambda _pid: None)
    assert spawn_state.process_matches(pid, real_start) is True

    # And: a legacy marker without a start time falls back to bare liveness
    assert spawn_state.process_matches(pid, None) is True


def test_pid_reuse_and_new_fields_round_trip_and_legacy_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a live run stamped with its real start time
    start = spawn_state.process_start_time(os.getpid())
    live = replace(_marker(), pid_start_time=start)
    reused = replace(_marker(), pid_start_time=(start or 0) + 1)
    path = spawn_state.write_marker(live)
    assert spawn_state.read_marker(path) == live
    assert spawn_state.pending_spawns(SESSION) == [live]

    # And: a marker written before `pid_start_time` existed still parses and
    # reads alive via the pid-only fallback
    legacy = replace(_marker(), started=datetime.now(timezone.utc).isoformat())
    legacy_path = spawn_state.write_marker(legacy)
    payload = json.loads(legacy_path.read_text(encoding="utf-8"))
    payload.pop("pid_start_time")
    legacy_path.write_text(json.dumps(payload), encoding="utf-8")
    legacy_read = spawn_state.read_marker(legacy_path)
    assert legacy_read is not None and legacy_read.pid_start_time is None
    assert legacy.id in {m.id for m in spawn_state.pending_spawns(SESSION)}

    # When: the OS hands that live pid to a different process (start time differs)
    reused_path = spawn_state.write_marker(reused)
    monkeypatch.setattr(spawn_state, "process_start_time", lambda _pid: start + 2)
    assert {m.id for m in spawn_state.pending_spawns(SESSION)} == {legacy_read.id}
    # The lister is pure: the recycled marker is untouched on disk
    assert spawn_state.read_marker(reused_path).status == "running"


def test_settle_dead_markers_stamps_error_idempotently_and_leaves_live_and_finished_alone() -> None:
    # Given: dead, recycled-pid, stranded, live, and already-finished markers
    start = spawn_state.process_start_time(os.getpid())
    dead = _marker(pid=_dead_pid())
    recycled = replace(_marker(), pid_start_time=(start or 0) + 1)
    stranded = replace(_marker(), pid=None, pid_start_time=None,
                       started=(datetime.now(timezone.utc) - timedelta(seconds=121)).isoformat())
    live = replace(_marker(), pid_start_time=start)
    done = _marker(status="done")
    for marker in (dead, recycled, stranded, live, done):
        spawn_state.write_marker(marker)

    # When: the status-layer settle helper runs twice
    spawn_state.settle_dead_markers()
    settled = {
        m.id: spawn_state.read_marker(spawn_state.marker_path(m.id))
        for m in (dead, recycled, stranded, live, done)
    }
    for marker in (dead, recycled, stranded):
        got = settled[marker.id]
        assert got is not None and got.status == "error"
        assert got.finished is not None
    first_finished = settled[dead.id].finished
    assert settled[live.id].status == "running" and settled[live.id].finished is None
    assert settled[done.id].finished is None  # untouched

    # And: a second run rewrites nothing (idempotent)
    before = {path: path.read_bytes() for path in spawn_state.SPAWN_LOG_DIR.glob("*.json")}
    spawn_state.settle_dead_markers()
    for path, content in before.items():
        assert path.read_bytes() == content
    assert settled[dead.id].finished == first_finished


def test_settle_dead_markers_is_best_effort_when_a_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: a dead marker whose rewrite fails with OSError
    dead = _marker(pid=_dead_pid())
    spawn_state.write_marker(dead)
    monkeypatch.setattr(
        spawn_state, "write_marker", lambda _m: (_ for _ in ()).throw(OSError("read-only fs"))
    )
    # When / Then: never raises
    spawn_state.settle_dead_markers()
