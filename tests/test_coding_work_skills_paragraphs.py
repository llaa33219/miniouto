"""coding-work: the Skills section is explicit paragraphs, one single-root token each.

The `{skills:DIR}` token returns a PURE list for exactly the directory it names —
no style bundle is added implicitly and no section header is injected (the
infrastructure's side of the contract, pinned in `test_prompt_tokens.py`). The
other half is this style body's: it must write the sections itself, as a
paragraph that carries the title and the description, with ONE token naming ONE
root inside it — and name its own bundle through `{miniouto-home}`, never a
hardcoded path, so the body follows `MINIOUTO_HOME` wherever it points.

Without these pins a body could quietly regress to the old comma-separated
token (whose catalog then merged roots and had to be split by injected
headers), and nothing in the suite would fail.
"""

from __future__ import annotations

import re

import pytest

from miniouto.core import runtime as rt
from miniouto.storage import paths as storage_paths
from miniouto.storage import skills as skill_store
from miniouto.storage.styles import parse_style

STYLE = "coding-work"
# One root per token, in this order: the bundle first, then project-local, then
# global — the precedence the "Skills — first check" section teaches.
PARAGRAPHS = (
    (
        "**Style skills — this style's bundle",
        "{skills:{miniouto-home}/skills/coding-work-skills/skills}",
    ),
    ("**Project skills — `./.agents/skills/`", "{skills:./.agents/skills}"),
    ("**Global skills — `~/.agents/skills/`", "{skills:~/.agents/skills}"),
)
BUNDLE_ROOT_SPELLING = "{miniouto-home}/skills/coding-work-skills/skills"
ROLES = (
    "file-picker",
    "code-searcher",
    "directory-lister",
    "researcher",
    "thinker",
    "editor",
    "reviewer",
    "validator",
)


def _bodies() -> list[tuple[str, str]]:
    path = storage_paths.BUNDLED_STYLE_DIR / f"{STYLE}.md"
    outo, specs = parse_style(path.read_text(encoding="utf-8"))
    return [("outo", outo), *[(spec.name, spec.prompt) for spec in specs]]


def _tokens(body: str) -> list[str]:
    """Every `{skills…}` token, including the nested `{miniouto-home}` form."""

    nested = re.findall(r"\{skills:\{miniouto-home\}[^{}\n]+\}", body)
    flat = re.findall(r"\{skills:[^{}\n]+\}", body.replace(BUNDLE_ROOT_SPELLING, ""))
    return nested + flat


def _without_agents_embed(expanded: str) -> str:
    """The expanded body minus its `{file:AGENTS.md}` embed.

    That block is the PROJECT's content, not this body's: the project's own
    AGENTS.md documents the token grammar in literal `{skills…}` prose, and the
    embed is stashed before the skills pass — so those literals are not tokens
    of this body and are rightly left unexpanded.
    """

    start, end = "# AGENTS.md (project instructions", "# End of AGENTS.md"
    if start not in expanded or end not in expanded:
        return expanded
    return expanded[: expanded.index(start)] + expanded[expanded.index(end) :]


def test_the_outo_body_and_every_role_carry_the_same_paragraphs() -> None:
    bodies = _bodies()

    assert [name for name, _ in bodies] == ["outo", *ROLES]
    for name, body in bodies:
        assert sorted(_tokens(body)) == sorted(token for _, token in PARAGRAPHS), name
        for heading, token in PARAGRAPHS:
            # the paragraph is title + description + its own token, in the body
            assert heading in body, (name, heading)
            assert token in body, (name, token)
            # ...and the heading comes BEFORE its token, so the model reads what
            # the list below it is before it reads the list
            assert body.index(heading) < body.index(token), (name, token)


@pytest.mark.parametrize("root_index", range(len(PARAGRAPHS)))
def test_each_paragraph_names_exactly_one_root(root_index: int) -> None:
    _, token = PARAGRAPHS[root_index]

    # the infra regex takes the argument verbatim up to the first `}`; the nested
    # home token is replaced before that pass, so resolve it the same way here
    arg = token[len("{skills:") : -1].replace("{miniouto-home}", str(storage_paths.ROOT))
    assert "," not in arg  # several roots in one token is the discouraged form
    # ONE root, resolved the way the pass resolves any path argument: relative
    # against the invocation directory, `~` expanded — never several roots
    roots = rt._resolve_skill_roots(arg)
    assert len(roots) == 1, (token, roots)
    assert roots[0].is_absolute(), (token, roots)


def test_no_body_uses_the_bare_or_comma_separated_token() -> None:
    for name, body in _bodies():
        assert not re.search(r"\{skills\}", body), name
        assert not re.search(r"\{skills:[^{}]*,[^{}]*\}", body), name


def test_the_bundle_is_named_through_miniouto_home_never_a_hardcoded_path() -> None:
    for name, body in _bodies():
        assert BUNDLE_ROOT_SPELLING in body, name
        rest = body.replace(BUNDLE_ROOT_SPELLING, "")
        for hardcoded in ("~/.miniouto/skills", "/home/", "coding-work-skills/skills"):
            assert hardcoded not in rest, (name, hardcoded)


def test_expansion_adds_no_section_header_the_body_did_not_write(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    # Given: a scratch home with a seeded `coding-work` bundle, and every other
    # root empty — so only the bundle and (maybe) the global root render
    home = tmp_path / "home"
    monkeypatch.setattr(storage_paths, "ROOT", home)
    monkeypatch.setattr(storage_paths, "STYLE_SKILLS_DIR", home / "skills")
    bundle = home / "skills" / "coding-work-skills" / "skills"
    (bundle / "probe-craft").mkdir(parents=True)
    (bundle / "probe-craft" / "SKILL.md").write_text(
        "---\nname: probe-craft\ndescription: the probe way\n---\nbody\n", encoding="utf-8"
    )
    # The seeded root of a style the PACKAGE defines is mirrored to that style's
    # bundle, so a scratch `coding-work-skills` root holding a skill the real
    # `coding-work` bundle lacks would be pruned by the `ensure_dirs()` that
    # `settings.load()` runs while the `{subagent_pm}` token resolves. Point the
    # package bundle at a scratch copy that defines `probe-craft`, which is what
    # this fixture has always meant: "the bundle ships exactly this one skill".
    pkg = tmp_path / "pkg-skills" / "coding-work" / "probe-craft"
    pkg.mkdir(parents=True)
    (pkg / "SKILL.md").write_text(
        "---\nname: probe-craft\ndescription: the probe way\n---\nbody\n", encoding="utf-8"
    )
    monkeypatch.setattr(storage_paths, "BUNDLED_SKILLS_DIR", tmp_path / "pkg-skills")
    monkeypatch.setattr(rt, "INVOCATION_CWD", tmp_path / "project")
    monkeypatch.setattr(skill_store, "SKILLS_DIR", tmp_path / "no-global")
    rt.clear_token_render_caches()

    # When: each body is expanded the way build_runtime does
    for name, body in _bodies():
        expanded = rt.expand_prompt_tokens(body, session="probe", style=STYLE)

        # Then: every paragraph heading is still the body's own bold line, the
        # bundle is listed under it from the SCRATCH home, and nothing is left
        for heading, _ in PARAGRAPHS:
            assert heading in expanded, (name, heading)
        assert f"at {bundle}/<name>/ containing" in expanded, name
        assert "- probe-craft: the probe way" in expanded, name
        assert "{miniouto-home}" not in expanded, name
        assert "{skills" not in _without_agents_embed(expanded), name
        # ...and the only header a skills token adds is the catalog's own
        assert "## Style skills" not in expanded, name
        assert "## Project skills" not in expanded, name
        assert "## Global skills" not in expanded, name
        assert "first, then" not in expanded, name
        # the bundle is listed ONCE: a token names one root, so nothing merges
        assert expanded.count("- probe-craft: the probe way") == 1, name
