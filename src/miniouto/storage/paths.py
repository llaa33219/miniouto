"""Filesystem layout and paths for miniouto state."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(os.environ.get("MINIOUTO_HOME") or Path.home() / ".miniouto").expanduser()
PROVIDERS_FILE = ROOT / "providers.toml"
SETTINGS_FILE = ROOT / "settings.toml"
STYLE_DIR = ROOT / "style"
STYLE_REPOS_FILE = ROOT / "style_repos.toml"
SESSION_DIR = ROOT / "sessions"
# Derived metadata index for fast session listing (`storage/sessions.py`);
# session JSON files remain the source of truth and the index is rebuildable.
SESSION_INDEX_FILE = ROOT / "sessions-index.json"
# Result files written by a finished `miniouto chat --bg` run; the completion
# alarm message handed to the model points here.
SUBAGENT_RESULTS_DIR = ROOT / "subagent-results"
LOG_DIR = ROOT / "logs"
# Cross-process message inbox (core/inbox.py): one directory per session,
# one atomically-renamed JSON file per pending message.
INBOX_DIR = ROOT / "inbox"
# One log file per detached `chat` child process.
SPAWN_LOG_DIR = ROOT / "spawn-logs"
# Screenshots the Computer tool saves for a spawned process to read.
COMPUTER_SCREENS_DIR = ROOT / "computer-screens"
# One TOML file per session pinning that session's provider/model/reasoning
# (storage/session_config.py), so processes with different settings do not
# redirect each other.
SESSION_CONFIG_DIR = ROOT / "session-config"
# Bundled per-style skill roots seeded as `<style>-skills/skills/<skill>/`.
STYLE_SKILLS_DIR = ROOT / "skills"
BUNDLED_STYLE_DIR = Path(__file__).parent.parent / "default_style"
BUNDLED_SKILLS_DIR = BUNDLED_STYLE_DIR / "skills"

# Bundled styles renamed at 0.8.1: the old seeded copy under ~/.miniouto/style/
# is removed only while it still matches the renamed bundle byte-for-byte (a
# user-customized file survives as a regular user style), and settings.style
# is repointed to the new name so the active style survives the rename.
_RENAMED_BUNDLED_STYLES: dict[str, str] = {
    "pro": "coding-pro",
    "ultra": "coding-ultra",
}


def ensure_dirs() -> None:
    """Create the on-disk skeleton if missing, and refresh bundled defaults.

    Bundled styles and per-style skills mirror the bundle: installed files
    matching a bundled asset are overwritten with the current bundled content
    (only written when the content actually differs, to avoid needless disk
    churn), and stale skills or extra files inside a bundled style's skill root
    are removed. User-created styles and skill roots the bundle does not define
    are left untouched. To keep a skill of your own, put it under the project's
    ``./skills/`` or the global ``~/.agents/skills/``, outside ``~/.miniouto/``.
    """

    for p in (
        ROOT,
        STYLE_DIR,
        SESSION_DIR,
        SUBAGENT_RESULTS_DIR,
        LOG_DIR,
        INBOX_DIR,
        SPAWN_LOG_DIR,
        COMPUTER_SCREENS_DIR,
        SESSION_CONFIG_DIR,
    ):
        p.mkdir(parents=True, exist_ok=True)

    if BUNDLED_STYLE_DIR.is_dir():
        for src in BUNDLED_STYLE_DIR.glob("*.md"):
            target = STYLE_DIR / src.name
            bundled_text = src.read_text(encoding="utf-8")
            if not target.exists() or target.read_text(encoding="utf-8") != bundled_text:
                target.write_text(bundled_text, encoding="utf-8")

    _seed_bundled_skills()
    _remove_renamed_seeds()


def _seed_bundled_skills() -> None:
    """Mirror bundled per-style skills into ``STYLE_SKILLS_DIR``.

    Maps ``BUNDLED_SKILLS_DIR/<style>/<skill>/...`` to
    ``STYLE_SKILLS_DIR/<style>-skills/skills/<skill>/...``. For a style defined
    by ``BUNDLED_SKILLS_DIR``, the seeded ``skills/`` root mirrors the bundle:
    files are written only when absent or when their bytes differ, and stale
    skills or extra files under it are removed. A skill root the bundle does
    not define is left untouched. Best-effort: missing bundles or OS errors
    (e.g. read-only storage) are ignored so ``ensure_dirs()`` stays resilient.
    """

    try:
        if not BUNDLED_SKILLS_DIR.is_dir():
            return
        style_dirs = sorted(p for p in BUNDLED_SKILLS_DIR.iterdir() if p.is_dir())
    except OSError:
        return

    for style_dir in style_dirs:
        dest_skills_root = STYLE_SKILLS_DIR / f"{style_dir.name}-skills" / "skills"
        try:
            skill_dirs = sorted(p for p in style_dir.iterdir() if p.is_dir())
            if dest_skills_root.is_dir() and not dest_skills_root.is_symlink():
                bundled_names = {p.name for p in skill_dirs}
                for entry in sorted(dest_skills_root.iterdir()):
                    if entry.name not in bundled_names:
                        _remove_entry(entry)
        except OSError:
            continue
        for skill_dir in skill_dirs:
            _sync_skill_dir(skill_dir, dest_skills_root / skill_dir.name)


def _remove_entry(path: Path) -> None:
    """Remove a stale entry without following symlinks; ignore OS errors."""

    try:
        if path.is_symlink() or not path.is_dir():
            path.unlink()
        else:
            shutil.rmtree(path)
    except OSError:
        pass


def _sync_skill_dir(src_dir: Path, dest_dir: Path) -> None:
    """Mirror all files under ``src_dir`` into ``dest_dir``, removing extras."""

    try:
        src_files = sorted(p for p in src_dir.rglob("*") if p.is_file())
    except OSError:
        return

    expected: set[Path] = set()
    for src_file in src_files:
        rel = src_file.relative_to(src_dir)
        expected.add(rel)
        target = dest_dir / rel
        try:
            bundled_bytes = src_file.read_bytes()
            if target.is_file() and target.read_bytes() == bundled_bytes:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bundled_bytes)
        except OSError:
            continue

    try:
        entries = sorted(
            dest_dir.rglob("*"), key=lambda p: len(p.parts), reverse=True
        )
    except OSError:
        return
    for entry in entries:
        rel = entry.relative_to(dest_dir)
        try:
            if entry.is_symlink() or not entry.is_dir():
                if rel not in expected:
                    entry.unlink()
            else:
                entry.rmdir()  # removes only empty directories left behind
        except OSError:
            continue


def _remove_renamed_seeds() -> None:
    for old, new in _RENAMED_BUNDLED_STYLES.items():
        old_path = STYLE_DIR / f"{old}.md"
        new_src = BUNDLED_STYLE_DIR / f"{new}.md"
        if not old_path.exists() or not new_src.is_file():
            continue
        if old_path.read_text(encoding="utf-8") != new_src.read_text(encoding="utf-8"):
            continue  # user-customized copy — keep it as a user style
        old_path.unlink()
        _repoint_settings_style(old, new)


def _repoint_settings_style(old: str, new: str) -> None:
    # Function-local import: settings.py imports this module, so a module-level
    # import would be circular.
    from . import toml_io

    raw = toml_io.load(SETTINGS_FILE)
    if raw.get("style") == old:
        raw["style"] = new
        toml_io.save(SETTINGS_FILE, raw)

