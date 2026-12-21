"""The "is this session awake?" surface: `status` owners/wakes and `session status`.

Automatic wake made the important question "did somebody wake up to READ the message",
and the answer is a fact about OTHER processes, so it can only be read back from the
marker files they leave (`owners/<session>.json`, `spawn-logs/wake-<id>.json`). These
tests pin the read side: what counts as a live owner or a live wake, what is filtered
out, and that reading never writes.

Every test runs in a private ``MINIOUTO_HOME``: ownership and wake markers are
per-installation state, and a shared home would let one test's owner surface in
another's `status`.

NO MODEL IS EVER CALLED and NO PROCESS IS EVER SPAWNED: markers are written by hand.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from miniouto.cli import app as cli_app
from miniouto.cli import session as session_mod
from miniouto.core import inbox, owner, spawn_state
from miniouto.storage import sessions as session_store
from miniouto.storage import settings as settings_store

runner = CliRunner()

_REAL_POPEN = subprocess.Popen


def _dead_pid() -> int:
    """A pid that is provably gone: a finished, reaped child."""

    proc = _REAL_POPEN(["true"], stdin=subprocess.DEVNULL)
    proc.wait()
    return proc.pid


def _zombie() -> subprocess.Popen[bytes]:
    """A SIGKILLed child that is deliberately NOT reaped — kernel state `Z`.

    `os.kill(pid, 0)` still succeeds for it and `/proc/<pid>/stat` is still
    readable, so a pid probe alone keeps a marker naming it "live". The caller
    MUST reap it in a `finally` and keep the `Popen` referenced until then
    (see `tests/test_spawn_state.py:_zombie`).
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


@pytest.fixture(autouse=True)
def _scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private ``MINIOUTO_HOME`` per test, bound into every path holder.

    `storage.paths` derives its directories at import time and `core.inbox` /
    `core.spawn_state` / `core.owner` bind theirs from it, so a scratch home has
    to be pushed into each of them — the module constants are what the code reads.
    """

    home = tmp_path / "home"
    for target, value in (
        ("miniouto.storage.paths.ROOT", home),
        ("miniouto.storage.paths.INBOX_DIR", home / "inbox"),
        ("miniouto.storage.paths.SPAWN_LOG_DIR", home / "spawn-logs"),
        ("miniouto.storage.paths.SESSION_DIR", home / "sessions"),
        ("miniouto.storage.paths.SUBAGENT_RESULTS_DIR", home / "subagent-results"),
        ("miniouto.storage.paths.SESSION_CONFIG_DIR", home / "session-config"),
        ("miniouto.storage.paths.LOG_DIR", home / "logs"),
        ("miniouto.core.inbox.INBOX_DIR", home / "inbox"),
        ("miniouto.core.spawn_state.SPAWN_LOG_DIR", home / "spawn-logs"),
        ("miniouto.storage.sessions.SESSION_DIR", home / "sessions"),
        ("miniouto.storage.sessions.SESSION_INDEX_FILE", home / "sessions-index.json"),
        ("miniouto.core.owner.OWNERS_DIR", home / "owners"),
    ):
        monkeypatch.setattr(target, value)
    # A KNOWN active session, so "NAME omitted" tests do not depend on test order.
    # (`save` never stores `""` — that would fall back to the field default `default`.)
    settings_store.save(settings_store.Settings(session="default"))
    return home


# ── helpers: write markers by hand, as another process would have ───────────


def _live_pid() -> int:
    """This process's pid — what a live owner/wake marker carries in these tests."""

    return os.getpid()


def _owner(session: str, pid: int, *, kind: str = owner.TUI, boot: str = "other-process") -> Path:
    """Write an ownership marker for `session` by hand. Returns its path."""

    owner.OWNERS_DIR.mkdir(parents=True, exist_ok=True)
    path = owner.marker_path(session)
    path.write_text(
        json.dumps(
            {
                "session": session,
                "pid": pid,
                "boot": boot,
                "kind": kind,
                "started": "2026-12-13T05:00:00",
            }
        ),
        encoding="utf-8",
    )
    return path


def _wake(
    job_id: str,
    session: str,
    pid: int,
    *,
    status: str = spawn_state.RUNNING,
    pid_start_time: int | None = None,
) -> Path:
    """Write a wake marker by hand. Returns its path."""

    return spawn_state.write_marker(
        spawn_state.SpawnMarker(
            id=job_id,
            alarm_session="",  # a wake arms no alarm; the run's own marker carries none
            session=session,
            started="2026-12-13T05:01:00",
            log=None,
            status=status,
            pid=pid,
            pid_start_time=pid_start_time,
        )
    )


def _bg_run(job_id: str, session: str, pid: int) -> Path:
    """A NON-wake detached run (`chat --bg`): same marker scheme, no `wake-` prefix."""

    return spawn_state.write_marker(
        spawn_state.SpawnMarker(id=job_id, alarm_session="caller", session=session, pid=pid)
    )


def _queue(session: str, count: int) -> None:
    for index in range(count):
        inbox.insert(session, f"message {index}", kind="user")


def _load(result) -> dict:
    """Parse a command's stdout as exactly one YAML mapping."""

    docs = list(yaml.safe_load_all(result.stdout))
    assert len(docs) == 1, f"expected exactly one YAML document, got {len(docs)}"
    assert isinstance(docs[0], dict)
    return docs[0]


def _session(name: str, *, redirect_to: str = "") -> str:
    """An existing session file, so `redirect_to` has something to be read from."""

    session_store.save(
        name, session_store.SessionData(name=name, redirect_to=redirect_to)
    )
    return name


# ── `miniouto session status` ─────────────────────────────────────────────────


def test_session_status_reports_a_live_owner() -> None:
    # Given: a session with a live owner marker (this process, our own boot)
    session = "owned"
    assert owner.claim(session, owner.TUI) is True

    # When: the session is asked about
    result = runner.invoke(cli_app, ["session", "status", session])

    # Then: the owner row names the live process, and `boot` is NOT exposed
    assert result.exit_code == 0
    doc = _load(result)
    assert list(doc) == ["session", "owner", "wakes", "pending", "redirect_to"]
    assert doc["session"] == session
    assert list(doc["owner"]) == ["pid", "kind", "started"]
    assert doc["owner"]["pid"] == _live_pid()
    assert doc["owner"]["kind"] == owner.TUI
    assert "boot" not in doc["owner"]


def test_session_status_reports_no_owner_for_an_unowned_session() -> None:
    # Given: a session that exists but nobody is bound to
    session = _session("asleep")

    # When: it is asked about
    result = runner.invoke(cli_app, ["session", "status", session])

    # Then: `owner` is an explicit null, not a missing key and not an error
    assert result.exit_code == 0
    doc = _load(result)
    assert doc["owner"] is None
    assert doc["wakes"] == []
    assert doc["pending"] == 0


def test_session_status_of_a_session_that_does_not_exist_is_not_an_error() -> None:
    # Given: a name no session file, owner marker or inbox was ever written for
    # When: it is asked about
    result = runner.invoke(cli_app, ["session", "status", "never-existed"])

    # Then: exit 0, `owner: null`, an empty queue — asking is read-only, not a claim
    assert result.exit_code == 0
    doc = _load(result)
    assert doc == {
        "session": "never-existed",
        "owner": None,
        "wakes": [],
        "pending": 0,
        "redirect_to": "",
    }


def test_session_status_lists_a_live_wake_run() -> None:
    # Given: one wake run going for the session, its process alive
    session = "waking"
    _wake("wake-20260101-000001-aaaaaa", session, _live_pid())

    # When: the session is asked about
    result = runner.invoke(cli_app, ["session", "status", session])

    # Then: the wake is listed with what identifies and locates it
    assert result.exit_code == 0
    doc = _load(result)
    (row,) = doc["wakes"]
    assert list(row) == ["id", "session", "pid", "started"]
    assert row["id"] == "wake-20260101-000001-aaaaaa"
    assert row["session"] == session
    assert row["pid"] == _live_pid()
    assert row["started"] == "2026-12-13T05:01:00"


def test_session_status_hides_a_wake_whose_process_died() -> None:
    # Given: three wake markers for the session — alive, dead pid, and finished
    session = "waking"
    _wake("wake-20260101-000001-aaaaaa", session, _live_pid())
    _wake("wake-20260101-000002-bbbbbb", session, _dead_pid())
    _wake("wake-20260101-000003-cccccc", session, _live_pid(), status="done")

    # When: the session is asked about
    result = runner.invoke(cli_app, ["session", "status", session])

    # Then: only the genuinely live run is awake; a crashed or finished one is not
    assert result.exit_code == 0
    assert [row["id"] for row in _load(result)["wakes"]] == ["wake-20260101-000001-aaaaaa"]
    # And: the status command settled the crashed wake's marker to `error`
    settled = spawn_state.read_marker(spawn_state.marker_path("wake-20260101-000002-bbbbbb"))
    assert settled is not None and settled.status == "error" and settled.finished is not None


def test_status_commands_settle_dead_and_recycled_markers_to_error() -> None:
    # Given: a live-pid wake with a WRONG start time, a stranded pid=None wake,
    # a dead owner, and a genuinely live wake with the right start time
    session = "waking"
    live_start = spawn_state.process_start_time(_live_pid())
    _wake(
        "wake-20260101-000001-aaaaaa",
        session,
        _live_pid(),
        pid_start_time=live_start,
    )
    _wake(
        "wake-20260101-000002-bbbbbb",
        session,
        _live_pid(),
        pid_start_time=(live_start or 0) + 1,
    )
    _wake("wake-20260101-000003-cccccc", session, None)  # type: ignore[arg-type]
    _owner("crashed", _dead_pid(), kind=owner.CHAT)

    # When: both status surfaces run
    for argv in (["status"], ["session", "status", session]):
        result = runner.invoke(cli_app, argv)
        assert result.exit_code == 0
        doc = _load(result)
        assert doc["wakes"] == [doc["wakes"][0]] or doc["wakes"] == []
        assert [row["id"] for row in doc["wakes"]] == ["wake-20260101-000001-aaaaaa"]
        if "owner" in doc:
            assert doc["owner"] is None
        else:
            assert [row["session"] for row in doc["owners"]] == []

    # Then: the recycled and stranded markers settled to `error`; the live one did not
    for job_id in ("wake-20260101-000002-bbbbbb", "wake-20260101-000003-cccccc"):
        marker = spawn_state.read_marker(spawn_state.marker_path(job_id))
        assert marker is not None and marker.status == "error" and marker.finished is not None
    live_marker = spawn_state.read_marker(spawn_state.marker_path("wake-20260101-000001-aaaaaa"))
    assert live_marker is not None and live_marker.status == "running"


def test_status_commands_do_not_list_a_zombie_owner_or_wake() -> None:
    """A force-killed, unreaped process is not "awake", whichever surface asks.

    `os.kill(pid, 0)` succeeds for a zombie and its `/proc` start time is still
    readable, so markers naming one pass the pid probe AND the identity check
    alike. Both markers below therefore carry the zombie's REAL start time —
    only the thread rule can reject them. Alongside them sits a genuinely live
    wake, so the listing is proven to filter rather than come back empty.
    """

    # Given: one SIGKILLed unreaped child, an owner marker and a wake marker
    # naming it (both with its true start time), and one live wake
    proc = _zombie()
    try:
        start = spawn_state.process_start_time(proc.pid)
        assert isinstance(start, int)  # a zombie's start time IS readable
        path = _owner("killed", proc.pid, kind=owner.TUI)
        path.write_text(
            json.dumps({**json.loads(path.read_text(encoding="utf-8")), "start_time": start}),
            encoding="utf-8",
        )
        _wake("wake-20260101-000002-bbbbbb", "waking", proc.pid, pid_start_time=start)
        _wake("wake-20260101-000001-aaaaaa", "waking", _live_pid())

        # When: every status surface runs — `status` (whole install), the
        # session whose wake died, and the session whose owner died
        surfaces = (
            (["status"], ["wake-20260101-000001-aaaaaa"]),
            (["session", "status", "waking"], ["wake-20260101-000001-aaaaaa"]),
            (["session", "status", "killed"], []),  # no wake belongs to this one
        )
        for argv, live_wake_ids in surfaces:
            result = runner.invoke(cli_app, argv)
            assert result.exit_code == 0
            doc = _load(result)

            # Then: the zombie is listed NOWHERE, and the live wake still is
            # wherever it belongs — the listing filters, it does not just empty
            assert [row["id"] for row in doc["wakes"]] == live_wake_ids
            if "owner" in doc:
                assert doc["owner"] is None
            else:
                assert doc["owners"] == []

        # And: the zombie's running marker settled to `error`
        settled = spawn_state.read_marker(spawn_state.marker_path("wake-20260101-000002-bbbbbb"))
        assert settled is not None and settled.status == "error" and settled.finished is not None
    finally:
        proc.wait()  # reap: never leak a zombie out of the suite


def test_session_status_hides_a_wake_that_belongs_to_another_session() -> None:
    # Given: a live wake run, but for a different session
    _wake("wake-20260101-000001-aaaaaa", "other", _live_pid())

    # When: THIS session is asked about
    result = runner.invoke(cli_app, ["session", "status", "mine"])

    # Then: it is not this session's wake, so it is not listed
    assert result.exit_code == 0
    assert _load(result)["wakes"] == []


def test_session_status_counts_only_this_sessions_queued_messages() -> None:
    # Given: three messages queued here, two in another session's inbox
    _queue("mine", 3)
    _queue("theirs", 2)

    # When: the session is asked about
    result = runner.invoke(cli_app, ["session", "status", "mine"])

    # Then: `pending` is this inbox's count, and nothing was consumed to learn it
    assert result.exit_code == 0
    assert _load(result)["pending"] == 3
    assert inbox.pending_count("mine") == 3
    assert inbox.pending_count("theirs") == 2


def test_session_status_reports_the_redirect_pointer_without_following_it() -> None:
    # Given: a summarized session pointing at its successor, and the successor owned
    _session("summarized", redirect_to="cont-xyz")
    assert owner.claim("cont-xyz", owner.TUI) is True

    # When: the summarized session is asked about
    result = runner.invoke(cli_app, ["session", "status", "summarized"])

    # Then: the pointer is reported, but the owner of the TARGET is not borrowed
    assert result.exit_code == 0
    doc = _load(result)
    assert doc["redirect_to"] == "cont-xyz"
    assert doc["owner"] is None


def test_session_status_defaults_to_the_active_session_when_name_is_omitted() -> None:
    # Given: the active session, which has a live owner
    settings_store.save(settings_store.Settings(session="active"))
    assert owner.claim("active", owner.CHAT) is True

    # When: no NAME is given
    result = runner.invoke(cli_app, ["session", "status"])

    # Then: it answers for `settings.session`
    assert result.exit_code == 0
    doc = _load(result)
    assert doc["session"] == "active"
    assert doc["owner"]["kind"] == owner.CHAT


def test_session_status_treats_an_empty_name_as_omitted() -> None:
    # Given: the active session, and a live owner on it
    settings_store.save(settings_store.Settings(session="active"))
    assert owner.claim("active", owner.TUI) is True

    # When: NAME is passed as an empty string
    result = runner.invoke(cli_app, ["session", "status", ""])

    # Then: it is the same as omitting it — the active session answers, exit 0
    assert result.exit_code == 0
    assert _load(result)["session"] == "active"


def test_session_status_still_emits_yaml_when_the_wake_directory_is_missing() -> None:
    # Given: a fresh installation — `spawn-logs/` does not exist at all
    # When: any session is asked about
    result = runner.invoke(cli_app, ["session", "status", "any"])

    # Then: no wake is reported and the document is still complete
    assert result.exit_code == 0
    assert _load(result)["wakes"] == []


# ── `miniouto status`: owners + wakes ─────────────────────────────────────────


def test_status_lists_only_live_owners() -> None:
    # Given: three owner markers — alive (our own claim), a dead pid, and a corrupt file
    assert owner.claim("alive", owner.TUI) is True
    _owner("crashed", _dead_pid(), kind=owner.CHAT)
    owner.OWNERS_DIR.mkdir(parents=True, exist_ok=True)
    (owner.OWNERS_DIR / "corrupt.json").write_text("}{ not json", encoding="utf-8")

    # When: status is printed
    result = runner.invoke(cli_app, ["status"])

    # Then: a marker is an owner only once its pid is alive; `boot` stays internal
    assert result.exit_code == 0
    owners = _load(result)["owners"]
    assert [row["session"] for row in owners] == ["alive"]
    assert list(owners[0]) == ["session", "pid", "kind", "started"]
    assert owners[0]["pid"] == _live_pid()
    assert "boot" not in owners[0]


def test_status_lists_only_live_wakes() -> None:
    # Given: a live wake, a dead one, a finished one, and a live `--bg` run
    _wake("wake-20260101-000001-aaaaaa", "s", _live_pid())
    _wake("wake-20260101-000002-bbbbbb", "s", _dead_pid())
    _wake("wake-20260101-000003-cccccc", "s", _live_pid(), status="done")
    _bg_run("spawn-20260101-000004-dddddd", "s", _live_pid())

    # When: status is printed
    result = runner.invoke(cli_app, ["status"])

    # Then: only the genuinely live WAKE is awake — a `--bg` run is not a wake
    assert result.exit_code == 0
    wakes = _load(result)["wakes"]
    assert [row["id"] for row in wakes] == ["wake-20260101-000001-aaaaaa"]
    assert list(wakes[0]) == ["id", "session", "pid", "started"]


def test_status_appends_owners_and_wakes_after_every_existing_key() -> None:
    # Given: ordinary installed state
    # When: status is printed
    result = runner.invoke(cli_app, ["status"])

    # Then: the ten original keys keep their order and the two new ones come last
    assert result.exit_code == 0
    assert list(_load(result)) == [
        "provider", "model", "subagent", "style", "session", "storage",
        "providers", "styles", "skills", "sessions", "owners", "wakes",
    ]


def test_status_reports_empty_lists_on_a_fresh_installation() -> None:
    # Given: no owner has ever claimed and no run was ever detached
    # When: status is printed
    result = runner.invoke(cli_app, ["status"])

    # Then: both keys are present and empty — never missing, never null
    assert result.exit_code == 0
    doc = _load(result)
    assert doc["owners"] == []
    assert doc["wakes"] == []


# ── read-only: looking writes nothing ──────────────────────────────────────────


def _snapshot(home: Path) -> dict[str, tuple[int, int, str]]:
    import hashlib

    return {
        str(path.relative_to(home)): (
            path.stat().st_mtime_ns,
            path.stat().st_size,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(home.rglob("*"))
        if path.is_file()
    }


def test_reading_the_surface_writes_no_marker() -> None:
    # Given: a live owner, a live wake, a queued message — state worth reading
    session = "watched"
    assert owner.claim(session, owner.TUI) is True
    _wake("wake-20260101-000001-aaaaaa", session, _live_pid())
    _queue(session, 1)
    home = owner.OWNERS_DIR.parent
    before = _snapshot(home)

    # When: both read surfaces are asked, several times over
    for argv in (["session", "status", session], ["session", "status", "nope"]):
        assert runner.invoke(cli_app, argv).exit_code == 0

    # Then: nothing under the state directories was added, removed or rewritten
    after = _snapshot(home)
    assert sorted(after) == sorted(before)
    assert after == before


def test_live_owners_tolerates_a_missing_owners_directory() -> None:
    # Given: `owners/` does not exist (a fresh installation — ensure_dirs does not make it)
    assert owner.OWNERS_DIR.exists() is False

    # When / Then: the listing is simply empty, not an error
    assert session_mod.live_owners() == []
