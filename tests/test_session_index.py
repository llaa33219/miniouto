"""Tests for the derived session metadata index (`sessions-index.json`).

Covers rebuild accuracy, directory mtime change detection (add/delete),
corrupt/version-mismatch index fallback, save/clear/redirect incremental
updates, best-effort resilience on index write errors, no `ensure_dirs`
invocation during listing, and cold vs. warm performance bounds.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from miniouto.storage import sessions as session_store
from miniouto.storage.paths import SESSION_DIR, SESSION_INDEX_FILE


@pytest.fixture()
def isolated_session_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Point `sessions` at a clean scratch directory + index file per test."""

    session_dir = tmp_path / "sessions"
    index_file = tmp_path / "sessions-index.json"
    monkeypatch.setattr(session_store, "SESSION_DIR", session_dir)
    monkeypatch.setattr(session_store, "SESSION_INDEX_FILE", index_file)
    return session_dir, index_file


def _direct_scan(session_dir: Path) -> list[tuple[str, str, float]]:
    """Reference full-scan implementation matching pre-index behavior."""

    metas: list[tuple[str, str, float]] = []
    if not session_dir.exists():
        return metas
    for p in session_dir.glob("*.json"):
        mtime = p.stat().st_mtime
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            cwd = str(raw.get("cwd") or "") if isinstance(raw, dict) else ""
        except (OSError, json.JSONDecodeError):
            cwd = ""
        metas.append((p.stem, cwd, mtime))
    metas.sort(key=lambda m: m[2], reverse=True)
    return metas


def test_rebuild_matches_full_scan_and_persists_index_schema(
    isolated_session_store: tuple[Path, Path],
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)

    specs = [
        (
            "alpha",
            {"version": 2, "session": "alpha", "cwd": "/work/a", "redirect_to": "beta"},
            1000,
        ),
        ("beta", {"version": 2, "session": "beta", "cwd": "/work/b"}, 3000),
        ("legacy", {"version": 2, "session": "legacy"}, 2000),
        ("corrupt", None, 1500),
    ]
    for name, payload, ts in specs:
        p = session_dir / f"{name}.json"
        p.write_text("{bad json" if payload is None else json.dumps(payload), encoding="utf-8")
        os.utime(p, (ts, ts))

    expected = _direct_scan(session_dir)

    # First call: no index yet -> full scan + rebuild.
    assert not index_file.exists()
    first = session_store.list_sessions_with_meta()
    assert first == expected
    assert index_file.exists()

    # Check index JSON shape.
    raw = json.loads(index_file.read_text(encoding="utf-8"))
    assert raw["version"] == session_store.INDEX_VERSION
    assert isinstance(raw["dir_mtime_ns"], int)
    assert set(raw["entries"].keys()) == {"alpha", "beta", "legacy", "corrupt"}
    assert raw["entries"]["alpha"]["cwd"] == "/work/a"
    assert raw["entries"]["alpha"]["redirect_to"] == "beta"
    assert raw["entries"]["legacy"]["cwd"] == ""
    assert raw["entries"]["corrupt"]["cwd"] == ""

    # Second call: served from the index, identical output.
    second = session_store.list_sessions_with_meta()
    assert second == expected


def test_warm_listing_uses_index_without_reading_session_files(
    isolated_session_store: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "s1.json").write_text(
        json.dumps({"version": 2, "session": "s1", "cwd": "/tmp/one"}),
        encoding="utf-8",
    )

    # Cold call populates the index.
    first = session_store.list_sessions_with_meta()
    assert index_file.exists()

    # Poison full-scan helper so a warm call MUST use the index.
    def _no_scan(_p: Path) -> dict[str, object]:
        raise AssertionError("warm listing must read from index, not scan session files")

    monkeypatch.setattr(session_store, "_scan_session_file", _no_scan)
    second = session_store.list_sessions_with_meta()
    assert second == first


def test_dir_mtime_change_detects_external_add_and_delete(
    isolated_session_store: tuple[Path, Path],
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)
    p1 = session_dir / "one.json"
    p1.write_text(json.dumps({"version": 2, "session": "one", "cwd": "/tmp/1"}), encoding="utf-8")

    assert [n for n, _, _ in session_store.list_sessions_with_meta()] == ["one"]
    old_mtime_ns = json.loads(index_file.read_text(encoding="utf-8"))["dir_mtime_ns"]

    # External file creation outside `save()` bumps dir mtime -> triggers rebuild.
    p2 = session_dir / "two.json"
    p2.write_text(json.dumps({"version": 2, "session": "two", "cwd": "/tmp/2"}), encoding="utf-8")
    metas_after_add = {n: c for n, c, _ in session_store.list_sessions_with_meta()}
    assert metas_after_add == {"one": "/tmp/1", "two": "/tmp/2"}
    new_mtime_ns = json.loads(index_file.read_text(encoding="utf-8"))["dir_mtime_ns"]
    assert new_mtime_ns == session_dir.stat().st_mtime_ns
    assert new_mtime_ns >= old_mtime_ns

    # External file deletion outside `clear()` bumps dir mtime -> triggers rebuild.
    p1.unlink()
    metas_after_del = {n: c for n, c, _ in session_store.list_sessions_with_meta()}
    assert metas_after_del == {"two": "/tmp/2"}


@pytest.mark.parametrize(
    "bad_content",
    [
        "{not valid json",
        "[]",
        json.dumps({"version": 999, "dir_mtime_ns": 1, "entries": {}}),
        json.dumps({"version": 1, "dir_mtime_ns": 1}),
        json.dumps({"version": 1, "entries": {}}),
        json.dumps({"version": 1, "dir_mtime_ns": 1, "entries": {"s": "not-a-dict"}}),
        json.dumps({"version": 1, "dir_mtime_ns": 1, "entries": {"s": {"cwd": 123, "mtime": 1.0}}}),
    ],
)
def test_corrupt_or_incompatible_index_falls_back_and_rebuilds(
    isolated_session_store: tuple[Path, Path],
    bad_content: str,
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "good.json").write_text(
        json.dumps({"version": 2, "session": "good", "cwd": "/tmp/good"}),
        encoding="utf-8",
    )
    index_file.write_text(bad_content, encoding="utf-8")

    metas = session_store.list_sessions_with_meta()
    assert [(n, c) for n, c, _ in metas] == [("good", "/tmp/good")]

    # Index has been cleanly overwritten with valid v1 content.
    rebuilt = json.loads(index_file.read_text(encoding="utf-8"))
    assert rebuilt["version"] == session_store.INDEX_VERSION
    assert rebuilt["entries"]["good"]["cwd"] == "/tmp/good"


def test_save_and_lifecycle_methods_keep_index_fresh_without_rescan(
    isolated_session_store: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)
    # Prevent `ensure_dirs()` inside `save()`/`load()` from touching anything outside tmp_path.
    monkeypatch.setattr(
        session_store, "ensure_dirs", lambda: session_dir.mkdir(parents=True, exist_ok=True)
    )

    # Build initial (empty) index.
    assert session_store.list_sessions_with_meta() == []
    assert index_file.exists()

    # `create` -> `begin_turn` -> `finish_turn` -> `set_redirect` all flow through `save()`.
    session_store.create("s-one")
    session_store.begin_turn("s-one", "hello")
    session_store.finish_turn("s-one", assistant="world")
    session_store.create("s-two")
    assert session_store.set_redirect("s-one", "s-two") is True

    # Poison `_scan_session_file`: index must already be fresh so no rebuild runs.
    def _no_scan(_p: Path) -> dict[str, object]:
        raise AssertionError("index should be up to date after save/redirect")

    monkeypatch.setattr(session_store, "_scan_session_file", _no_scan)

    metas = session_store.list_sessions_with_meta()
    names = [n for n, _, _ in metas]
    assert set(names) == {"s-one", "s-two"}

    raw = json.loads(index_file.read_text(encoding="utf-8"))
    assert raw["entries"]["s-one"]["redirect_to"] == "s-two"
    assert raw["entries"]["s-one"]["cwd"] != ""
    assert raw["entries"]["s-two"]["cwd"] == ""

    # `clear` also drops the entry from the index cleanly.
    session_store.clear("s-two")
    metas_after_clear = session_store.list_sessions_with_meta()
    assert [n for n, _, _ in metas_after_clear] == ["s-one"]


def test_save_succeeds_even_if_index_update_fails(
    isolated_session_store: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        session_store, "ensure_dirs", lambda: session_dir.mkdir(parents=True, exist_ok=True)
    )

    # Seed an existing index so `_update_index_entry` attempts a write.
    session_store.list_sessions_with_meta()
    assert index_file.exists()

    def _fail_write(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(session_store, "_write_index", _fail_write)

    # Session save must still succeed cleanly.
    data = session_store.SessionData(name="resilient", cwd="/tmp/resilient")
    session_store.save("resilient", data)
    assert session_store.load("resilient").cwd == "/tmp/resilient"

    # Next listing (with writes restored) recovers via rebuild.
    monkeypatch.undo()
    monkeypatch.setattr(session_store, "SESSION_DIR", session_dir)
    monkeypatch.setattr(session_store, "SESSION_INDEX_FILE", index_file)
    metas = session_store.list_sessions_with_meta()
    assert [(n, c) for n, c, _ in metas] == [("resilient", "/tmp/resilient")]


def test_list_sessions_with_meta_never_calls_ensure_dirs_even_when_missing(
    isolated_session_store: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_dir, index_file = isolated_session_store

    def _boom() -> None:
        raise AssertionError("list_sessions_with_meta must never call ensure_dirs")

    monkeypatch.setattr(session_store, "ensure_dirs", _boom)

    # Missing SESSION_DIR -> empty list, no ensure_dirs, no crash.
    assert not session_dir.exists()
    assert session_store.list_sessions_with_meta() == []
    assert not index_file.exists()

    # Populated SESSION_DIR -> rebuilds index without touching ensure_dirs.
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "readonly.json").write_text(
        json.dumps({"version": 2, "session": "readonly", "cwd": "/tmp/ro"}),
        encoding="utf-8",
    )
    assert [(n, c) for n, c, _ in session_store.list_sessions_with_meta()] == [
        ("readonly", "/tmp/ro")
    ]
    assert index_file.exists()


def test_default_index_path_lives_under_miniouto_home() -> None:
    assert SESSION_INDEX_FILE.name == "sessions-index.json"
    assert SESSION_INDEX_FILE.parent == SESSION_DIR.parent


def test_warm_index_lookup_is_much_faster_than_cold_scan(
    isolated_session_store: tuple[Path, Path],
) -> None:
    session_dir, index_file = isolated_session_store
    session_dir.mkdir(parents=True, exist_ok=True)

    # 10 large (~5 MB each) + 50 small session files (~50 MB total).
    big_blob = "x" * (5 * 1024 * 1024)
    for i in range(10):
        payload = {
            "version": 2,
            "session": f"big-{i}",
            "cwd": f"/work/big/{i}",
            "history": [{"role": "assistant", "content": big_blob}],
            "turns": [],
        }
        (session_dir / f"big-{i}.json").write_text(json.dumps(payload), encoding="utf-8")

    for i in range(50):
        payload = {
            "version": 2,
            "session": f"small-{i}",
            "cwd": f"/work/small/{i}",
            "history": [],
            "turns": [],
        }
        (session_dir / f"small-{i}.json").write_text(json.dumps(payload), encoding="utf-8")

    assert not index_file.exists()

    t0 = time.perf_counter()
    cold = session_store.list_sessions_with_meta()
    cold_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    warm = session_store.list_sessions_with_meta()
    warm_s = time.perf_counter() - t1

    assert len(cold) == 60
    assert warm == cold
    assert warm_s < cold_s
    assert warm_s < 0.1
