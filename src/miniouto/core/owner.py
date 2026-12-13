"""Session ownership markers: which live process is bound to a session.

A session's inbox (`core/inbox.py`) is a queue anybody may write to and nobody
is obliged to read. The question a writer must answer before it walks away is
"will somebody drain this?" — and the answer is a fact about OTHER processes:
a running TUI polls its own inbox, and a one-shot `chat` run drains mid-turn
through the runtime's BEFORE_LLM_CALL hook, but once both are gone a message
just sits there. That fact cannot live in memory (the writer and the owner are
separate processes), so it lives in a small marker file: one JSON document per
owned session under `<ROOT>/owners/`, written by the process that owns the
session and removed by the same process when it lets go.

Liveness is read from the marker, never trusted blindly. Two fields make a
marker a claim rather than a guess:

- `pid` — the owning process. A dead pid means no owner, however recent the
  marker looks (`spawn_state.is_pid_alive`, the same probe the detached-run
  markers use).
- `boot` — a random id minted ONCE per process. A pid alone is not a handle:
  the OS recycles pids, and a marker left behind by a crashed owner would
  come back as a false "alive" the moment some unrelated process is handed
  that number — worst case this very interpreter, re-run as a new process with
  the old pid. `boot` is what lets a process recognise its OWN stale marker
  (same pid, other boot) and read it as unowned.

`claim` is deliberately not a lock. Two processes may both believe they own a
session; the inbox tolerates it (one consumer unlinks first, the other simply
sees nothing), and refusing a second TUI or a second chat run would be a far
worse failure than a doubled drain. So a claim against a live owner simply
returns `False` and the caller carries on — it is an advisory record for
message writers, not a mutex.

Corrupt or unreadable markers read as "no owner": an unparseable file must
never turn into a refusal to deliver.
"""

from __future__ import annotations

import contextlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..storage import paths
from . import spawn_state

# `storage/paths.py` does not declare an owners directory, so the location is
# derived here from the one root every other path derives from.
OWNERS_DIR: Path = paths.ROOT / "owners"
"""One `<session>.json` marker per owned session."""

_SUFFIX = ".json"

CHAT = "chat"
TUI = "tui"

# Minted once per process: every marker this process writes carries it, so a
# marker with our pid but a different boot was left by an EARLIER process that
# happened to get the same pid.
_BOOT = uuid.uuid4().hex


@dataclass(frozen=True, slots=True)
class Owner:
    """One ownership marker, as read back from disk."""

    session: str
    pid: int
    boot: str
    kind: str
    started: str


def marker_path(session: str) -> Path:
    """Where `session`'s ownership marker lives, whether or not it exists."""

    return OWNERS_DIR / f"{session}{_SUFFIX}"


def claim(session: str, kind: str) -> bool:
    """Record THIS process as `session`'s owner, unless a live one already has it.

    Returns `True` when the marker is now ours (freshly written, or taken over
    from a dead or stale marker), `False` when another live process owns the
    session and nothing was written. A `False` is never an error for the
    caller: the session still works, it is merely not the one a message writer
    would wake.
    """

    current = read_owner(session)
    if current is not None and _is_live_elsewhere(current):
        return False
    if current is not None and current.pid == os.getpid() and current.boot == _BOOT:
        return True  # already ours and current — a re-pin keeps its original start time
    _write(
        Owner(
            session=session,
            pid=os.getpid(),
            boot=_BOOT,
            kind=kind,
            started=datetime.now().isoformat(timespec="seconds"),
        )
    )
    return True


def release(session: str) -> None:
    """Remove `session`'s marker, but only when it is THIS process's own.

    Another process may have claimed the session since (this one moved off it
    and carried on, then a new owner pinned it) — deleting that marker would
    strip a live owner of the record a message writer needs. So the marker is
    compared on pid AND boot before it is unlinked.
    """

    current = read_owner(session)
    if current is None or current.pid != os.getpid() or current.boot != _BOOT:
        return
    # A marker we cannot remove still reads as gone once this pid exits.
    with contextlib.suppress(OSError):
        marker_path(session).unlink(missing_ok=True)


def owner_alive(session: str) -> bool:
    """Is some live process bound to `session` right now?

    `False` when there is no marker, when the marker is unreadable, when its
    process is gone, or when it is this process's own STALE marker (same pid,
    another boot) — the ways a claim stops being true. Only a marker that says
    "a live process holds this" counts, because the decision it drives is
    whether to spend a wake run on the session.
    """

    return _is_live_elsewhere(read_owner(session))


def read_owner(session: str) -> Owner | None:
    """Parse `session`'s marker. Missing, corrupt or malformed yields `None`."""

    try:
        payload = json.loads(marker_path(session).read_text(encoding="utf-8"))
        pid = payload["pid"]
        if isinstance(pid, bool) or not isinstance(pid, int):
            return None
        return Owner(
            session=session,
            pid=pid,
            boot=str(payload.get("boot") or ""),
            kind=str(payload.get("kind") or ""),
            started=str(payload.get("started") or ""),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _is_live_elsewhere(owner: Owner | None) -> bool:
    """Does `owner` name a process that is alive and is not a stale self-marker?

    The pid probe is the whole proof on offer, and it is blind in exactly one
    direction that matters here: a marker left by an EARLIER process that had
    THIS process's pid looks alive, because this process is alive. The boot
    mismatch is the only thing that tells the two apart.

    A pid recycled to some unrelated process remains the known false-positive
    (the same one `spawn_state` documents): it costs a message that waits for a
    wake nobody spawns, bounded by an operator running `chat --alarms -c`.
    """

    if owner is None:
        return False
    if owner.pid == os.getpid():
        return owner.boot == _BOOT
    return spawn_state.is_pid_alive(owner.pid)


def _write(owner: Owner) -> None:
    """Persist `owner` atomically (tmp + `os.replace`). Never raises."""

    try:
        path = marker_path(owner.session)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "session": owner.session,
                    "pid": owner.pid,
                    "boot": owner.boot,
                    "kind": owner.kind,
                    "started": owner.started,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except OSError:
        pass  # a marker we could not write only costs a redundant wake run
