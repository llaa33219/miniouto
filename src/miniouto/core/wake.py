"""Automatic wake delivery: make sure an inserted message does not rot.

A message is delivered by whoever is bound to the session: a running TUI polls
its inbox, a one-shot `chat` run drains it mid-turn. When nobody is, the
message used to wait for the next manual wakeup (`chat --alarms -c`) — for a
session nobody is looking at, that could be forever.

`ensure_wake` closes that gap from the writer's side. It is called right after
a message is inserted, and it does one of four things:

1. the session has a live owner (`owner.owner_alive`) → nothing, because that
   owner's own loop is the delivery;
2. the session file does not exist → nothing, because `--alarms` refuses a
   session that was never written (the existing rule: there is nothing to wake);
3. a wake run for this session is already going → nothing, so a burst of
   messages costs one wake run and not one per message;
4. the queue is empty → nothing, because `--alarms` on an empty inbox is a
   no-op turn anyway, and the race is real (another drainer may have taken
   the messages between the insert and this call);
5. otherwise it detaches one `miniouto chat --alarms -c --name <session>` run
   — the very command an operator would type — which drains the queue into a
   turn and exits.

The wake run is recorded the way every detached run is (`spawn_state`): a
`spawn-logs/wake-<id>.json` marker, `running` while it works and finished by
the run itself, with the child's pid + start time as the liveness proof.
That marker is what rule 3 reads — and it is written BEFORE the process
is started, carrying the WRITER's own pid + start time so the pre-Popen
window closes if the writer dies and two writers inserting at the same
instant cannot both pass rule 3.

`session` is the session the message was inserted INTO, which is not always
the one woken: a summarized session redirects to the session continuing its
work, and only that final one accepts a wakeup (every gate above is asked
about it, and the queued messages are moved into its inbox first —
`_ensure_wake`, `_forward_queued`).

Two rules hold the whole thing together:

- **A wake is spawned by the writer, never by the run.** The one-shot contract
  ("a run answers and it dies", `tests/test_chat_wakeup.py`) forbids a run
  waiting on its own inbox; it says nothing about the process that just
  INSERTED a message making sure somebody reads it. `ensure_wake` therefore
   lives on the delivery side. The one exception is the wake run's OWN exit
   check (`cli/chat.py:_rewake_before_exit`): a wake run that is about to
   leave finds a message that arrived mid-turn, and instead of draining it
   itself — which would be the forbidden self-wait — it asks for the NEXT wake
   run and leaves.
- **A failed wake must never fail the delivery.** The message is already on
   disk — that is the durable part. Everything here is best effort: any error
   is swallowed and reported as "no wake", so `message insert` still exits 0
   and the message still waits for a manual wakeup.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ..storage import paths
from ..storage import sessions as session_store
from . import inbox, owner, spawn_state

WAKE_PREFIX = "wake-"
"""Wake runs are told apart from `--bg` runs by this job-id prefix."""

_MARKER_SUFFIX = ".json"


def wake_argv(session: str, job_id: str) -> list[str]:
    """The command line of one detached wake run.

    It is the explicit CLI wakeup, spelled out in full and with no prompt: the
    queued messages ARE the prompt. `--name` is mandatory for the same reason
    every delegated flag is — the run must not resolve `settings.session`,
    which another process may repoint at any moment.
    """

    return [
        sys.executable,
        "-m",
        "miniouto",
        "chat",
        "--alarms",
        "-c",
        "--name",
        session,
        "--bg-child",
        "--job-id",
        job_id,
    ]


_DEPTH_SEPARATOR = "#"
"""Follows the hex in a CHAINED wake id: `wake-<ts>-<hex>#<depth>`."""


def new_job_id(depth: int = 0) -> str:
    """A sortable, collision-free wake job id: `wake-<timestamp>-<hex>[#<depth>]`.

    The depth suffix is how a chained wake run knows how deep in the chain it
    is: each run is a fresh process that inherits nothing from the one that
    spawned it except this command line, so the chain's bound travels in the
    job id itself. An unchained wake (depth 0) carries no suffix.
    """

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    job_id = f"{WAKE_PREFIX}{stamp}-{uuid.uuid4().hex[:6]}"
    return job_id if depth <= 0 else f"{job_id}{_DEPTH_SEPARATOR}{depth}"


def chain_depth(job_id: str) -> int:
    """How many wakes precede this one in its chain (0 for an unchained wake)."""

    _, separator, tail = job_id.rpartition(_DEPTH_SEPARATOR)
    return int(tail) if separator and tail.isdigit() else 0


def is_wake(job_id: str) -> bool:
    """Is `job_id` a wake run's (as opposed to a `--bg` run's)?"""

    return job_id.startswith(WAKE_PREFIX)


def ensure_wake(session: str, *, depth: int = 0) -> str | None:
    """Make sure `session`'s queued messages get a reader. Returns the wake id.

    `None` means no wake was needed or none could be spawned: a live owner, a
    missing session, an empty inbox, a wake already going, or a spawn that
    failed. Otherwise it
    is the id of the wake run just detached, so the caller can say so.

    `depth` is the chain position (see `new_job_id`) and is only non-zero when
    a wake run asks for its own successor (`cli/chat.py:_rewake_before_exit`).

    A summarized `session` is woken at the FINAL session of its redirect
    chain — the only one `--alarms` accepts — and the messages queued along
    the chain are moved into that session's inbox first, where the run's
    drain reads them (`_forward_queued`).

    Never raises. The message is already on disk when this is called; the wake
    is the best-effort half of delivery, and a failure here must not turn a
    successful insert into a failed command.
    """

    try:
        return _ensure_wake(session, depth=depth)
    except Exception:  # a wake failure is never the writer's failure
        return None


def _ensure_wake(session: str, *, depth: int) -> str | None:
    # A summarized session is not woken under its own name. `--alarms` refuses
    # it (`cli/chat.py:_apply_session_redirect`: "Re-run with --name …", exit
    # 0, NO drain), so a wake spawned there would end without reading the
    # message — stranded, while the writer was told "Wake → spawned". The
    # FINAL session of the redirect chain is the one that accepts the wakeup,
    # so every gate below is asked about that one.
    final, chain = session_store.resolve_redirect(session)
    if owner.owner_alive(final):
        return None
    if not session_store.path_for(final).exists():
        return None
    if wake_in_flight(final):
        return None
    if sum(inbox.pending_count(name) for name in chain) == 0:
        # An empty inbox needs no wake, and a spawned one would still cost a
        # process and republish `settings.session` (`--alarms` continues the
        # session it wakes) for nothing. This is the race a writer cannot see:
        # the queue can be drained between the insert and this call.
        return None
    _forward_queued(chain, final)
    session = final
    job_id = new_job_id(depth)
    argv = wake_argv(session, job_id)
    log_path = paths.SPAWN_LOG_DIR / f"{job_id}.log"
    # MARKER FIRST, process second — the marker-first pattern of
    # `cli/chat.py:chat_cmd`'s `--bg` detach. `wake_in_flight` above is the
    # only thing that keeps a burst at one wake, and it reads this marker: a
    # marker written AFTER `Popen` leaves a window in which two writers that
    # insert at the same moment both pass the gate and each spawn a run, and
    # two runs then drain one inbox (the single-consumer rule
    # `core/inbox.py` states). The first write carries the WRITER's own pid +
    # start time, so the gate closes BEFORE any process exists AND a writer
    # dying in that window leaves a marker that stops reading alive as soon
    # as the writer is gone (`_stamp_pid` swaps in the child's identity).
    writer_pid = os.getpid()
    spawn_state.write_marker(
        spawn_state.SpawnMarker(
            id=job_id,
            alarm_session=session,
            session=session,
            started=datetime.now().isoformat(timespec="seconds"),
            log=str(log_path),
            pid=writer_pid,
            pid_start_time=spawn_state.process_start_time(writer_pid),
        )
    )
    try:
        # The detach pattern of `cli/chat.py:_detach`: its own session and FILE
        # stdio only, because `tools/bash.py` kills process groups and pipe
        # holders, and a wake run must outlive the process that inserted the
        # message. Rebuilt here rather than imported — `core` must not depend
        # on `cli`.
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as log:
            child = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    except OSError:
        # The marker must not outlive the spawn it announced: left `running`
        # with no pid, it reads as a live wake forever and this session's next
        # insert is blocked for good. Closed as a failed run; the error still
        # propagates to `ensure_wake`, which reports it as "no wake".
        spawn_state.finish_marker(job_id, "error")
        raise
    _stamp_pid(spawn_state.marker_path(job_id), child.pid)
    return job_id


def _stamp_pid(path: Path, pid: int) -> None:
    """Attach the detached run's pid + start time to the marker already on disk.

    The same second write as `cli/chat.py:_stamp_pid`, which this layer
    cannot import (`core` must not depend on `cli`): the marker exists
    before the child does, and the pid is only known once `Popen` returns.
    Both the pid and its start time are replaced together — a marker the
    child already finished is left exactly as the child wrote it.
    """

    marker = spawn_state.read_marker(path)
    if marker is None or marker.status != spawn_state.RUNNING or marker.pid is None:
        return
    spawn_state.write_marker(
        replace(marker, pid=pid, pid_start_time=spawn_state.process_start_time(pid))
    )


def _forward_queued(chain: list[str], final: str) -> None:
    """Move every queued message along `chain` into `final`'s inbox.

    WHY this is needed rather than just waking `final`: `inbox.drain(name)`
    follows the redirect chain FROM `name` — it reads `name`, every session
    `name` redirects through, and the final one (`core/inbox.py:drain`,
    `resolve_redirect(name)`). So the HEAD of a chain drains the whole chain,
    but the final session drains only itself, and the wake run can only be
    the final one (every other name is refused, see `_ensure_wake`). A
    message inserted directly into a summarized session would therefore sit
    there through a wake that never sees it.

    The move is the hand-off's own (`storage/sessions.py:_forward_inbox`):
    a file RENAME, atomic on one filesystem, so a message is in one inbox or
    the other and never in neither — a crash mid-move re-delivers instead of
    dropping. The filename (the message id) is kept, so insertion order
    survives. Best effort: a failure here costs the forward, never the wake —
    the message stays where it was, as it would have without one.
    """

    for name in chain:
        if name == final:
            continue
        source = inbox.inbox_dir(name)
        if not source.is_dir():
            continue
        target = inbox.inbox_dir(final)
        target.mkdir(parents=True, exist_ok=True)
        for path in source.glob("*.json"):
            with contextlib.suppress(OSError):
                path.rename(target / path.name)


def wake_in_flight(session: str) -> bool:
    """Is a wake run for `session` already going — marker `running`, pid alive?

    A finished marker, or one whose process died, does not count: a crashed
    wake run must not block the next message's wake forever.
    """

    return any(_is_live_wake(marker) and _targets(marker, session) for marker in _wake_markers())


def live_wakes(session: str | None = None) -> list[spawn_state.SpawnMarker]:
    """Every wake run going right now — marker `running`, process identity live.

    The list form of `wake_in_flight` (same liveness, same targeting), for a
    reader that must SHOW what is awake rather than only ask whether anything
    is. `session` narrows the answer to the wakes of that one session; `None`
    answers for the whole installation. Sorted oldest first by wake id, which
    is sortable by construction (`new_job_id`), so the head of the list is the
    run that has been awake the longest.

    A finished marker, one whose process died, or one whose pid was
    recycled to a different process is not listed: a crashed wake run is not
    "awake", however recent its marker looks. A marker written before its
    process existed (`pid=None`) IS listed within its pre-spawn grace.
    Read-only: nothing here writes a marker.
    """

    return [
        marker
        for marker in _wake_markers()
        if _is_live_wake(marker) and (session is None or _targets(marker, session))
    ]


def _wake_markers() -> list[spawn_state.SpawnMarker]:
    """Every parseable wake marker on disk, running or not."""

    if not paths.SPAWN_LOG_DIR.is_dir():
        return []
    markers = []
    for path in sorted(paths.SPAWN_LOG_DIR.glob(f"{WAKE_PREFIX}*{_MARKER_SUFFIX}")):
        marker = spawn_state.read_marker(path)
        if marker is not None and is_wake(marker.id):
            markers.append(marker)
    return markers


def _is_live_wake(marker: spawn_state.SpawnMarker) -> bool:
    return marker.status == spawn_state.RUNNING and spawn_state.marker_is_live(marker)


def _targets(marker: spawn_state.SpawnMarker, session: str) -> bool:
    """Does this wake marker belong to `session`?

    `ensure_wake` writes the session into both fields, but the wake run
    re-writes its own marker while it works (`cli/chat.py:_marker`) and there
    `alarm_session` is empty — a wake arms no alarm. So either field counts.
    """

    return marker.alarm_session == session or marker.session == session
