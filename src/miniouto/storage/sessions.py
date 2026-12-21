"""Persistent chat sessions: restorable history + display turns.

Schema v2 splits a session into two sections:

- `history`: coreouto `Message` dumps (`model_dump(mode="json")`), system
  messages excluded. This is the exact transcript fed back to
  `agent.call_sync(history=...)` on resume, so it contains the full loop —
  intermediate assistant messages, tool calls, and tool results — matching
  coreouto `examples/21_loop_history.py`. Rewritten in full after every
  turn from `Response.messages` (minus system), so it is always exactly what
  the model saw — nothing rewrites it mid-loop (summarization is explicit:
  `core/summary.py` + the `continue_session` tool hand work to a NEW session
  instead). Additionally, the chat runner persists a sanitized snapshot at
  every loop iteration (`update_history`), so a force-killed process still
  leaves a resumable transcript instead of rolling back to the previous turn.

- `turns`: display-only records (user prompt, loop events, final answer).
  Thinking/reasoning lives here as `kind="thinking"` events — coreouto's
  providers never put thinking into `Message` objects, so it cannot be
  part of the restorable history.

Turn lifecycle (`TurnRecord.status`): a turn is appended with
`status="running"` when it starts (`begin_turn`) and its `events` are
rewritten incrementally as the loop emits them (`update_turn_events`); on
completion `finish_turn` stamps `status="done"` (or `"interrupted"` when
the loop was cancelled/errored). A turn still marked `"running"` on disk
means its writer died mid-turn (SIGKILL, terminal close, crash) — readers
render it as interrupted, and `begin_turn` reaps such stale records before
starting a new turn.

v1 files (no `version` key, flat `messages` list) are migrated on load.

`redirect_to` (optional) names the session that continues this one after a
summary hand-off. Plain viewing never follows it; interactive use resolves
the link via `resolve_redirect` (chains supported, cycles defended).
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import paths_runtime
from .paths import SESSION_DIR, SESSION_INDEX_FILE, ensure_dirs

SCHEMA_VERSION = 2
INDEX_VERSION = 1

# Hard cap on the redirect chain in `resolve_redirect`: a hand-edited or
# buggy file must never be able to loop the walk forever.
REDIRECT_MAX_CHAIN = 64

STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_INTERRUPTED = "interrupted"


def _utcnow() -> str:
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


@dataclass
class TurnRecord:
    """One user→assistant exchange plus the loop events produced during it."""

    user: str
    assistant: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    ts: str = field(default_factory=_utcnow)
    status: str = STATUS_DONE

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"ts": self.ts, "user": self.user, "assistant": self.assistant}
        if self.events:
            d["events"] = self.events
        if self.status != STATUS_DONE:
            d["status"] = self.status
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> TurnRecord:
        events = d.get("events")
        return cls(
            user=str(d.get("user") or ""),
            assistant=str(d.get("assistant") or ""),
            events=[e for e in events if isinstance(e, dict)] if isinstance(events, list) else [],
            ts=str(d.get("ts") or _utcnow()),
            status=str(d.get("status") or STATUS_DONE),
        )


@dataclass
class SessionData:
    name: str
    history: list[dict[str, Any]] = field(default_factory=list)
    turns: list[TurnRecord] = field(default_factory=list)
    # Launch directory, stamped on the first turn only; "" for sessions
    # written before this field existed (they group as "other" in pickers).
    cwd: str = ""
    # Session that continues this one after a summary hand-off; "" for
    # sessions that were never summarized. Interactive triggers follow it
    # (`resolve_redirect`), plain viewing does not.
    redirect_to: str = ""


def path_for(name: str) -> Path:
    return SESSION_DIR / f"{name}.json"


def load(name: str) -> SessionData:
    """Load a session, tolerating corrupt files and migrating v1 envelopes.

    Never raises on bad content — a broken session file yields an empty
    SessionData rather than crashing the TUI/CLI.
    """

    ensure_dirs()
    p = path_for(name)
    if not p.exists():
        return SessionData(name=name)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return SessionData(name=name)
    if not isinstance(raw, dict):
        return SessionData(name=name)
    if raw.get("version") == SCHEMA_VERSION:
        history = [d for d in raw.get("history", []) if isinstance(d, dict)]
        turns = [TurnRecord.from_dict(t) for t in raw.get("turns", []) if isinstance(t, dict)]
        return SessionData(
            name=name,
            history=history,
            turns=turns,
            cwd=str(raw.get("cwd") or ""),
            redirect_to=str(raw.get("redirect_to") or ""),
        )
    return _migrate_v1(name, raw)


def save(name: str, data: SessionData) -> None:
    ensure_dirs()
    payload_dict: dict[str, Any] = {
        "version": SCHEMA_VERSION,
        "session": name,
        "updated": _utcnow(),
    }
    if data.cwd:
        payload_dict["cwd"] = data.cwd
    if data.redirect_to:
        payload_dict["redirect_to"] = data.redirect_to
    payload_dict["history"] = data.history
    payload_dict["turns"] = [t.to_dict() for t in data.turns]
    payload = json.dumps(payload_dict, ensure_ascii=False, indent=2)
    path = path_for(name)
    # Atomic write: incremental persistence saves on nearly every loop
    # event, so a SIGKILL mid-write must not leave a torn JSON file.
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, path)
    _update_index_entry(name, data, path)


def set_redirect(name: str, target: str) -> bool:
    """Stamp `redirect_to` on an existing session; report whether it took.

    A summarized session points at the session continuing it, so the
    hand-off survives the process that performed it. An empty `target`
    clears the field (`save` omits it), `name == target` is rejected — a
    self-redirect would pin the walk on its first step — and a session
    that does not exist yet is never created here: redirects belong to
    sessions that already happened.
    """

    if not path_for(name).exists():
        return False
    if target == name:
        return False
    data = load(name)
    data.redirect_to = target
    save(name, data)
    _forward_inbox(name, target)
    return True


def _forward_inbox(name: str, target: str) -> None:
    """Move pending inbox messages from a summarized session to its successor.

    An alarm that arrived BEFORE the hand-off sits in the old session's inbox;
    the conversation now polls the new one, so without the move the message is
    stranded forever. Renaming the files (atomic, same filesystem) delivers
    them to the session that continues the work. Best-effort: a failure here
    costs the forward, never the redirect — the drain also follows the chain.
    """

    from ..core import inbox

    try:
        src_dir = inbox.inbox_dir(name)
        if not src_dir.is_dir():
            return
        dst_dir = inbox.inbox_dir(target)
        dst_dir.mkdir(parents=True, exist_ok=True)
        for path in src_dir.glob("*.json"):
            try:
                path.rename(dst_dir / path.name)
            except OSError:
                continue
    except Exception:
        pass


def resolve_redirect(name: str) -> tuple[str, list[str]]:
    """Follow `redirect_to` links to the final session.

    Returns `(final, chain)`; `chain` names every session visited in
    order, starting with `name`, so callers can show the whole hop path.
    A session without a redirect resolves to `(name, [name])`. The walk
    stops at the last valid session on a cycle (A→B→A), a self-reference
    or a missing successor, and at `REDIRECT_MAX_CHAIN` entries — it
    never loops forever.
    """

    chain = [name]
    seen = {name}
    current = name
    while len(chain) < REDIRECT_MAX_CHAIN:
        target = load(current).redirect_to
        if not target or target == current or target in seen:
            break
        chain.append(target)
        seen.add(target)
        current = target
    return current, chain


def redirect_chain(name: str) -> list[str]:
    """The chain half of `resolve_redirect`, for redirect notices."""

    return resolve_redirect(name)[1]


def _find_running_turn(data: SessionData) -> TurnRecord | None:
    for turn in reversed(data.turns):
        if turn.status == STATUS_RUNNING:
            return turn
    return None


def begin_turn(name: str, prompt: str) -> None:
    """Append a `status="running"` turn at turn start.

    Any stale running turn found on disk belongs to a dead writer (the
    process was force-killed before `finish_turn`), so it is reaped to
    `"interrupted"` first — from here on the only running turn is ours.

    The launch directory is stamped here, once: a session belongs to the
    directory it was created in, so later turns (even from another
    directory) never overwrite it.
    """

    data = load(name)
    if not data.cwd:
        data.cwd = str(paths_runtime.INVOCATION_CWD)
    for turn in data.turns:
        if turn.status == STATUS_RUNNING:
            turn.status = STATUS_INTERRUPTED
    data.turns.append(TurnRecord(user=prompt, status=STATUS_RUNNING))
    save(name, data)


def update_turn_events(name: str, events: list[dict[str, Any]]) -> None:
    """Rewrite the running turn's events (called on nearly every loop event)."""

    data = load(name)
    turn = _find_running_turn(data)
    if turn is None:
        return
    turn.events = list(events)
    save(name, data)


def update_history(name: str, history: list[dict[str, Any]]) -> None:
    """Persist a sanitized mid-loop history snapshot for crash resumption."""

    data = load(name)
    data.history = list(history)
    save(name, data)


def prune_turn_events(name: str, msg_refs: list[str]) -> int:
    """Drop the display events of removed messages; return how many went.

    A history repair can reach back past the current turn: a resumed
    session's poisoned message may sit in an earlier turn's assistant
    message, and its tool rows are recorded in THAT turn's event list.
    So the sweep is over every turn, not just the running one — otherwise
    the file would keep showing a tool call the model no longer has.

    `msg_refs` are `str(id(message))` values from the live process, so
    only the current turn's events can actually match. Unknown refs are a
    no-op: nothing is saved when nothing was removed.
    """

    if not msg_refs:
        return 0
    refs = set(msg_refs)
    data = load(name)
    removed = 0
    for turn in data.turns:
        kept = [e for e in turn.events if e.get("msg_ref") not in refs]
        removed += len(turn.events) - len(kept)
        turn.events = kept
    if removed:
        save(name, data)
    return removed


def finish_turn(
    name: str,
    *,
    prompt: str = "",
    assistant: str,
    status: str = STATUS_DONE,
    events: list[dict[str, Any]] | None = None,
    history: list[dict[str, Any]] | None = None,
) -> None:
    """Stamp the running turn done/interrupted and optionally rewrite history.

    `core/chat.py` passes the sanitized live transcript for a turn that ended
    without a `Response` (stop, failure, interrupt), so what the model was last
    sent is kept; `history=None` keeps the on-disk transcript as-is instead.
    The prompt fallback only matters when `begin_turn` never landed (e.g. disk
    error at start).
    """

    data = load(name)
    turn = _find_running_turn(data)
    if turn is None:
        turn = TurnRecord(user=prompt, status=STATUS_RUNNING)
        data.turns.append(turn)
    turn.assistant = assistant
    turn.status = status
    if events is not None:
        turn.events = list(events)
    if history is not None:
        data.history = list(history)
    save(name, data)


def create(name: str) -> None:
    """Touch an empty session so it shows up in `list_sessions`."""

    if not path_for(name).exists():
        save(name, SessionData(name=name))


def clear(name: str) -> None:
    p = path_for(name)
    if p.exists():
        p.unlink()
        _remove_index_entry(name)


def list_sessions() -> list[str]:
    ensure_dirs()
    return sorted(p.stem for p in SESSION_DIR.glob("*.json"))


def list_sessions_by_mtime() -> list[str]:
    """Session names, most recently written first (TUI picker order)."""

    ensure_dirs()

    def mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    return [p.stem for p in sorted(SESSION_DIR.glob("*.json"), key=mtime, reverse=True)]


def _session_dir_mtime_ns() -> int | None:
    """Return `SESSION_DIR`'s nanosecond mtime, or None when it does not exist."""

    try:
        return SESSION_DIR.stat().st_mtime_ns
    except OSError:
        return None


def _count_session_files() -> int:
    """Count `*.json` files in `SESSION_DIR` via directory entries (no file reads)."""

    try:
        with os.scandir(SESSION_DIR) as it:
            return sum(1 for entry in it if entry.name.endswith(".json"))
    except OSError:
        return 0


def _read_index() -> tuple[dict[str, dict[str, Any]], int] | None:
    """Parse `SESSION_INDEX_FILE`; return `(entries, dir_mtime_ns)` or None if invalid."""

    try:
        raw = json.loads(SESSION_INDEX_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict) or raw.get("version") != INDEX_VERSION:
        return None
    entries = raw.get("entries")
    dir_mtime_ns = raw.get("dir_mtime_ns")
    if (
        not isinstance(entries, dict)
        or not isinstance(dir_mtime_ns, int)
        or isinstance(dir_mtime_ns, bool)
    ):
        return None
    parsed: dict[str, dict[str, Any]] = {}
    for name, item in entries.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            return None
        mtime = item.get("mtime")
        cwd = item.get("cwd", "")
        redirect_to = item.get("redirect_to", "")
        if (
            not isinstance(mtime, (int, float))
            or isinstance(mtime, bool)
            or not isinstance(cwd, str)
            or not isinstance(redirect_to, str)
        ):
            return None
        parsed[name] = {"cwd": cwd, "mtime": float(mtime), "redirect_to": redirect_to}
    return parsed, dir_mtime_ns


def _write_index(entries: dict[str, dict[str, Any]], dir_mtime_ns: int) -> None:
    """Atomically persist the derived session index (best-effort; never calls `ensure_dirs`)."""

    payload = json.dumps(
        {
            "version": INDEX_VERSION,
            "dir_mtime_ns": dir_mtime_ns,
            "entries": entries,
        },
        ensure_ascii=False,
    )
    tmp = SESSION_INDEX_FILE.with_name(f"{SESSION_INDEX_FILE.name}.{os.getpid()}.tmp")
    try:
        SESSION_INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, SESSION_INDEX_FILE)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()


def _update_index_entry(name: str, data: SessionData, path: Path) -> None:
    """Update a single session's index entry right after `save()` (best-effort)."""

    try:
        mtime = path.stat().st_mtime
        dir_mtime_ns = _session_dir_mtime_ns()
        if dir_mtime_ns is None:
            return
        loaded = _read_index()
        if loaded is None:
            return
        entries, _old_dir_mtime_ns = loaded
        entries[name] = {
            "cwd": data.cwd,
            "mtime": mtime,
            "redirect_to": data.redirect_to,
        }
        _write_index(entries, dir_mtime_ns)
    except Exception:
        pass


def _remove_index_entry(name: str) -> None:
    """Drop a removed session from the index right after `clear()` (best-effort)."""

    try:
        dir_mtime_ns = _session_dir_mtime_ns()
        if dir_mtime_ns is None:
            return
        loaded = _read_index()
        if loaded is None:
            return
        entries, _old_dir_mtime_ns = loaded
        entries.pop(name, None)
        _write_index(entries, dir_mtime_ns)
    except Exception:
        pass


def _scan_session_file(p: Path) -> dict[str, Any]:
    """Read `(cwd, mtime, redirect_to)` straight from one session JSON file."""

    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0.0
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"cwd": "", "mtime": mtime, "redirect_to": ""}
    if not isinstance(raw, dict):
        return {"cwd": "", "mtime": mtime, "redirect_to": ""}
    return {
        "cwd": str(raw.get("cwd") or ""),
        "mtime": mtime,
        "redirect_to": str(raw.get("redirect_to") or ""),
    }


def _rebuild_index(dir_mtime_ns: int) -> dict[str, dict[str, Any]]:
    """Full-scan `SESSION_DIR` and atomically refresh `SESSION_INDEX_FILE`.

    The index is stamped with the `dir_mtime_ns` the caller sampled BEFORE the
    scan. If the directory changed while scanning, that stamp no longer matches
    on the next listing, which simply rebuilds again — so a torn snapshot is
    never trusted, and nothing is skipped here.
    """

    entries = {p.stem: _scan_session_file(p) for p in SESSION_DIR.glob("*.json")}
    _write_index(entries, dir_mtime_ns)
    return entries


def list_sessions_with_meta() -> list[tuple[str, str, float]]:
    """`(name, cwd, mtime)` per session, most recently written first.

    Reads from the derived `SESSION_INDEX_FILE` when it matches `SESSION_DIR`'s
    current `dir_mtime_ns` and file count, falling back to a direct scan and
    atomic index rebuild on miss/mismatch/corruption. Never calls `load()` or
    `ensure_dirs()`, so bundled style files are never force-written. Missing,
    unreadable or unparseable session files yield an empty `cwd` and a `mtime`
    of 0.0.
    """

    dir_mtime_ns = _session_dir_mtime_ns()
    if dir_mtime_ns is None:
        return []

    loaded = _read_index()
    entries: dict[str, dict[str, Any]] | None = None
    if loaded is not None:
        idx_entries, idx_dir_mtime_ns = loaded
        if idx_dir_mtime_ns == dir_mtime_ns and len(idx_entries) == _count_session_files():
            entries = idx_entries

    if entries is None:
        entries = _rebuild_index(dir_mtime_ns)

    metas = [(name, item["cwd"], item["mtime"]) for name, item in entries.items()]
    metas.sort(key=lambda m: m[2], reverse=True)
    return metas


def _migrate_v1(name: str, raw: dict[str, Any]) -> SessionData:
    """Convert a v1 flat `messages` list into history + synthesized turns.

    v1 only ever stored user prompts and the final assistant message (plus
    a `(session created)` system marker, dropped here), so the migrated
    history is exactly those records re-shaped as coreouto Message dicts.
    """

    history: list[dict[str, Any]] = []
    turns: list[TurnRecord] = []
    current: TurnRecord | None = None
    messages = raw.get("messages")
    if isinstance(messages, list):
        for m in messages:
            if not isinstance(m, dict):
                continue
            role = m.get("role")
            if role not in ("user", "assistant", "tool"):
                continue
            entry: dict[str, Any] = {"role": role, "content": m.get("content") or ""}
            if m.get("tool_calls"):
                entry["tool_calls"] = m["tool_calls"]
            if m.get("tool_call_id"):
                entry["tool_call_id"] = m["tool_call_id"]
            if m.get("name"):
                entry["name"] = m["name"]
            history.append(entry)
            if role == "user":
                current = TurnRecord(user=str(m.get("content") or ""))
                turns.append(current)
            elif role == "assistant" and current is not None:
                current.assistant = str(m.get("content") or "")
    return SessionData(name=name, history=history, turns=turns)
