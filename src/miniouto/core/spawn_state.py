"""File-based liveness markers for detached `chat` runs.

`miniouto chat --bg` detaches a real OS process, so an in-memory job registry
living inside the launching process cannot tell another process whether that
run is still going to alarm it. The marker file is that signal: one JSON file
per job under `storage.paths.SPAWN_LOG_DIR`, next to the job's stdio logs.

A run is *pending* for a session while its marker says so:

    write_marker(SpawnMarker(id=..., alarm_session=..., started=..., pid=...))
    ... the detached process works ...
    finish_marker(job_id, "done")

The waiter's rule is therefore just `pending_spawns(session)` — non-empty
means "something may still write an alarm into this session's inbox".

Liveness is checked by process identity, not bare pid liveness. A process
that is SIGKILLed (or crashes) never calls `finish_marker`, so its marker
keeps saying `"running"` on disk; `pending_spawns` keeps only markers whose
pid is alive AND (when recorded) still has the same `/proc` start time
(`process_matches`), so a recycled pid no longer passes as the dead run.
"Alive" means the pid still has a running THREAD: a force-killed child that
nobody has reaped is a zombie, and a zombie is dead (`is_pid_alive`).
A marker stranded before `Popen` (no pid and no start time) expires after
`PRE_SPAWN_GRACE_SECONDS`. `pending_spawns` stays a pure filter; the status
commands call `settle_dead_markers` to stamp dead `"running"` markers
`error` with a finish time. Markers are otherwise write-once per
transition: `write_marker` at each status change, never a mutation from
the lister.
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from ..storage.paths import SPAWN_LOG_DIR

RUNNING = "running"
VALID_STATUSES = ("running", "done", "error", "stopped")

_SUFFIX = ".json"

# `/proc/<pid>/task/<tid>/stat` field 3 states in which a thread has exited
# and will never run again: Z = zombie (exited, not yet reaped), X = dead,
# x = dead (the pre-2.6.0 spelling, still documented).
_DEAD_THREAD_STATES = frozenset("ZXx")

# How long a marker written BEFORE `Popen` (pid=None, no start time) may
# block a session when its writer died in that millisecond window.
PRE_SPAWN_GRACE_SECONDS = 120


@dataclass(frozen=True, slots=True)
class SpawnMarker:
    """One detached run. `alarm_session` receives the alarm; `session` is the run's own."""

    id: str
    alarm_session: str
    # The run's OWN session — where its transcript is written — which is a
    # different name from `alarm_session` (the session that receives the
    # completion message; for `--bg` the two never coincide, because a detached
    # run generates its own session instead of sharing the caller's writer).
    session: str = ""
    started: str = ""
    role: str | None = None
    style: str | None = None
    return_path: str | None = None
    status: str = RUNNING
    finished: str | None = None
    log: str | None = None
    # The detached process's OS pid. A marker stranded before `Popen` carries
    # pid=None until its grace expires; a pid-only legacy marker falls back to
    # bare liveness rather than dropping a waiter silently.
    pid: int | None = None
    # Linux `/proc/<pid>/stat` field 22 (clock ticks since boot). Paired with
    # pid so an OS-recycled pid cannot pass as the run that wrote the marker.
    pid_start_time: int | None = None

    def to_payload(self) -> dict[str, object]:
        return {
            "id": self.id,
            "role": self.role,
            "style": self.style,
            "alarm_session": self.alarm_session,
            "session": self.session,
            "return_path": self.return_path,
            "status": self.status,
            "started": self.started,
            "finished": self.finished,
            "log": self.log,
            "pid": self.pid,
            "pid_start_time": self.pid_start_time,
        }


def marker_path(job_id: str) -> Path:
    return SPAWN_LOG_DIR / f"{job_id}{_SUFFIX}"


def write_marker(marker: SpawnMarker) -> Path:
    """Persist `marker` atomically (tmp + `os.replace`); return its path."""

    path = marker_path(marker.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(marker.to_payload(), ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return path


def finish_marker(job_id: str, status: str, *, finished: str | None = None) -> None:
    """Stamp a finished status onto an existing marker. Idempotent; no-op if absent."""

    if status not in VALID_STATUSES:
        raise ValueError(f"status must be one of {VALID_STATUSES}, got {status!r}")
    path = marker_path(job_id)
    marker = read_marker(path)
    if marker is None:
        return
    write_marker(
        replace(
            marker,
            status=status,
            finished=finished if finished is not None else datetime.now().isoformat(),
        )
    )


def _has_running_thread(pid: int) -> bool | None:
    """Does `pid` still have at least one thread that can run? `None` = unknown.

    The leader thread is NOT the answer. A process whose main thread called
    `pthread_exit` keeps running its other threads while `/proc/<pid>/stat`
    already shows the leader as `Z`, and a force-killed unreaped child shows
    `Z` for the leader AND every worker. So every `/proc/<pid>/task/<tid>/stat`
    is read and the process is alive as soon as ONE thread is not dead.

    `None` — no readable task directory, or not one thread stat readable (no
    `/proc`, a non-Linux host, a permission problem) — lets the caller fall
    back to its own answer instead of guessing.
    """

    try:
        task_dir = Path(f"/proc/{pid}/task")
        thread_stats = [task_dir / tid / "stat" for tid in os.listdir(task_dir)]
    except OSError:
        return None
    read_one = False
    for stat_path in thread_stats:
        try:
            stat_text = stat_path.read_text(encoding="utf-8")
            # Field 3 (state), parsed after the LAST `)` like `process_start_time`,
            # because `comm` (field 2) may itself contain spaces and parentheses.
            state = stat_text[stat_text.rindex(")") + 2 :].split()[0]
        except (OSError, ValueError, IndexError):
            continue  # a thread that exited between listdir and read: not evidence
        read_one = True
        if state not in _DEAD_THREAD_STATES:
            return True
    return False if read_one else None


def is_pid_alive(pid: int | None) -> bool:
    """Is `pid` still a process? `None` (unknown) counts as alive.

    `os.kill(pid, 0)` is the cheapest cross-process probe there is, and its
    three outcomes map exactly onto the three answers: it succeeds (alive),
    raises `PermissionError` (alive, owned by another user), or raises
    `ProcessLookupError`/any other `OSError` (gone). Unknown is deliberately
    alive — an unanswerable question must not silently release a waiter.

    One correction, only when the probe SUCCEEDS: it succeeds for a zombie
    too (the kernel keeps the pid until the parent reaps it), and a force-
    killed detached run never reaps itself. So a pid that exists is asked
    whether it still has a running thread, and only an explicit "no thread
    can run" turns it dead — "unknown" keeps the `os.kill` answer.
    """

    if pid is None:
        return True
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return _has_running_thread(pid) is not False


def process_start_time(pid: int | None) -> int | None:
    """Linux `/proc/<pid>/stat` field 22 (starttime in clock ticks since boot).

    Parsed after the LAST `)` because `comm` (field 2) may itself contain
    spaces and parentheses. Returns None on non-Linux, unreadable procfs, or
    a pid that no longer exists — callers then fall back to the bare pid
    probe. A zombie still answers: it has exited but its pid is not gone.
    """

    if pid is None or not Path("/proc").is_dir():
        return None
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        fields = stat_text[stat_text.rindex(")") + 2 :].split()
        return int(fields[19])  # field 22 overall = index 19 after pid + comm
    except (OSError, ValueError, IndexError):
        return None


def process_matches(pid: int | None, start_time: int | None) -> bool:
    """Is `pid` alive AND the same process instance that recorded `start_time`?

    Without a recorded start time this is the legacy pid probe. A live pid
    whose current start time is unreadable (e.g. a non-Linux host) counts as
    alive: an unanswerable identity check must not drop a live run. A zombie
    never reaches this check — `is_pid_alive` already calls it dead.
    """

    if not is_pid_alive(pid):
        return False
    if start_time is None or pid is None:
        return True
    current = process_start_time(pid)
    return current is None or current == start_time


def marker_is_live(marker: SpawnMarker, *, now: datetime | None = None) -> bool:
    """Does `marker` still name a live process (or a pre-Popen marker in grace)?

    A pre-Popen marker (pid=None, no start time) is alive only within
    `PRE_SPAWN_GRACE_SECONDS` of `started`; a missing or unparseable timestamp
    is treated as expired so a corrupt legacy file cannot block wakes forever.
    """

    if marker.pid is not None or marker.pid_start_time is not None:
        return process_matches(marker.pid, marker.pid_start_time)
    try:
        started = datetime.fromisoformat(marker.started)
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        age = (current - started).total_seconds()
    except ValueError:
        return False
    return 0 <= age < PRE_SPAWN_GRACE_SECONDS


def pending_spawns(session: str) -> list[SpawnMarker]:
    """Every marker of `session` still running AND still backed by its live process.

    A pure filter: a marker whose process is gone or whose pid was recycled
    is simply not pending, and nothing on disk is touched. Unreadable files
    are skipped.
    """

    if not SPAWN_LOG_DIR.is_dir():
        return []
    pending: list[SpawnMarker] = []
    for path in SPAWN_LOG_DIR.glob(f"*{_SUFFIX}"):
        marker = read_marker(path)
        if (
            marker is not None
            and marker.alarm_session == session
            and marker.status == RUNNING
            and marker_is_live(marker)
        ):
            pending.append(marker)
    pending.sort(key=lambda m: m.id)
    return pending


def settle_dead_markers() -> None:
    """Best-effort, idempotent: stamp dead `running` markers `error` + `finished`.

    Called from the read-only status commands so stale on-disk markers settle
    to a terminal status; `pending_spawns` and `live_wakes` stay pure filters.
    """

    if not SPAWN_LOG_DIR.is_dir():
        return
    finished = datetime.now().isoformat()
    for path in SPAWN_LOG_DIR.glob(f"*{_SUFFIX}"):
        marker = read_marker(path)
        if marker is None or marker.status != RUNNING or marker_is_live(marker):
            continue
        with contextlib.suppress(OSError):
            write_marker(replace(marker, status="error", finished=finished))


def read_marker(path: Path) -> SpawnMarker | None:
    """Parse one marker file. Missing or corrupt content yields None, never a raise."""

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw_pid = payload.get("pid")
        raw_start = payload.get("pid_start_time")
        return SpawnMarker(
            id=str(payload["id"]),
            alarm_session=str(payload["alarm_session"]),
            session=str(payload.get("session") or ""),
            started=str(payload.get("started") or ""),
            role=payload.get("role"),
            style=payload.get("style"),
            return_path=payload.get("return_path"),
            status=str(payload.get("status") or RUNNING),
            finished=payload.get("finished"),
            log=payload.get("log"),
            pid=raw_pid if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) else None,
            pid_start_time=(
                raw_start if isinstance(raw_start, int) and not isinstance(raw_start, bool) else None
            ),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
