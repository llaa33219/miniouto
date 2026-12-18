"""`miniouto session status` — is this session awake and running?

Automatic wake (`core/wake.py`) made one question matter more than it used to:
not "did the message arrive" (an insert always lands) but "did somebody wake
up to READ it". The answer lives in two per-installation marker files written
by OTHER processes, so it cannot be held in memory and has to be read back
from disk:

- `owners/<session>.json` (`core/owner.py`) — a live process is BOUND to the
  session (a TUI polling its inbox, or a one-shot `chat` draining mid-turn).
  Its own loop is the delivery, so nothing is spawned for it.
- `spawn-logs/wake-<id>.json` (`core/spawn_state.py`, via `core/wake.py`) — a
  detached `chat --alarms -c --name <session>` run that is going right now,
  draining the queued messages into a turn.

A session with neither is ASLEEP: its inbox fills and nothing reads it until
somebody inserts a message (which spawns a wake) or an operator runs the
wakeup by hand. That is the state this command exists to make visible.

The status commands are the one place stale markers are settled: before
reporting, they best-effort stamp dead `running` spawn markers `error` with
a finish timestamp (`spawn_state.settle_dead_markers`). Live markers and
the pure liveness filters (`pending_spawns` / `live_wakes`) are untouched.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

import typer

from ..core import inbox, owner, spawn_state, wake
from ..core.spawn_state import SpawnMarker
from ..storage import sessions as session_store
from ..storage import settings as settings_store
from ._yaml import print_yaml

app = typer.Typer(help="Inspect who owns a session and whether it is awake.")


@app.callback()
def _group() -> None:
    """Session inspection.

    A Typer app holding exactly one command and no callback collapses into
    THAT command, which would make `miniouto session` itself the status and
    eat the literal word `status` as a NAME. The callback pins the group shape.
    """


def owner_row(session: str) -> dict[str, Any] | None:
    """The live owner of `session`, or `None`. `boot` is left out on purpose.

    `owner_alive` parses the marker AND probes its pid, so what it answers is
    a fact rather than a claim — a marker left by a crashed owner reads as
    unowned. The marker is re-read only once the answer is "alive", so the
    row can never describe a different marker than the one that passed.
    `boot` is an internal handle (it lets a process recognise its OWN stale
    marker) and means nothing to a reader in another process.
    """

    if not owner.owner_alive(session):
        return None
    current = owner.read_owner(session)
    if current is None:
        return None
    return {"pid": current.pid, "kind": current.kind, "started": current.started}


def live_owners() -> list[dict[str, Any]]:
    """Every session that has a live owner right now, sorted by session name.

    Only markers that parse AND name a live process are listed — a marker is
    not an owner until its pid is. Reads the directory rather than the session
    list, because an owner is a fact about processes, not about transcripts.
    """

    if not owner.OWNERS_DIR.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for session in sorted(path.stem for path in owner.OWNERS_DIR.glob("*.json")):
        row = owner_row(session)
        if row is not None:
            rows.append({"session": session, **row})
    return rows


def wake_row(marker: SpawnMarker) -> dict[str, Any]:
    """One live wake run, reduced to what identifies and locates it."""

    return {
        "id": marker.id,
        "session": marker.session or marker.alarm_session,
        "pid": marker.pid,
        "started": marker.started,
    }


def live_wake_rows(session: str | None = None) -> list[dict[str, Any]]:
    """Every live wake run — of `session` when given, else of the whole install."""

    return [wake_row(marker) for marker in wake.live_wakes(session)]


@app.command("status")
def status_cmd(
    name: Annotated[
        str | None,
        typer.Argument(help="Session to inspect. Defaults to settings.session."),
    ] = None,
) -> None:
    """Show a session's owner, live wake runs and queue, as YAML.

    A session that does not exist is not an error: it reports `owner: null`
    with an empty queue, because asking about a name makes no claim that the
    name is real. With no NAME it answers for `settings.session`, which always
    names a session (`""` is never stored — the default is `default`).
    """

    spawn_state.settle_dead_markers()
    session = name or settings_store.load().session
    doc: dict[str, Any] = {
        "session": session,
        "owner": owner_row(session),
        "wakes": live_wake_rows(session),
        "pending": inbox.pending_count(session),
        "redirect_to": _redirect_to(session),
    }
    print_yaml(doc)


def _redirect_to(session: str) -> str:
    """`session`'s summarization pointer, or `""`. Follows nothing.

    Read straight off the session file, the way `list_sessions_with_meta`
    reads `cwd` (and for the same reason: `session_store.load` calls
    `ensure_dirs`, and a read must never write). The pointer is REPORTED, not
    followed — this command describes the session it was asked about. A
    missing or unreadable file is simply a session with no pointer.
    """

    try:
        raw = json.loads(session_store.path_for(session).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(raw, dict):
        return ""
    return str(raw.get("redirect_to") or "")
