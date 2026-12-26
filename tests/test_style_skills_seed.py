"""Bundled per-style skill seeding in `storage/paths.ensure_dirs`.

Layout under test: ``BUNDLED_SKILLS_DIR/<style>/<skill>/...`` in the package is
seeded to ``STYLE_SKILLS_DIR/<style>-skills/skills/<skill>/...`` — the root a
style body names explicitly as ``{skills:{miniouto-home}/skills/<style>-skills/skills}``
(``{miniouto-home}`` expands to ``str(storage_paths.ROOT)`` at call time; nothing
adds the root to a ``{skills…}`` token implicitly).

Every test runs in a private ``MINIOUTO_HOME`` (`storage.paths` derives its
directories at import time, so a scratch home is pushed into each constant —
the module attributes are what `ensure_dirs()` reads) and against a FAKE
bundle: ``BUNDLED_SKILLS_DIR`` is monkeypatched to a tmp dir, so neither the
real ``~/.miniouto`` nor the real bundled skills are ever read or written.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from miniouto.storage import paths, toml_io
from miniouto.storage import skills as skill_store

_PINNED_NS = 1_000_000_000_000_000_000  # 2001-09-09: long before any test run


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path``, creating parent directories as needed."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _skill_md(name: str, description: str, body: str = "Do the thing.") -> str:
    """A valid SKILL.md: the required `name`/`description` frontmatter plus a body."""

    return f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n"


def _seeded(home: Path, style: str, skill: str) -> Path:
    """Where ``skill`` of ``style`` lands: ``<home>/skills/<style>-skills/skills/<skill>``."""

    return home / "skills" / f"{style}-skills" / "skills" / skill


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A private ``MINIOUTO_HOME`` per test, bound into every path holder.

    `storage.paths` derives its directories from `ROOT` at import time, so a
    scratch home has to be pushed into each constant — the module attributes
    are what `ensure_dirs()` reads.
    """

    home = tmp_path / "home"
    for name, value in (
        ("ROOT", home),
        ("SETTINGS_FILE", home / "settings.toml"),
        ("STYLE_DIR", home / "style"),
        ("SESSION_DIR", home / "sessions"),
        ("SUBAGENT_RESULTS_DIR", home / "subagent-results"),
        ("LOG_DIR", home / "logs"),
        ("INBOX_DIR", home / "inbox"),
        ("SPAWN_LOG_DIR", home / "spawn-logs"),
        ("COMPUTER_SCREENS_DIR", home / "computer-screens"),
        ("SESSION_CONFIG_DIR", home / "session-config"),
        ("STYLE_SKILLS_DIR", home / "skills"),
    ):
        monkeypatch.setattr(paths, name, value)
    return home


@pytest.fixture
def bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tmp dir standing in for the package's bundled skills directory."""

    bundled = tmp_path / "bundle" / "skills"
    monkeypatch.setattr(paths, "BUNDLED_SKILLS_DIR", bundled)
    return bundled


def test_a_missing_bundled_skills_dir_is_a_silent_no_op(home: Path, bundle: Path) -> None:
    # Given: the package ships no bundled skills directory
    assert not bundle.exists()

    # When: the skeleton is ensured
    paths.ensure_dirs()

    # Then: nothing skill-related is seeded — not even the skills root — and the
    # bundled styles are seeded exactly as before
    assert not (home / "skills").exists()
    assert _read(home / "style" / "coding.md") == _read(paths.BUNDLED_STYLE_DIR / "coding.md")


def test_seeds_each_bundled_skill_under_its_style_root(home: Path, bundle: Path) -> None:
    # Given: two styles with a skill each, plus a stray file in the bundle root
    research = _skill_md("web-research", "Multi-engine web research.")
    computer = _skill_md("computer-guidance", "Driving the Computer tool.")
    _write(bundle / "coding-work" / "web-research" / "SKILL.md", research)
    _write(bundle / "default" / "computer-guidance" / "SKILL.md", computer)
    _write(bundle / "README.md", "not a style directory")

    # When: the skeleton is ensured
    paths.ensure_dirs()

    # Then: each skill lands at skills/<style>-skills/skills/<skill>/SKILL.md, verbatim
    assert _read(_seeded(home, "coding-work", "web-research") / "SKILL.md") == research
    assert _read(_seeded(home, "default", "computer-guidance") / "SKILL.md") == computer
    assert sorted(p.name for p in (home / "skills").iterdir()) == [
        "coding-work-skills",
        "default-skills",
    ]

    # And: the seeded root is a well-formed `{skills:...}` root — the catalog sees the skill
    root = home / "skills" / "coding-work-skills" / "skills"
    assert [(s.name, s.description) for s in skill_store.list_skills(root)] == [
        ("web-research", "Multi-engine web research.")
    ]


def test_unchanged_content_is_not_rewritten(home: Path, bundle: Path) -> None:
    # Given: a skill seeded once, its mtime pinned to a long-past instant
    _write(bundle / "coding" / "web-research" / "SKILL.md", _skill_md("web-research", "v1"))
    paths.ensure_dirs()
    target = _seeded(home, "coding", "web-research") / "SKILL.md"
    os.utime(target, ns=(_PINNED_NS, _PINNED_NS))

    # When: the skeleton is ensured again with the bundle unchanged
    paths.ensure_dirs()

    # Then: the seed was not rewritten — its mtime is still the pinned instant
    assert target.stat().st_mtime_ns == _PINNED_NS


def test_bundled_roots_mirror_the_bundle_and_other_roots_survive(home: Path, bundle: Path) -> None:
    # Given: a bundled skill already seeded, plus additions: a skill and a stray
    # file under the bundled root, a file inside the bundled skill, and a whole
    # skill root the bundle does not define
    _write(bundle / "coding-work" / "web-research" / "SKILL.md", _skill_md("web-research", "w"))
    paths.ensure_dirs()
    own = _seeded(home, "coding-work", "my-own-skill") / "SKILL.md"
    _write(own, _skill_md("my-own-skill", "The user's own skill."))
    note = _seeded(home, "coding-work", "web-research") / "notes.md"
    _write(note, "user notes")
    own_root = home / "skills" / "my-style-skills" / "skills" / "x" / "SKILL.md"
    _write(own_root, _skill_md("x", "A skill under a root the bundle does not know."))
    seeded_root = own.parent.parent

    # When: the skeleton is ensured again
    paths.ensure_dirs()

    # Then: additions under the bundled root are removed and its directory stays,
    # while the root the bundle does not define survives verbatim
    assert not own.parent.exists()
    assert not note.exists()
    assert seeded_root.is_dir()
    assert sorted(p.name for p in seeded_root.iterdir()) == ["web-research"]
    assert _read(own_root) == _skill_md("x", "A skill under a root the bundle does not know.")


def test_a_skill_deleted_from_the_bundle_is_removed_from_the_seed(home: Path, bundle: Path) -> None:
    # Given: two skills seeded from the bundle, one later deleted from the bundle
    _write(bundle / "coding-work" / "web-research" / "SKILL.md", _skill_md("web-research", "w"))
    retired = bundle / "coding-work" / "deep-research"
    _write(retired / "SKILL.md", _skill_md("deep-research", "d"))
    _write(retired / "reference" / "notes.md", "notes")
    paths.ensure_dirs()
    assert _seeded(home, "coding-work", "deep-research").is_dir()
    shutil.rmtree(retired)

    # When: the skeleton is ensured again
    paths.ensure_dirs()

    # Then: the deleted skill is gone from the seed, which still holds the kept one
    assert not _seeded(home, "coding-work", "deep-research").exists()
    assert _read(_seeded(home, "coding-work", "web-research") / "SKILL.md") == _skill_md(
        "web-research", "w"
    )


def test_a_changed_bundle_overwrites_the_seed(home: Path, bundle: Path) -> None:
    # Given: a skill seeded from the bundle, then edited locally AND updated in the bundle
    src = bundle / "coding-work" / "web-research" / "SKILL.md"
    _write(src, _skill_md("web-research", "Old description."))
    paths.ensure_dirs()
    target = _seeded(home, "coding-work", "web-research") / "SKILL.md"
    _write(target, _skill_md("web-research", "Locally edited description."))
    updated = _skill_md("web-research", "New description.", "Updated detail.")
    _write(src, updated)

    # When: the skeleton is ensured again
    paths.ensure_dirs()

    # Then: the seed matches the new bundle content (bundled names are force-refreshed,
    # exactly like bundled styles — a local edit of a bundled skill does not survive)
    assert _read(target) == updated


def test_supporting_files_are_seeded_and_refreshed_too(home: Path, bundle: Path) -> None:
    # Given: a bundled skill whose SKILL.md points at supporting files, one nested deeply
    skill = bundle / "coding-work" / "web-research"
    _write(skill / "SKILL.md", _skill_md("web-research", "Web research.", "See reference/."))
    _write(skill / "reference" / "engines.md", "# Engines\n")
    _write(skill / "reference" / "notes" / "depth.md", "deep")

    # When: the skeleton is ensured
    paths.ensure_dirs()

    # Then: every bundled file is seeded at the same relative path, nothing else
    seeded = _seeded(home, "coding-work", "web-research")
    assert _read(seeded / "reference" / "engines.md") == "# Engines\n"
    assert _read(seeded / "reference" / "notes" / "depth.md") == "deep"
    assert sorted(p.relative_to(seeded) for p in seeded.rglob("*") if p.is_file()) == [
        Path("SKILL.md"),
        Path("reference/engines.md"),
        Path("reference/notes/depth.md"),
    ]

    # And: a changed supporting file is refreshed while an unchanged one is left alone
    os.utime(seeded / "SKILL.md", ns=(_PINNED_NS, _PINNED_NS))
    _write(skill / "reference" / "engines.md", "# Engines\n- updated\n")
    paths.ensure_dirs()
    assert _read(seeded / "reference" / "engines.md") == "# Engines\n- updated\n"
    assert (seeded / "SKILL.md").stat().st_mtime_ns == _PINNED_NS


def test_ensure_dirs_still_seeds_styles_and_the_skeleton(home: Path, bundle: Path) -> None:
    # Given: a bundled skill, and the package's own bundled styles
    _write(bundle / "coding-work" / "web-research" / "SKILL.md", _skill_md("web-research", "w"))
    bundled_styles = {p.name: _read(p) for p in paths.BUNDLED_STYLE_DIR.glob("*.md")}

    # When: the skeleton is ensured
    paths.ensure_dirs()

    # Then: every bundled style is seeded verbatim, the skeleton directories exist,
    # and the skill was seeded in the same call
    assert {p.name: _read(p) for p in (home / "style").iterdir()} == bundled_styles
    for directory in (
        paths.STYLE_DIR,
        paths.SESSION_DIR,
        paths.SUBAGENT_RESULTS_DIR,
        paths.LOG_DIR,
        paths.INBOX_DIR,
        paths.SPAWN_LOG_DIR,
        paths.COMPUTER_SCREENS_DIR,
        paths.SESSION_CONFIG_DIR,
    ):
        assert directory.is_dir()
    assert _read(_seeded(home, "coding-work", "web-research") / "SKILL.md") == _skill_md(
        "web-research", "w"
    )


def test_ensure_dirs_still_removes_renamed_style_seeds(home: Path, bundle: Path) -> None:
    # Given: a byte-identical stale `pro.md` seed, and settings.style still saying "pro"
    stale = _read(paths.BUNDLED_STYLE_DIR / "coding-pro.md")
    _write(home / "style" / "pro.md", stale)
    toml_io.save(paths.SETTINGS_FILE, {"style": "pro"})

    # When: the skeleton is ensured
    paths.ensure_dirs()

    # Then: the stale seed is gone and the active style was repointed to the new name
    assert not (home / "style" / "pro.md").exists()
    assert toml_io.load(paths.SETTINGS_FILE)["style"] == "coding-pro"


def test_a_failed_seed_does_not_break_ensure_dirs(home: Path, bundle: Path) -> None:
    # Given: one style's seed root is blocked by a regular file standing where a
    # directory must go, another style seeds fine, and a stale style seed is waiting
    _write(bundle / "coding-work" / "web-research" / "SKILL.md", _skill_md("web-research", "a"))
    _write(bundle / "coding" / "web-research" / "SKILL.md", _skill_md("web-research", "b"))
    blocked = home / "skills" / "coding-work-skills"
    _write(blocked, "not a directory")
    _write(home / "style" / "pro.md", _read(paths.BUNDLED_STYLE_DIR / "coding-pro.md"))

    # When: the skeleton is ensured
    paths.ensure_dirs()

    # Then: the blocked style is skipped, the other is seeded, and the rest of
    # ensure_dirs still ran to completion (styles seeded, the stale seed removed)
    assert _read(blocked) == "not a directory"
    assert _read(_seeded(home, "coding", "web-research") / "SKILL.md") == _skill_md(
        "web-research", "b"
    )
    assert (home / "style" / "coding-pro.md").is_file()
    assert not (home / "style" / "pro.md").exists()
