"""`list_skills(None)` searches BOTH default roots, project-local first.

`get_skill(name)` searches a third kind of root too — the bundled per-style
roots under `STYLE_SKILLS_DIR` — and searches them FIRST, so a name the
`{skills}` catalog advertised is always showable by name.

Every test points the roots at tmp dirs — the real `~/.agents/skills/` and the
real `~/.miniouto/skills` are never read or written.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from miniouto.cli import skill as skill_mod
from miniouto.core import runtime as rt
from miniouto.storage import paths as storage_paths
from miniouto.storage import settings as settings_store
from miniouto.storage import skills as skill_store

runner = CliRunner()


def _skill(root: Path, name: str, description: str, *, hidden: bool = False) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    front = f"---\nname: {name}\ndescription: {description}\n"
    if hidden:
        front += "hidden: true\n"
    (directory / "SKILL.md").write_text(f"{front}---\n\nbody\n", encoding="utf-8")


@pytest.fixture
def roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    project.mkdir()
    local = project / "skills"
    global_root = tmp_path / "global-skills"
    global_root.mkdir()
    monkeypatch.setattr(skill_store, "SKILLS_DIR", global_root)
    monkeypatch.setattr(skill_store, "INVOCATION_CWD", project)
    # An EMPTY bundle dir: bundled roots are searched first, so the default
    # lookup tests must not see a bundle that happens to be seeded.
    monkeypatch.setattr(storage_paths, "STYLE_SKILLS_DIR", tmp_path / "bundles")
    return local, global_root


def test_the_default_roots_are_local_then_global() -> None:
    # Given: nothing configured
    # When: the default roots are resolved
    roots = skill_store.default_roots(Path("/srv/app"))

    # Then: the project's ./skills comes first, the global root second
    assert roots == [Path("/srv/app/skills"), skill_store.SKILLS_DIR]


def test_both_default_roots_are_listed_local_first(roots: tuple[Path, Path]) -> None:
    # Given: one skill in each default root
    local, global_root = roots
    _skill(local, "alpha", "the local one")
    _skill(global_root, "beta", "the global one")

    # When: the default listing is taken
    found = skill_store.list_skills()

    # Then: both, in root order
    assert [s.name for s in found] == ["alpha", "beta"]
    # ...and each carries the root it came from
    assert [s.directory for s in found] == [local, global_root]


def test_a_name_in_both_roots_is_listed_twice(roots: tuple[Path, Path]) -> None:
    # Given: the same skill name installed under both roots
    local, global_root = roots
    _skill(local, "shared", "the local copy")
    _skill(global_root, "shared", "the global copy")

    # When: the default listing is taken
    found = skill_store.list_skills()

    # Then: both copies are listed, each knowing its own root
    assert [(s.name, s.directory, s.description) for s in found] == [
        ("shared", local, "the local copy"),
        ("shared", global_root, "the global copy"),
    ]


def test_a_missing_local_root_leaves_the_global_listing_intact(
    roots: tuple[Path, Path],
) -> None:
    # Given: no ./skills in the project, one skill in the global root
    local, global_root = roots
    _skill(global_root, "beta", "the global one")

    # When: the default listing is taken
    found = skill_store.list_skills()

    # Then: only the global skill, and no error for the absent local root
    assert [s.name for s in found] == ["beta"]
    assert not local.exists()


def test_names_sort_within_a_root(roots: tuple[Path, Path]) -> None:
    # Given: two skills in one root, added in reverse alphabetical order
    local, _ = roots
    _skill(local, "zulu", "from local")
    _skill(local, "alpha", "from local")

    # When: the default listing is taken
    found = skill_store.list_skills()

    # Then: name order within the root
    assert [s.name for s in found] == ["alpha", "zulu"]


def test_hidden_skills_are_excluded_from_every_root(roots: tuple[Path, Path]) -> None:
    # Given: a visible and a hidden skill in each root
    local, global_root = roots
    _skill(local, "local-visible", "shown")
    _skill(local, "local-hidden", "not shown", hidden=True)
    _skill(global_root, "global-visible", "shown")
    _skill(global_root, "global-hidden", "not shown", hidden=True)

    # When: the default listing is taken
    found = skill_store.list_skills()

    # Then: only the visible ones
    assert [s.name for s in found] == ["local-visible", "global-visible"]


def test_an_explicit_root_is_read_alone(roots: tuple[Path, Path]) -> None:
    # Given: skills in both default roots plus an unrelated one
    local, global_root = roots
    _skill(local, "alpha", "the local one")
    _skill(global_root, "beta", "the global one")
    other = local.parent / "other"
    _skill(other, "solo", "the other one")

    # When: that unrelated root is named explicitly
    found = skill_store.list_skills(other)

    # Then: only its own skills come back
    assert [(s.name, s.directory) for s in found] == [("solo", other)]


def test_get_skill_prefers_the_local_copy(roots: tuple[Path, Path]) -> None:
    # Given: one name installed under both roots
    local, global_root = roots
    _skill(local, "shared", "the local copy")
    _skill(global_root, "shared", "the global copy")

    # When: the skill is fetched by name
    skill = skill_store.get_skill("shared")

    # Then: the local one wins, and says where it lives
    assert skill is not None
    assert (skill.description, skill.directory) == ("the local copy", local)


def test_get_skill_falls_back_to_the_global_root(roots: tuple[Path, Path]) -> None:
    # Given: a skill only in the global root
    _, global_root = roots
    _skill(global_root, "beta", "the global one")

    # When: the skill is fetched by name
    skill = skill_store.get_skill("beta")

    # Then: it is found globally
    assert skill is not None
    assert skill.directory == global_root


# ── get_skill: the bundled per-style roots ───────────────────────────────────


def _bundle(root: Path, style: str, name: str, description: str) -> Path:
    """Seed `name` into `<root>/<style>-skills/skills/`; return that skills root."""

    skills_root = root / f"{style}-skills" / "skills"
    _skill(skills_root, name, description)
    return skills_root


def test_get_skill_finds_a_bundled_skill_by_name(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path], tmp_path: Path
) -> None:
    # Given: a skill that lives ONLY in a style bundle
    bundle = _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "probe-method", "the probe way")

    # When: it is fetched by name, with no style hint
    skill = skill_store.get_skill("probe-method")

    # Then: it is found, carrying the bundled root it lives in
    assert skill is not None
    assert (skill.description, skill.directory) == ("the probe way", bundle)


def test_a_bundled_copy_outranks_the_project_and_global_ones(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: one name installed in all three kinds of root
    local, global_root = roots
    bundle = _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "shared", "the style copy")
    _skill(local, "shared", "the local copy")
    _skill(global_root, "shared", "the global copy")

    # When: the skill is fetched by name
    skill = skill_store.get_skill("shared")

    # Then: the bundled copy wins — a NAME lookup searches bundle → project
    # → global, independently of what any `{skills}` catalog lists
    assert skill is not None
    assert (skill.description, skill.directory) == ("the style copy", bundle)


def test_get_skill_still_falls_back_to_project_then_global(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: a bundle WITHOUT the name, and the name in both default roots
    local, global_root = roots
    _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "unrelated", "not the one")
    _skill(local, "shared", "the local copy")
    _skill(global_root, "shared", "the global copy")

    # When: the skill is fetched by name
    skill = skill_store.get_skill("shared")

    # Then: the bundle miss costs nothing — project still beats global
    assert skill is not None
    assert (skill.description, skill.directory) == ("the local copy", local)


def test_the_named_styles_bundle_is_searched_before_the_other_bundles(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: the same name in two styles' bundles, `aaa` sorting before `zzz`
    base = storage_paths.STYLE_SKILLS_DIR
    first = _bundle(base, "aaa", "shared", "the aaa copy")
    second = _bundle(base, "zzz", "shared", "the zzz copy")

    # When: fetched with no style hint, then with the `zzz` style named
    unnamed = skill_store.get_skill("shared")
    named = skill_store.get_skill("shared", style="zzz")

    # Then: without a hint the bundles are walked in name order; with one, the
    # named style's bundle leads
    assert unnamed is not None and unnamed.directory == first
    assert named is not None and named.directory == second


def test_a_style_with_no_bundle_still_finds_the_name_in_another_bundle(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: `probe` has no bundle at all; `other` ships the name
    other = _bundle(storage_paths.STYLE_SKILLS_DIR, "other", "shared", "the other copy")

    # When: fetched with the bundle-less style named
    skill = skill_store.get_skill("shared", style="probe")

    # Then: the remaining bundles are still searched, so the name is found
    assert skill is not None and skill.directory == other


def test_bundled_roots_follow_style_skills_dir(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path], tmp_path: Path
) -> None:
    # Given: a bundle under one home
    first = _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "probe-method", "v1")

    # When: MINIOUTO_HOME moves and the bundle is seeded under the new root
    moved = tmp_path / "moved-home" / "skills"
    second = _bundle(moved, "probe", "probe-method", "v2")
    monkeypatch.setattr(storage_paths, "STYLE_SKILLS_DIR", moved)

    # Then: both the root listing and get_skill follow the module attribute
    assert skill_store.bundled_roots() == [second]
    assert skill_store.bundled_roots(style="probe") == [second]
    skill = skill_store.get_skill("probe-method")
    assert skill is not None
    assert (skill.description, skill.directory) == ("v2", second)
    assert str(first) not in str(skill.directory)


def test_bundled_roots_are_empty_without_a_bundles_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Given: no STYLE_SKILLS_DIR on disk at all
    monkeypatch.setattr(storage_paths, "STYLE_SKILLS_DIR", tmp_path / "nope")

    # When: the bundled roots are listed
    # Then: nothing — and a style hint does not change that
    assert skill_store.bundled_roots() == []
    assert skill_store.bundled_roots(style="probe") == []


def test_bundled_roots_skip_entries_that_are_not_style_bundles(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Given: a stray file, a dir without the `-skills` suffix, and a
    # `<style>-skills` dir with no `skills/` child
    base = tmp_path / "bundles"
    monkeypatch.setattr(storage_paths, "STYLE_SKILLS_DIR", base)
    base.mkdir(parents=True)
    (base / "README.md").write_text("not a bundle\n", encoding="utf-8")
    (base / "misc").mkdir()
    (base / "hollow-skills").mkdir()
    real = _bundle(base, "probe", "x", "the real one")

    # When: the bundled roots are listed
    # Then: only the well-formed bundle root comes back
    assert skill_store.bundled_roots() == [real]


def test_list_skills_does_not_include_the_bundles(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: one skill in a bundle and one in the project root
    local, _ = roots
    _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "probe-method", "the probe way")
    _skill(local, "alpha", "the local one")

    # When: the default listing is taken (what `skill list` prints)
    # Then: only the default roots — the bundles are reachable by NAME
    # (`get_skill` / `skill show`), not listed alongside the project's skills
    assert [s.name for s in skill_store.list_skills()] == ["alpha"]


def test_the_skills_token_does_not_add_a_bundle_even_for_its_own_style(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: a `probe` bundle, plus a project skill — and the active style IS
    # `probe`, so an implicit bundle would have every excuse to appear
    local, _ = roots
    bundle = _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "probe-method", "the probe way")
    _skill(local, "alpha", "the local one")
    monkeypatch.setattr(skill_store, "current_style_name", lambda: "probe")
    # The token resolves its default roots against the RUNTIME's cwd module
    # attribute, not the store's, so it is pointed at the project dir too
    monkeypatch.setattr(rt, "INVOCATION_CWD", local.parent)
    rt.clear_token_render_caches()

    # When: the bare token is expanded under that style
    expanded = rt.expand_prompt_tokens("{skills}", session="s", style="probe")

    # Then: only the default roots are listed — the bundle is reachable by
    # NAME, never by an implicit `{skills}` inclusion
    assert [line for line in expanded.splitlines() if line.startswith("- ")] == [
        "- alpha: the local one"
    ]
    assert "probe-method" not in expanded
    # ...while the name lookup still finds the bundle: a separate feature
    skill = skill_store.get_skill("probe-method", style="probe")
    assert skill is not None and skill.directory == bundle


# ── `skill show`: the CLI over get_skill ─────────────────────────────────────


def test_skill_show_prints_a_bundled_skill(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: a skill that lives ONLY in the active style's bundle, with the
    # extra frontmatter `show` prints when present
    bundle = storage_paths.STYLE_SKILLS_DIR / "probe-skills" / "skills"
    directory = bundle / "probe-method"
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(
        "---\nname: probe-method\ndescription: the probe way\n"
        "license: MIT\nallowed-tools: Bash\n---\n\nTHE PROBE BODY\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(skill_store, "current_style_name", lambda: "probe")

    # When: it is shown by name
    result = runner.invoke(skill_mod.app, ["show", "probe-method"])

    # Then: it is found — name, description, its real location, the optional
    # fields, and the body — with exit 0
    assert result.exit_code == 0, result.output
    assert "Name: probe-method" in result.output
    assert "Description: the probe way" in result.output
    assert f"Location: {bundle}/probe-method/" in result.output
    assert "License: MIT" in result.output
    assert "Allowed Tools: Bash" in result.output
    assert "THE PROBE BODY" in result.output


def test_skill_show_prefers_the_active_styles_bundle_over_the_project_copy(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: the name in the active style's bundle AND in the project root
    local, _ = roots
    _skill(local, "shared", "the local copy")
    bundle = _bundle(storage_paths.STYLE_SKILLS_DIR, "probe", "shared", "the style copy")
    monkeypatch.setattr(skill_store, "current_style_name", lambda: "probe")

    # When: shown by name
    result = runner.invoke(skill_mod.app, ["show", "shared"])

    # Then: the bundled copy is the one printed — the name lookup's own
    # precedence (bundle > project > global), independent of the catalog
    assert result.exit_code == 0, result.output
    assert "Description: the style copy" in result.output
    assert f"Location: {bundle}/shared/" in result.output
    assert "the local copy" not in result.output


def test_skill_show_still_finds_a_project_skill_with_no_bundle(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: a project skill and an empty bundle dir
    local, _ = roots
    _skill(local, "alpha", "the local one")

    # When: shown by name
    result = runner.invoke(skill_mod.app, ["show", "alpha"])

    # Then: the default lookup is untouched
    assert result.exit_code == 0, result.output
    assert f"Location: {local}/alpha/" in result.output


def test_skill_show_reports_a_name_nowhere_as_not_found(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, Path]
) -> None:
    # Given: no skill of that name in any root, bundled or default
    # When: shown by name
    result = runner.invoke(skill_mod.app, ["show", "no-such-skill"])

    # Then: the not-found path is unchanged — exit 1 naming the skill
    assert result.exit_code == 1
    assert "no-such-skill" in result.output
    assert "not found" in result.output


def test_current_style_name_reads_the_configured_style() -> None:
    # Given: the settings file under the test home, saved for restoration
    saved = settings_store.load()
    try:
        # When: a style is configured
        settings_store.save(settings_store.Settings(style="probe"))

        # Then: the helper reports it — this is what `skill show` hands to
        # `get_skill` so the ACTIVE style's bundle is searched first
        assert skill_store.current_style_name() == "probe"
    finally:
        settings_store.save(saved)
