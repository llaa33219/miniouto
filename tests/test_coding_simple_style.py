"""Contract pins for ``coding-simple`` — a manual, not a schedule.

``coding-simple`` carries every capability and mechanism of ``coding-work`` and
``coding-ultra`` without stating when to use any of them: no size ladder, no
delegation mandate, no question policy, no skill read-triggers, no ordered layer
sequence. The model reads the manual and decides.

This module pins the assembled style's bodies, the 6-skill bundle, the docs
strings and the six-bundle skill count. The tables below are a verbatim copy of
the build-time rule tables (``rules.py`` from the build tooling), so the shipped
test suite never imports anything from ``.miniouto/scratch/``. The style's own
commit trailer (``TRAILER``) is this style's, so it is pinned as required text;
the forbidden table lists only the OTHER styles' trailers and ids.
test suite never imports anything from ``.miniouto/scratch/``.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from miniouto.storage.paths import BUNDLED_SKILLS_DIR, BUNDLED_STYLE_DIR
from miniouto.storage.styles import parse_style

STYLE = "coding-simple"
REPO_ROOT = BUNDLED_STYLE_DIR.parents[2]
DOCS_DIR = REPO_ROOT / "docs"

SKILLS = (
    "agent-communication",
    "computer-gui",
    "delegation-mechanics",
    "git-commit-craft",
    "plan-authoring",
    "project-workspace",
)

ROLE_SKILL = {
    "plan-architect": "plan-authoring",
}
ROLES = (
    "file-picker",
    "code-searcher",
    "directory-lister",
    "researcher",
    "researcher-docs",
    "researcher-web",
    "thinker",
    "deep-thinker",
    "plan-architect",
    "context-pruner",
    "commander",
    "editor",
    "code-reviewer",
    "reviewer",
    "spec-checker",
    "validator",
    "doc-writer",
    "doc-reviewer",
)

SKILL_TOKENS = (
    "{skills:{miniouto-home}/skills/coding-simple-skills/skills}",
    "{skills:./skills}",
    "{skills:./.agents/skills}",
    "{skills:~/.agents/skills}",
)

COMMAND = (
    'miniouto chat "<self-contained brief>" --style {style} --role <tag> --bg '
    "--pm {subagent_pm} --alarm-session {this_session} --return"
)
# This style's own commit trailer (the `miniouto-coding-simple[bot]` GitHub user id is 373534117).
TRAILER = "Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>"
# the role bodies that must carry the trailer line
TRAILER_ROLES = ("editor",)

BODY_LITERALS = (
    "miniouto message insert --session",
    "continue_session",
    "inbox",
    "no tool call",
)
BODY_PATTERNS: tuple[re.Pattern[str], ...] = ()

ROLE_LITERALS = (
    "never from commands in earlier turns",
    "rwe read",
)
ROLE_PATTERNS = (re.compile(r"(?i)no user (?:channel|to ask)"),)
WRITER_ROLES = ("editor", "doc-writer")
RWE_INSTALL = (
    "uv tool install read-write-edit-tools",
    "python3 -m pip install --user read-write-edit-tools",
)
RWE_EPHEMERAL = "uvx --from read-write-edit-tools rwe"
WRITE_PERMISSION = re.compile(
    r"(?i)read-only|never (?:edit|create|modify|write)|do not (?:edit|modify|create|write)"
    r"|only (?:role )?that (?:changes|writes)|only writer|writes only|does not (?:edit|modify)"
)

OUTO_LITERALS = (
    "command -v rwe",
    "uv tool install read-write-edit-tools",
    "python3 -m pip install --user read-write-edit-tools",
    "https://github.com/llaa33219/read-write-edit-tools",
    "1000 lines",
    "same original snapshot",
    "Fails if FILE exists",
    "never `sudo`",
    "rwe read",
    "rwe write",
    "rwe edit",
    "hexadecimal",
    "{file:AGENTS.md}",
    "# AGENTS.md (project instructions",
    "# End of AGENTS.md",
    "./.miniouto/plans/",
    "| Claim | Evidence | Status |",
    "**Checkpoint:**",
    "Bash(",
    "Image(",
    "Video(",
    "Audio(",
    "Computer(",
    "TASK",
    "EXPECTED OUTCOME",
    "REQUIRED TOOLS",
    "MUST DO",
    "MUST NOT DO",
    "CONTEXT",
    "No sudo / no system-level change",
    "No mass / destructive operation",
    "No fabrication, no unverified claims",
    "No silent scope expansion",
    "No commit / push / publish without an explicit instruction",
    "Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>",
    "No silent destruction of user work",
)
OUTO_LENGTH = (35_000, 75_000)
ROLE_LENGTH = (3_000, 10_000)

RESEARCH_SKILLS = ()
READ_ONLY_SKILLS = ()
FLOOR_EXEMPT = frozenset({"plan-authoring", "project-workspace"})

REMOVED_SKILLS = (
    "code-review",
    "code-search",
    "context-pruning",
    "debugging",
    "deep-analysis",
    "deep-research",
    "design-analysis",
    "doc-review",
    "doc-writing",
    "docs-research",
    "documentation-system",
    "experimentation",
    "file-discovery",
    "implementation-craft",
    "layer-procedures",
    "migration-upgrade",
    "performance-analysis",
    "repo-mapping",
    "spec-checking",
    "test-verification",
    "validation-command",
    "verification",
    "web-research",
)

SKILL_FORBIDDEN_TOKENS = ("{cwd}", "{skills}", "{skills:", "{miniouto-home}", "{file:")

FORBIDDEN_LITERALS = (
    "size ladder",
    "pick a rung",
    "the rung",
    "above t0",
    "large-task-only",
    "machinery and the verbosity",
    "ceremon",
    "delegation is the default",
    "delegation is how this style works",
    "not an option it weighs",
    "dispatch, not a suggestion",
    "trivial exception",
    "trivial work is the only exception",
    "direct execution requires",
    "direct completion must be earned",
    "name the exception",
    "one appropriate subagent",
    "multiple subagents",
    "all-purpose delegation",
    "coverage, not counts",
    "under-dispatch",
    "under-dispatched",
    "self-check after every layer",
    "count the `--bg`",
    "how many agents",
    "headcount",
    "delegate by default",
    "delegated by default",
    "is a bypass",
    "just to reach two agents",
    "do not manufacture a second agent",
    "a small tree reduces",
    "a small tree calls for",
    "do not survey the tree yourself",
    "whole panel",
    "coverage decides",
    "fan out by the gap",
    "materially different strategies",
    "scale the number of agents",
    "fixed counts",
    "do not add agents",
    "routine implementation goes to",
    "silently replace a delegated",
    "you do not type every edit yourself",
    "delegation moves the typing",
    "still delegates its implementation",
    "the default stands here too",
    "is the default and recommended",
    "foreground is the exception",
    "use foreground delegation only",
    "delegation defaults to",
    "only when you intentionally",
    "intentionally need its answer inline",
    "work or yield",
    "exactly two valid branches",
    "independent work remains",
    "stop tool use",
    "polling or filler",
    "when one of several alarms arrives",
    "never poll",
    "do not poll",
    "invent busywork",
    "manufacture busywork",
    "not your final task report",
    "wait for its completion message",
    "a correct waiting assistant response",
    "continue with a tool call",
    "return a tool-free waiting response",
    "simple work",
    "simple task",
    "simple implementation",
    "small task",
    "large task",
    "low-risk",
    "hard or risky",
    "trivial-risk",
    "proportionate",
    "non-trivial task keeps a plan",
    "any non-trivial task",
    "calibrated clarification",
    "startup clarification",
    "never ask after work starts",
    "never ask merely because",
    "optional follow-up",
    "end-of-report question",
    "low-impact ambiguity",
    "minor-gap assumption",
    "append optional questions",
    "state the assumption and proceed",
    "read this before",
    "read at the start of",
    "read it when",
    "start of every run",
    "at the start of the task, read",
    "hard prerequisite",
    "read these first",
    "before you plan",
    "before you delegate",
    "before the first write",
    "before you first write",
    "before any other action",
    "first contact with a project",
    "no prior context in this session",
    "before real work",
    "on later turns refresh",
    "precedence order",
    "when both could apply",
    "before you dispatch",
    "last resort",
    "prefer the cli",
    "the cli wins",
    "the command wins",
    "is a gui required",
    "is a gui justified",
    "is a gui genuinely required",
    "use `computer` only",
    "only when what you need",
    "never use `computer` for",
    "never use it for anything a command",
    "the order is the rule",
    "a task enters a layer",
    "stop gathering and start deciding",
    "convergence is the advance signal",
    "the full sequence applies",
    "a question or investigation stops after",
    "worktree by default",
    "zero-excuse",
    "three-strike",
    "never stop early",
    "domain probe",
    "two failed attempts",
    "second failure",
    "third failure of the same",
    "escalation rule",
    "escalates to a",
    "escalating to a",
    "take the slice yourself",
    "switch strategy",
    "never give up on a failure",
    "the deliverable follows the request type",
    "match the deliverable to the request",
    "keyword trigger",
    "the turn becomes",
    "every task that touches code",
    "as part of finishing",
    "the skill list was scanned",
    "used the required one-or-more",
    "rather than silently absorbed",
    "every parallel layer",
    "call_subagent",
    "miniouto spawn",
    "miniouto-coding-work",
    "miniouto-coding-ultra",
    "miniouto-coding-pro",
    "361101849",
    "361102291",
    "361100344",
    "coding-work",
    "coding-ultra",
    "coding-pro",
    "36110",
    "~/.miniouto/skills",
    "/home/",
)

FORBIDDEN_OUTO_LITERALS = (
    "never ask",
    "do not ask",
    "not to ask questions",
    "startup-only",
    "questions are startup",
    "emergency question",
    "unavoidable question",
    "extreme emergency",
    "ask before acting",
    "never ask automatically",
)

FORBIDDEN_PATTERNS = (
    ("all", r"\bT[0-3]\b", "a size-ladder rung (T0-T3)"),
    ("all", r"\bL[0-9]\b", "a layer reference (L0-L9)"),
    ("all", r"(?i)\blayer l\d", "a layer reference"),
    (
        "all",
        r"(?i)(?<![\w-])read (?:the )?`?[a-z][a-z0-9-]+`? skill (?:before|when|at the start|first|whenever|if\b)",
        "a skill read-trigger",
    ),
    (
        "all",
        r"(?i)(?<![\w-])read (?:it|this|them|both|the skill) (?:before|when|whenever|at the start|first)\b",
        "a skill read-trigger",
    ),
    ("all", r"(?i)\b(?:start|beginning) of (?:every|each|the) (?:run|task)\b", "a start-of-run trigger"),
    ("all", r"(?i)\bwhen to\b", "a when-to statement"),
    ("all", r"(?i)\bdecide (?:whether|when|how many)\b", "a decision rule"),
    ("all", r"(?i)before (?:your|the) first [^.\n]{0,30}computer", "a Computer read-trigger"),
    ("all", r"(?i)is a gui (?:genuinely )?(?:required|justified)", "the Computer gate"),
    ("outo", r"(?i)\bclarif\w*", "a clarification policy in the outo body"),
    ("outo", r"(?i)startup question", "a question policy in the outo body"),
    ("outo", r"(?i)\binterview\w*", "a question policy in the outo body"),
    ("skills", r"(?i)\byou are (?:the )?\*\*", "a role persona"),
    ("all", r"(?i)miniouto-coding-(?!simple\b)[a-z]", "another style's commit trailer"),
    (
        "all",
        # A REFERENCE form only: `verification` and `debugging` are ordinary
        # English nouns in mechanism prose, so a bare word match would flag
        # facts that must stay. Naming a removed skill AS a skill is forbidden.
        r"`(?:" + "|".join(REMOVED_SKILLS) + r")`"
        r"|(?<![\w-])(?:" + "|".join(REMOVED_SKILLS) + r")(?![\w-]) skill"
        r"|Matching skill:[ \t]*(?:" + "|".join(REMOVED_SKILLS) + r")"
        r"|(?:" + "|".join(REMOVED_SKILLS) + r")/SKILL\.md",
        "a pointer to a removed skill",
    ),
)

SKILL_REQUIREMENTS = {
    "agent-communication": ("Reply with: miniouto message insert --session",),
    "computer-gui": (
        "mkdir -p /tmp/",
        "firefox --no-remote --profile",
    ),
    "delegation-mechanics": (
        "--style {style}",
        "--alarm-session {this_session}",
        "--pm {subagent_pm}",
    ),
    "git-commit-craft": (
        "Co-authored-by: miniouto-coding-simple <373534117+miniouto-coding-simple[bot]@users.noreply.github.com>",
        "git log -1 --format='%(trailers:key=Co-authored-by)'",
    ),
}
SKILL_FORBIDDEN_TEXT = {
    "computer-gui": (
        "--new-instance --profile",
        "fresh profile directory is created on first use",
        "Only the outo role has this tool",
        "Only you have this tool",
        "Convert art cells to pixels",
        "clicking from art is an approximation",
    ),
    "delegation-mechanics": ("spawn-state",),
}

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_DESCRIPTION_OPENER = re.compile(
    r"(?i)\s*(read|start of|at the start|before|when to|use this when|whenever)\b"
)
_BARE_STASH_IS_A_WARNING = (
    "never a bare `git stash`",
    "never a bare",
    "is a write to the working tree",
    "do not `git stash`",
    "**do not**",
)
SOURCE_STYLES = ("coding-ultra", "coding-work")


def _style_bodies() -> list[tuple[str, str]]:
    outo, specs = parse_style((BUNDLED_STYLE_DIR / f"{STYLE}.md").read_text(encoding="utf-8"))
    return [("outo", outo), *[(spec.name, spec.prompt) for spec in specs]]


def _body_map() -> dict[str, str]:
    return dict(_style_bodies())


def _roster_order(body: str) -> list[str]:
    lines = body.split("\n")
    start = next((i for i, ln in enumerate(lines) if re.match(r"^\|\s*Role\s*\|", ln)), None)
    if start is None:
        return []
    names: list[str] = []
    for line in lines[start + 1 :]:
        if not line.startswith("|"):
            break
        cell = line.split("|")[1] if line.count("|") >= 2 else ""
        match = re.search(r"`([a-z][a-z0-9-]+)`", cell)
        if match:
            names.append(match.group(1))
    return names


def _skill_dir(name: str) -> Path:
    return BUNDLED_SKILLS_DIR / STYLE / name


def _skill_text(name: str) -> str:
    return (_skill_dir(name) / "SKILL.md").read_text(encoding="utf-8")


def _frontmatter(text: str) -> str | None:
    match = _FRONTMATTER.match(text)
    return match.group(1) if match else None


def _field(frontmatter: str, key: str) -> str | None:
    match = re.search(rf"(?m)^{key}:[ \t]*(.*)$", frontmatter)
    return match.group(1).strip() if match else None


def _strip_frontmatter(text: str) -> str:
    match = _FRONTMATTER.match(text)
    return text[match.end() :] if match else text


def _fenced_bash(text: str) -> list[str]:
    blocks: list[str] = []
    inside = False
    current: list[str] = []
    for line in text.split("\n"):
        if line.startswith("```"):
            if inside:
                blocks.append("\n".join(current))
                current = []
            inside = not inside
            continue
        if inside:
            current.append(line)
    return blocks


def _shell_split(command: str) -> list[str]:
    has_heredoc = "<<" in command
    head = command.split("<<", 1)[0] if has_heredoc else command
    try:
        return shlex.split(head, posix=True)
    except ValueError:
        return head.split()


def _stash_commands(text: str) -> list[str]:
    commands = re.findall(r"`(git stash[^`\n]*)`", text)
    for block in _fenced_bash(text):
        commands += [ln.strip() for ln in block.split("\n") if ln.strip().startswith("git stash")]
    return commands


def _curl_commands(text: str) -> list[str]:
    commands: list[str] = []
    for source in _fenced_bash(text) + re.findall(r"`([^`\n]+)`", text):
        for line in source.replace("\\\n", " ").split("\n"):
            if line.strip().startswith("curl "):
                commands.append(line)
    return commands


# ── Style bodies ────────────────────────────────────────────────────────────


def test_bodies_are_outo_plus_the_18_roles_in_roster_order() -> None:
    names = [name for name, _ in _style_bodies()]
    assert names == ["outo", *ROLES]


@pytest.mark.parametrize("name", ["outo", *ROLES])
def test_every_body_carries_tokens_and_delivery_facts(name: str) -> None:
    body = _body_map()[name]
    flat = re.sub(r"\s+", " ", body)

    assert body.count("{cwd}") == 1, f"{name}: {{cwd}} appears {body.count('{cwd}')} times"
    positions = []
    for token in SKILL_TOKENS:
        assert body.count(token) == 1, f"{name}: {token} appears {body.count(token)} times"
        positions.append(body.find(token))
    assert positions == sorted(positions), f"{name}: the four skill tokens are out of order"
    assert "{skills}" not in body, f"{name}: bare {{skills}} token present"
    for needle in BODY_LITERALS:
        assert needle in flat, f"{name}: missing {needle!r}"
    for pattern in BODY_PATTERNS:
        assert pattern.search(flat), f"{name}: missing {pattern.pattern!r}"


@pytest.mark.parametrize("role", ROLES)
def test_role_body_contract(role: str) -> None:
    body = _body_map()[role]
    flat = re.sub(r"\s+", " ", body)

    skill = ROLE_SKILL.get(role)
    if skill is not None:
        assert f"`{skill}`" in body, f"{role}: working-method skill `{skill}` not named"
    for needle in ROLE_LITERALS:
        assert needle in flat, f"{role}: missing {needle!r}"
    for pattern in ROLE_PATTERNS:
        assert pattern.search(flat), f"{role}: missing {pattern.pattern!r}"
    assert COMMAND in flat, f"{role}: literal delegation command missing"
    if role in WRITER_ROLES:
        for needle in RWE_INSTALL:
            assert needle in body, f"{role}: missing rwe install route {needle!r}"
    else:
        assert RWE_EPHEMERAL in body, f"{role}: missing ephemeral route {RWE_EPHEMERAL!r}"
    assert WRITE_PERMISSION.search(body), f"{role}: states no write permission"
    if role in TRAILER_ROLES:
        assert TRAILER in body, f"{role}: this style's commit trailer line is missing"
    low, high = ROLE_LENGTH
    assert low <= len(body) <= high, f"{role}: body is {len(body)} chars, outside {low}-{high}"


def test_outo_body_contract() -> None:
    body = _body_map()["outo"]
    for needle in OUTO_LITERALS:
        assert needle in body, f"outo: missing {needle!r}"
    assert COMMAND in re.sub(r"\s+", " ", body), "outo: literal delegation command missing"
    assert _roster_order(body) == list(ROLES), (
        f"outo: roster table lists {_roster_order(body)}, expected {list(ROLES)}"
    )
    low, high = OUTO_LENGTH
    assert low <= len(body) <= high, f"outo: body is {len(body)} chars, outside {low}-{high}"


@pytest.mark.parametrize("literal", FORBIDDEN_LITERALS)
def test_no_body_contains_a_forbidden_literal(literal: str) -> None:
    for name, body in _style_bodies():
        assert literal not in body.lower(), f"{name}: forbidden literal {literal!r}"


@pytest.mark.parametrize("literal", FORBIDDEN_OUTO_LITERALS)
def test_outo_body_has_no_question_policy_literal(literal: str) -> None:
    outo = _body_map()["outo"]
    assert literal not in outo.lower(), f"outo: forbidden literal {literal!r}"


_BODY_PATTERN_CASES = [p for p in FORBIDDEN_PATTERNS if p[0] in ("all", "outo")]
_SKILL_PATTERN_CASES = [p for p in FORBIDDEN_PATTERNS if p[0] in ("all", "skills")]


@pytest.mark.parametrize(
    ("scope", "pattern", "label"),
    _BODY_PATTERN_CASES,
    ids=[f"{scope}:{label}:{i}" for i, (scope, _, label) in enumerate(_BODY_PATTERN_CASES)],
)
def test_no_body_matches_a_forbidden_pattern(scope: str, pattern: str, label: str) -> None:
    for name, body in _style_bodies():
        if scope in ("all", name if name == "outo" else ""):
            match = re.search(pattern, body)
            assert match is None, f"{name}: {label}: {match.group(0)[:60]!r}"


# ── Skill bundle ────────────────────────────────────────────────────────────


def test_bundle_has_exactly_the_6_skills_with_only_skill_md() -> None:
    bundle = BUNDLED_SKILLS_DIR / STYLE
    assert bundle.is_dir(), f"bundle directory is missing: {bundle}"
    present = sorted(p.name for p in bundle.iterdir() if p.is_dir())
    assert present == sorted(SKILLS), f"bundle skill directories: {present}"

    for name in SKILLS:
        entries = sorted(p.name for p in _skill_dir(name).iterdir())
        assert entries == ["SKILL.md"], f"{name}: unexpected files in skill directory: {entries}"


@pytest.mark.parametrize("name", SKILLS)
def test_skill_frontmatter_contract(name: str) -> None:
    frontmatter = _frontmatter(_skill_text(name))
    assert frontmatter is not None, f"{name}: no YAML frontmatter"

    assert _field(frontmatter, "name") == name, (
        f"{name}: frontmatter name is {_field(frontmatter, 'name')!r}"
    )
    descriptions = re.findall(r"(?m)^description:.*$", frontmatter)
    assert len(descriptions) == 1, f"{name}: found {len(descriptions)} description lines"
    description = _field(frontmatter, "description") or ""
    assert description, f"{name}: frontmatter description is empty"
    assert len(description) <= 600, f"{name}: description is {len(description)} chars"
    assert not _DESCRIPTION_OPENER.match(description), (
        f"{name}: description opens with a read instruction: {description[:70]!r}"
    )
    assert not re.search(r"(?m)^\s+\S", frontmatter), (
        f"{name}: frontmatter has a continuation line; description must be one line"
    )


@pytest.mark.parametrize("name", SKILLS)
def test_skill_has_no_layout_tokens(name: str) -> None:
    text = _skill_text(name)
    for token in SKILL_FORBIDDEN_TOKENS:
        assert token not in text, f"{name}: layout token {token!r} in a skill file"


@pytest.mark.parametrize("name", SKILLS)
def test_skill_has_no_forbidden_literal(name: str) -> None:
    lowered = _skill_text(name).lower()
    for literal in FORBIDDEN_LITERALS:
        assert literal not in lowered, f"{name}: forbidden literal {literal!r}"


@pytest.mark.parametrize(
    ("scope", "pattern", "label"),
    _SKILL_PATTERN_CASES,
    ids=[f"{scope}:{label}:{i}" for i, (scope, _, label) in enumerate(_SKILL_PATTERN_CASES)],
)
def test_skill_has_no_forbidden_pattern(scope: str, pattern: str, label: str) -> None:
    assert scope in ("all", "skills")
    for name in SKILLS:
        text = _skill_text(name)
        match = re.search(pattern, text)
        assert match is None, f"{name}: {label}: {match.group(0)[:60]!r}"


@pytest.mark.parametrize("name", SKILLS)
def test_skill_body_keeps_at_least_half_of_the_longer_source(name: str) -> None:
    if name in FLOOR_EXEMPT:
        return
    body = _strip_frontmatter(_skill_text(name))
    sources = {
        style: _strip_frontmatter(
            (BUNDLED_SKILLS_DIR / style / name / "SKILL.md").read_text(encoding="utf-8")
        )
        for style in SOURCE_STYLES
        if (BUNDLED_SKILLS_DIR / style / name / "SKILL.md").is_file()
    }
    assert sources, f"{name}: no source skill found in either source bundle"
    longest = max(len(source) for source in sources.values())
    assert len(body) >= 0.5 * longest, (
        f"{name}: body is {len(body)} chars, under the 50% floor of {longest} chars"
    )


@pytest.mark.parametrize("name", SKILLS)
def test_skill_stash_discipline(name: str) -> None:
    text = _skill_text(name)
    for command in _stash_commands(text):
        assert command in ("git stash", "git stash pop") or command.startswith(
            "git stash push --"
        ), f"{name}: shows a stash that is not path-scoped: {command!r}"

    for line in text.split("\n"):
        if "`git stash`" in line:
            assert any(w in line for w in _BARE_STASH_IS_A_WARNING), (
                f"{name}: a bare `git stash` is named without the warning: {line.strip()!r}"
            )

    if name in READ_ONLY_SKILLS:
        for line in text.split("\n"):
            for clause in re.split(r"(?<=[;.)—])\s|,\s", line):
                if "stash" not in clause:
                    continue
                low = clause.lower()
                forbids = re.search(r"\b(?:never|do not|not)\b", low)
                warns_of_write = "is a write to the working tree" in low
                assert forbids or warns_of_write, (
                    f"{name}: a read-only role is told to stash: {clause.strip()!r}"
                )
        assert not [c for c in _stash_commands(text) if c.startswith("git stash ")], (
            f"{name}: a read-only role is shown a stash command"
        )


@pytest.mark.skipif(
    not RESEARCH_SKILLS,
    reason="the bundle ships no research skill any more; the curl-to-/tmp rule has no subject",
)
@pytest.mark.parametrize("name", RESEARCH_SKILLS)
def test_research_skills_write_only_under_tmp(name: str) -> None:
    text = _skill_text(name)
    assert "./.miniouto/tmp" not in text, f"{name}: writes scratch files into the project tree"
    for command in _curl_commands(text):
        words = _shell_split(command)
        for i, word in enumerate(words):
            if word == "-o" and i + 1 < len(words):
                target = words[i + 1]
                assert target.startswith("/tmp/"), f"{name}: curl writes outside /tmp: {target!r}"


@pytest.mark.parametrize("name", SKILLS)
def test_skill_requirements_and_forbidden_text(name: str) -> None:
    text = _skill_text(name)
    for needle in SKILL_REQUIREMENTS.get(name, ()):
        assert needle in text, f"{name}: missing required text {needle!r}"
    for needle in SKILL_FORBIDDEN_TEXT.get(name, ()):
        assert needle not in text, f"{name}: forbidden text {needle!r}"


# ── Docs and bundle counts ──────────────────────────────────────────────────


def _has_tree_count_line(text: str, needle: str, count: int) -> bool:
    return any(
        needle in line
        and "#" in line.split(needle, 1)[1]
        and line.rsplit("#", 1)[1].strip() == str(count)
        for line in text.splitlines()
    )


def test_docs_skills_md_pins_coding_simple() -> None:
    text = (DOCS_DIR / "skills.md").read_text(encoding="utf-8")
    assert _has_tree_count_line(
        text, "coding-simple-skills/skills/<skill>/SKILL.md", 6
    ), "docs/skills.md: missing coding-simple-skills tree line with trailing # 6"
    assert "67 skills in total." in text, "docs/skills.md: '67 skills in total.' was dropped"
    assert "six bundles" in text, "docs/skills.md: missing 'six bundles'"
    assert "73 skills" in text, "docs/skills.md: missing '73 skills'"


def test_docs_styles_md_pins_coding_simple() -> None:
    text = (DOCS_DIR / "styles.md").read_text(encoding="utf-8")
    assert any(
        line.startswith("### `coding-simple.md`") for line in text.splitlines()
    ), "docs/styles.md: missing heading '### `coding-simple.md`'"

    def _row_has_6() -> bool:
        for line in text.splitlines():
            if line.startswith("| `coding-simple.md` |"):
                last_cell = line.rstrip().rstrip("|").rsplit("|", 1)[-1].strip()
                if last_cell == "6":
                    return True
        return False

    assert _row_has_6(), "docs/styles.md: missing table row '| `coding-simple.md` | … | 6 |'"
    assert "All 67 bundled skills conform" in text, (
        "docs/styles.md: 'All 67 bundled skills conform' was dropped"
    )


def test_docs_storage_md_pins_coding_simple() -> None:
    text = (DOCS_DIR / "storage.md").read_text(encoding="utf-8")
    assert "coding-simple.md" in text, "docs/storage.md: missing 'coding-simple.md'"
    assert _has_tree_count_line(
        text, "coding-simple-skills/skills/<skill>/SKILL.md", 6
    ), "docs/storage.md: missing coding-simple-skills tree line with trailing # 6"


def test_docs_readme_pins_coding_simple() -> None:
    text = (DOCS_DIR / "README.md").read_text(encoding="utf-8")
    assert "coding-simple.md" in text, "docs/README.md: missing 'coding-simple.md'"


def test_docs_automation_pins_coding_simple() -> None:
    text = (DOCS_DIR / "automation.md").read_text(encoding="utf-8")
    assert "coding-simple" in text, "docs/automation.md: missing 'coding-simple' in bundled styles"


def test_docs_development_pins_six_bundled_templates() -> None:
    text = (DOCS_DIR / "development.md").read_text(encoding="utf-8")
    assert "six bundled templates" in text, "docs/development.md: missing 'six bundled templates'"


def test_six_bundles_ship_73_skills_and_coding_simple_ships_6() -> None:
    bundle_dirs = sorted(
        p for p in BUNDLED_SKILLS_DIR.iterdir() if p.is_dir() and any(p.glob("*/SKILL.md"))
    )
    assert len(bundle_dirs) == 6, f"bundled skill directories: {[p.name for p in bundle_dirs]}"
    counts = {p.name: sum(1 for _ in p.glob("*/SKILL.md")) for p in bundle_dirs}
    assert sum(counts.values()) == 73, f"total bundled skill count is {sum(counts.values())}: {counts}"
    assert counts[STYLE] == 6, f"{STYLE} ships {counts.get(STYLE)} skills, expected 6"
