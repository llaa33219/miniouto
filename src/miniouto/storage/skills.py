"""Skill discovery and loading from the two default roots.

Defaults are **project-local first, then global**: `./skills/` relative to the
directory miniouto was invoked from, then `~/.agents/skills/` (the Anthropic
convention). Every default lookup searches both, in that order; a named root
looks at that root alone.

Bundled per-style skills (`STYLE_SKILLS_DIR/<style>-skills/skills`) are a third
kind of root. They are NOT part of the default roots: `list_skills()` stays
project+global, while `get_skill()` searches them first so a name the catalog
advertised can always be shown by name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..paths_runtime import INVOCATION_CWD
from . import paths as storage_paths
from . import settings as settings_store

SKILLS_DIR = Path.home() / ".agents" / "skills"
LOCAL_SKILLS_DIRNAME = "skills"


def default_roots(cwd: Path | None = None) -> list[Path]:
    """The default skill roots, local first: `./skills/` then `~/.agents/skills/`."""

    base = Path(cwd) if cwd is not None else INVOCATION_CWD
    return [base / LOCAL_SKILLS_DIRNAME, SKILLS_DIR]


def bundled_roots(style: str | None = None) -> list[Path]:
    """Bundled per-style skill roots under `STYLE_SKILLS_DIR`.

    When `style` is given, that style's `<style>-skills/skills` root comes first,
    followed by the remaining bundled style roots in alphabetical order.
    """

    base = storage_paths.STYLE_SKILLS_DIR
    if not base.is_dir():
        return []
    try:
        entries = sorted(base.iterdir())
    except OSError:
        return []
    roots: list[Path] = []
    preferred: Path | None = None
    if style:
        candidate = base / f"{style}-skills" / "skills"
        if candidate.is_dir():
            preferred = candidate
            roots.append(candidate)
    for entry in entries:
        if not entry.is_dir() or not entry.name.endswith("-skills"):
            continue
        skills_dir = entry / "skills"
        if not skills_dir.is_dir():
            continue
        if preferred is not None and skills_dir == preferred:
            continue
        roots.append(skills_dir)
    return roots


@dataclass
class Skill:
    name: str
    description: str
    content: str
    license: str | None = None
    allowed_tools: str | None = None
    hidden: bool = False
    directory: Path = SKILLS_DIR


def list_skills(directory: Path | None = None) -> list[Skill]:
    """Discover skills, in root order.

    `None` means the default roots — `./skills/` of the invocation directory
    first, then `~/.agents/skills/` — so a name installed in both lists twice,
    each `Skill` carrying the root it came from. An explicit `directory` reads
    that root alone. A missing or unreadable root contributes nothing rather
    than raising: the `{skills:...}` style token accepts user-supplied roots,
    and one bogus path must not fail the turn that expanded it.
    """

    roots = default_roots() if directory is None else [Path(directory)]
    found: list[Skill] = []
    for root in roots:
        found.extend(_skills_in(root))
    return found


def current_style_name() -> str | None:
    """The configured style name, or `None` when none is configured."""

    return settings_store.load().style or None


def get_skill(name: str, *, style: str | None = None) -> Skill | None:
    """Get a skill by name: bundled style roots first, then project, then global.

    `style` puts that style's bundle first among the bundled roots; the other
    bundles still follow, so a name is found even when the caller does not know
    which style ships it.
    """

    for root in (*bundled_roots(style=style), *default_roots()):
        skill_md = root / name / "SKILL.md"
        if not skill_md.exists():
            continue
        skill = _parse_skill(skill_md, root)
        if skill is not None:
            return skill
    return None


def _skills_in(root: Path) -> list[Skill]:
    """Skills visible in one root; `[]` when it is missing or unreadable."""

    if not root.is_dir():
        return []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    skills: list[Skill] = []
    for skill_dir in entries:
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        skill = _parse_skill(skill_md, root)
        if skill and not skill.hidden:
            skills.append(skill)
    return skills


def get_skill_content(name: str, *, style: str | None = None) -> str | None:
    """Get the raw content of a skill."""

    skill = get_skill(name, style=style)
    return skill.content if skill else None


def _parse_skill(path: Path, directory: Path = SKILLS_DIR) -> Skill | None:
    """Parse a SKILL.md file into a Skill object rooted at `directory`."""

    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return None

    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", raw, re.DOTALL)
    if not frontmatter_match:
        return None

    frontmatter = frontmatter_match.group(1)
    content = raw[frontmatter_match.end():].strip()

    name = _extract_field(frontmatter, "name")
    description = _extract_field(frontmatter, "description")
    if not name or not description:
        return None

    license_val = _extract_field(frontmatter, "license")
    allowed_tools = _extract_field(frontmatter, "allowed-tools")
    hidden = _extract_field(frontmatter, "hidden") == "true"

    return Skill(
        name=name,
        description=description,
        content=content,
        license=license_val,
        allowed_tools=allowed_tools,
        hidden=hidden,
        directory=directory,
    )


def _extract_field(frontmatter: str, field: str) -> str | None:
    """Extract a field value from YAML frontmatter."""

    pattern = rf"^{field}:\s*(.+)$"
    match = re.search(pattern, frontmatter, re.MULTILINE)
    if not match:
        return None
    return match.group(1).strip()
