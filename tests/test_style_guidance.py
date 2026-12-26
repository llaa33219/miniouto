"""Operational guidance shared by bundled styles, and the coding exception."""

from __future__ import annotations

import re
import shlex

import pytest

from miniouto.storage.paths import BUNDLED_SKILLS_DIR, BUNDLED_STYLE_DIR
from miniouto.storage.styles import parse_style

UPDATED_STYLES = ("default", "coding-pro", "coding-work", "coding-ultra")
DDG_SEARCH = "curl -sL 'https://html.duckduckgo.com/html/?q=URL_ENCODED_QUERY' -A 'Mozilla/5.0'"


def _body(name: str, role: str | None = None) -> str:
    path = BUNDLED_STYLE_DIR / f"{name}.md"
    outo, specs = parse_style(path.read_text(encoding="utf-8"))
    if role is None:
        return outo
    return next(spec.prompt for spec in specs if spec.name == role)


@pytest.mark.parametrize("style", UPDATED_STYLES)
def test_non_coding_orchestrators_point_web_search_at_the_skill(style: str) -> None:
    body = _body(style)

    # The body names the skill and the read trigger; the curl recipe itself
    # lives in the skill, not the body (minimalism: body = principle + trigger).
    assert "web-research" in body
    assert "read the `web-research` skill" in body or "read the `web-research` SKILL.md" in body
    assert "skill" in body  # existing skill precedence must survive


@pytest.mark.parametrize("style", UPDATED_STYLES)
def test_non_coding_orchestrators_yield_when_only_bg_results_remain(style: str) -> None:
    body = _body(style)

    assert "independent work" in body
    assert "wait for its completion message" in body
    assert "END YOUR TURN" in body or "END THE TURN" in body or "end your turn" in body
    assert "`sleep`" in body
    assert "read the result file" in body or "read the named result file" in body
    assert "verify" in body


def test_default_nested_agent_also_yields_instead_of_polling() -> None:
    body = _body("default", "subagent")

    assert "independent work" in body
    assert "end your turn" in body
    assert "Never poll" in body
    assert "web-research" in body


@pytest.mark.parametrize(
    ("style", "role"),
    [("coding-work", "researcher"), ("coding-ultra", "researcher-web")],
)
def test_web_researchers_point_at_the_web_research_skill(style: str, role: str) -> None:
    assert "web-research" in _body(style, role)


def test_coding_style_is_explicitly_not_part_of_the_web_or_waiting_update() -> None:
    body = _body("coding")

    assert DDG_SEARCH not in body
    assert "wait for its completion message" not in body


@pytest.mark.parametrize("style", ("coding-pro", "coding-work", "coding-ultra"))
def test_every_role_knows_bg_yielding_does_not_mean_its_own_work_is_done(
    style: str,
) -> None:
    path = BUNDLED_STYLE_DIR / f"{style}.md"
    _, specs = parse_style(path.read_text(encoding="utf-8"))
    assert specs

    for spec in specs:
        assert "no independent work remains" in spec.prompt, spec.name
        assert "end your turn" in spec.prompt, spec.name
        assert "NO tool call in that response" in spec.prompt, spec.name
        assert "never poll" in spec.prompt or "do not poll" in spec.prompt, spec.name
        assert "not your final task report" in spec.prompt, spec.name
        assert "never poll" in spec.prompt or "do not poll" in spec.prompt, spec.name
        assert "`sleep`" in spec.prompt, spec.name


RWE_STYLES = ("coding", "coding-pro", "coding-work", "coding-ultra")
RWE_DETAILED_STYLES = RWE_STYLES[1:]


@pytest.mark.parametrize("style", RWE_STYLES)
def test_coding_styles_require_rwe_for_text_files(style: str) -> None:
    body = _body(style)

    assert "rwe read" in body
    assert "rwe write" in body
    assert "rwe edit" in body
    assert "hex" in body
    assert "original" in body
    assert "re-read" in body.lower()


def test_minimal_coding_uses_ephemeral_rwe_without_persistent_install() -> None:
    for role in (None, "subagent"):
        body = _body("coding", role)
        assert "uvx --from read-write-edit-tools rwe" in body
        assert "uv tool install read-write-edit-tools" not in body
        assert "pip install" not in body
        assert "report the blocker" in body or "not a persistent install" in body


@pytest.mark.parametrize("style", RWE_DETAILED_STYLES)
def test_detailed_styles_include_rwe_bootstrap_and_safety_rules(style: str) -> None:
    body = _body(style)

    assert "command -v rwe" in body
    assert "uv tool install read-write-edit-tools" in body
    assert "python3 -m pip install --user read-write-edit-tools" in body
    assert "never `sudo`" in body
    assert "https://github.com/llaa33219/read-write-edit-tools" in body
    assert "1000 lines" in body
    assert "same original snapshot" in body
    assert "never overwrites" in body or "Fails if FILE exists" in body


@pytest.mark.parametrize("style", RWE_DETAILED_STYLES)
def test_detailed_editor_roles_can_install_and_use_rwe(style: str) -> None:
    body = _body(style, "editor")

    assert "rwe read" in body
    assert "rwe write" in body
    assert "rwe edit" in body
    assert "uv tool install read-write-edit-tools" in body
    assert "python3 -m pip install --user read-write-edit-tools" in body


@pytest.mark.parametrize("style", RWE_DETAILED_STYLES)
def test_each_detailed_role_has_a_self_contained_rwe_route(style: str) -> None:
    path = BUNDLED_STYLE_DIR / f"{style}.md"
    _, specs = parse_style(path.read_text(encoding="utf-8"))

    for spec in specs:
        assert "rwe read" in spec.prompt, spec.name
        if spec.name in {"editor", "doc-writer"}:
            assert "uv tool install read-write-edit-tools" in spec.prompt, spec.name
        else:
            assert "uvx --from read-write-edit-tools rwe" in spec.prompt, spec.name


@pytest.mark.parametrize("style", RWE_DETAILED_STYLES)
def test_background_waiting_branch_is_explicit_and_tool_free(style: str) -> None:
    body = _body(style)

    assert "There are exactly two valid branches" in body
    assert "Send the user a plain-text waiting response with NO tool call" in body
    assert "END THE TURN" in body
    assert "next edit, brief, review, validation, or synthesis depends" in body
    assert "This is an intentional **waiting response, not a final answer**" in body
    assert "alongside the real tool call" in body
    assert "polling or filler, never independent work" in body
    assert "Foreground delegation is different" in body
    assert "Foreground result:" in body
    assert "When one of several alarms arrives:" in body
    assert "A correct waiting assistant response contains text only, no tool call:" in body


@pytest.mark.parametrize("style", RWE_DETAILED_STYLES)
def test_loop_rules_reinforce_waiting_without_premature_completion(style: str) -> None:
    body = _body(style)

    assert "Background waiting" in body
    assert "intentional waiting, not the task's final answer" in body
    assert "Never attach a tool call to that waiting response" in body
    assert "continue_loop" not in body


@pytest.mark.parametrize("style", RWE_DETAILED_STYLES)
def test_background_delegation_is_the_default_and_foreground_is_the_exception(
    style: str,
) -> None:
    body = _body(style)

    assert "**`--bg` is the default and recommended way to delegate.**" in body
    assert "Use foreground delegation only for the specific exception" in body
    assert "Foreground is the exception, not the default" in body

    _, specs = parse_style((BUNDLED_STYLE_DIR / f"{style}.md").read_text(encoding="utf-8"))
    for spec in specs:
        assert "Delegation defaults to `--bg`" in spec.prompt, spec.name
        assert "foreground run only when you intentionally need its answer inline" in spec.prompt, spec.name


def test_coding_work_defers_optional_interpretation_questions_to_the_report() -> None:
    body = _body("coding-work")

    assert "## Ask or decide? — calibrated clarification" in body
    assert "Never ask automatically or reflexively just because the request is ambiguous" in body
    assert "Stop and ask only for consequential ambiguity" in body
    assert "Non-blocking choices belong in the completed-work report" in body
    assert "report what you delivered, then optionally ask **one** concise follow-up" in body
    assert "the user may ignore it and keep the delivered result" in body
    assert "ask mid-task only when work truly cannot proceed" in body


@pytest.mark.parametrize("style", ("coding-work", "coding-ultra"))
def test_no_question_instruction_has_only_extreme_emergency_exceptions(style: str) -> None:
    body = _body(style)

    assert "If the user says not to ask questions" in body
    assert "irreversibly destroy all or essentially all data" in body
    assert "expose sensitive credentials" in body
    assert "genuinely exhaustive, documented user-space attempts" in body
    assert "cannot be skipped and no other useful work can continue" in body or "unskippable step and no other useful work able to continue" in body
    assert "STOP immediately before the dangerous or impossible action" in body
    assert "Ask only the one unavoidable question" in body or "ask only the single unavoidable question" in body


def test_coding_ultra_asks_only_consequential_questions_before_work_starts() -> None:
    body = _body("coding-ultra")

    assert "Startup clarification — evidence first, not a mandatory question" in body
    assert "Never ask merely because the wording is ambiguous" in body
    assert "one concrete startup question only when all three hold" in body
    assert "Never ask after work starts" in body
    assert "do not append an optional" in body
    assert "Questions are startup-only and consequential" in body
    assert "ask once (there is no defensible default here)" not in body
    assert "The four true hard blocks" not in body


@pytest.mark.parametrize("style", ("coding-work", "coding-ultra"))
def test_roles_report_ambiguity_to_the_parent_instead_of_questioning_the_user(
    style: str,
) -> None:
    _, specs = parse_style((BUNDLED_STYLE_DIR / f"{style}.md").read_text(encoding="utf-8"))

    for spec in specs:
        assert "never ask the user questions" in spec.prompt, spec.name
        assert "the parent owns any user clarification" in spec.prompt, spec.name
        assert "Do not append optional questions to your report" in spec.prompt, spec.name
        assert "If the brief lacks a fact you need, ask" not in spec.prompt, spec.name


def _rung(body: str, rung: str) -> str:
    return next(line for line in body.splitlines() if line.startswith(f"| **{rung} "))


def test_coding_work_delegates_from_t1_not_only_for_large_tasks() -> None:
    body = _body("coding-work")

    assert "Do it directly" in _rung(body, "T0")
    t1 = _rung(body, "T1")
    assert "at least one" in t1
    assert "subagent" in t1
    assert "Batch the reads → edit → run the local checks" not in t1
    assert "delegate" in _rung(body, "T2").lower()
    assert "delegate" in _rung(body, "T3").lower()
    assert "pick the lower one and escalate only when reality demands it" not in body


def test_coding_ultra_distinguishes_one_agent_from_multi_agent_work() -> None:
    body = _body("coding-ultra")

    assert "## Delegation is the default" in body
    assert "one appropriate subagent" in body
    assert "multiple subagents" in body
    assert "trivial" in body.lower()
    assert "Calling a task small or familiar" in body
    assert "If the tree is small enough to survey with batched reads of your own" not in body


def test_coding_ultra_simple_work_does_not_require_a_second_agent() -> None:
    body = _body("coding-ultra")
    challenge = body.split("### L5 — Challenge", 1)[1].split("### L6 — Validate", 1)[0]

    assert "**One appropriate subagent is enough for a simple task:**" in body
    assert "Do not add a reviewer just to reach two agents" in body
    assert "one owning subagent and no separate review" in challenge
    assert "the one `editor` may run the focused checks" in body
    assert "Simple work gets proportionate verification — one verdict, one focused review" not in body
    assert "T1: exactly one" not in _body("coding-work")


def test_coding_ultra_delegates_validation_and_hard_task_review() -> None:
    body = _body("coding-ultra")
    validation = body.split("### L6 — Validate", 1)[1].split("### L7 — Falsify", 1)[0]
    falsification = body.split("### L7 — Falsify", 1)[1].split("### L8 —", 1)[0]

    assert "by default" in validation
    assert "`validator`" in validation
    assert "`commander`" in validation
    assert "review" in falsification.lower()
    assert "spec-checker" in falsification


@pytest.mark.parametrize("style", ("coding-work", "coding-ultra"))
def test_delegation_defaults_require_real_commands_not_hypothetical_roles(style: str) -> None:
    body = _body(style)

    assert "actually issuing" in body
    assert "miniouto chat" in body
    assert "without a subagent" in body
    assert "exception" in body


def test_classification_is_nature_based_not_size_based() -> None:
    work = _body("coding-work")
    ultra = _body("coding-ultra")

    t0 = _rung(work, "T0")
    assert "Mechanical, known-outcome edit" in t0
    assert "no debugging loop" in t0
    assert "already-known, obvious, local answer or edit" not in work
    assert "A few files, one clear area, contained and reversible" not in work
    assert "take the lower rung" not in work
    assert "bug fix that needs debugging or functional testing is NOT T0" in work

    assert "mechanical, known-outcome edit" in ultra
    assert "bug fix that needs debugging or functional testing is NOT trivial" in ultra
    assert "one-file bug fix needing debugging or functional testing" in ultra
    assert "an already-known, obvious local answer or edit" not in ultra


@pytest.mark.parametrize("style", ("coding-pro", "coding-work"))
def test_agents_md_is_read_only_and_embedded_instruction_files_are_binding(style: str) -> None:
    body = _body(style)

    assert "**`AGENTS.md` is read-only by default.**" in body
    assert "the user explicitly asks" in body
    assert "the file itself explicitly authorizes" in body
    assert "never silently rewrite it" in body
    assert "in force exactly as if you had read the file" in body
    assert "fresh whenever it changes" in body


@pytest.mark.parametrize("style", ("coding-pro", "coding-work"))
def test_styles_forbid_stretching_short_work_into_long_work(style: str) -> None:
    body = _body(style)

    assert "Work only the needed parts — never stretch short work into long work" in body
    assert "could have been finished in two commands" in body
    assert "do not keep working to look thorough" in body
    assert "Answer at the size of the question." in body


@pytest.mark.parametrize("style", ("coding-pro", "coding-work"))
def test_editor_roles_do_only_what_the_brief_needs(style: str) -> None:
    body = _body(style, "editor")

    assert "no extra passes, no extra polish, no unrequested improvements" in body
    assert "read-only unless the brief explicitly authorizes" in body


CODING_STYLE_FAMILY = ("coding", "coding-pro", "coding-work", "coding-ultra")
DETAILED_STYLE_FAMILY = ("coding-pro", "coding-work", "coding-ultra")
# every style that ships a `computer-gui` skill
ALL_BUNDLED_STYLES = (*DETAILED_STYLE_FAMILY, "default")
EMBEDDED_TOKEN = "{file:AGENTS.md}"
# Each {skills:DIR} token names ONE root and returns a bare list; the section
# structure lives in the BODY as heading paragraphs. The style bundle comes
# first, then the project-local roots, then the global root — the assertion
# checks that ORDER of the single-root tokens in the body.
STYLE_TOKEN = "{skills:{miniouto-home}/skills/coding-skills/skills}"
PROJECT_TOKEN = "{skills:./.agents/skills}"
GLOBAL_TOKEN = "{skills:~/.agents/skills}"


@pytest.mark.parametrize("style", CODING_STYLE_FAMILY)
def test_every_coding_style_embeds_agents_md_from_disk(style: str) -> None:
    assert EMBEDDED_TOKEN in _body(style)


@pytest.mark.parametrize("style", CODING_STYLE_FAMILY)
def test_every_coding_style_teaches_the_agents_md_read_only_rule(style: str) -> None:
    body = _body(style)

    assert "read-only" in body
    assert "the user explicitly asks" in body or "the user asks" in body
    assert "authorizes" in body


@pytest.mark.parametrize("style", CODING_STYLE_FAMILY)
def test_every_coding_style_teaches_what_a_missing_agents_md_means(style: str) -> None:
    assert "not found" in _body(style)


def test_minimal_coding_points_skill_roots_at_the_project_first() -> None:
    for role in (None, "subagent"):
        body = _body("coding", role)
        assert STYLE_TOKEN in body and PROJECT_TOKEN in body and GLOBAL_TOKEN in body
        assert body.index(STYLE_TOKEN) < body.index(PROJECT_TOKEN) < body.index(GLOBAL_TOKEN)
        assert "{skills}" not in body
        assert "~/.agents/skills/<name>/SKILL.md" not in body


# ── coding-ultra: the Skills section as explicit heading paragraphs, one token per root ─
# A `{skills:DIR}` token returns a bare list under whatever heading the BODY gives it,
# and lists only the root it names. So the section structure must live in the body:
# three heading paragraphs, each followed by its own single-root token. These pin that
# for every body of the style (the outo prompt and each role), so a token that silently
# merges roots again, or a bundle path hardcoded to one machine, fails here.


ULTRA_SINGLE_ROOT_TOKENS = (
    "{skills:{miniouto-home}/skills/coding-ultra-skills/skills}",
    "{skills:./.agents/skills}",
    "{skills:~/.agents/skills}",
)
ULTRA_SKILL_HEADINGS = ("**Style skills**", "**Project skills**", "**Global skills**")
_SKILLS_TOKEN_RE = re.compile(r"\{skills(?::[^\n]*)?\}")


def _ultra_bodies() -> list[tuple[str, str]]:
    _, specs = parse_style((BUNDLED_STYLE_DIR / "coding-ultra.md").read_text(encoding="utf-8"))
    return [("outo", _body("coding-ultra")), *[(spec.name, spec.prompt) for spec in specs]]


def test_coding_ultra_bodies_split_skills_into_three_heading_paragraphs() -> None:
    assert len(_ultra_bodies()) == 17  # the outo prompt plus every role

    for name, body in _ultra_bodies():
        assert _SKILLS_TOKEN_RE.findall(body) == list(ULTRA_SINGLE_ROOT_TOKENS), name
        assert "{skills}" not in body, name  # the bare token would list BOTH default roots at once
        positions = [body.index(h) for h in ULTRA_SKILL_HEADINGS]
        tokens = [body.index(t) for t in ULTRA_SINGLE_ROOT_TOKENS]
        # Style heading < its token < Project heading < its token < Global heading < its token
        assert positions[0] < tokens[0] < positions[1] < tokens[1] < positions[2] < tokens[2], name
        # Each heading line is followed at once by ITS token
        for heading, token in zip(ULTRA_SKILL_HEADINGS, ULTRA_SINGLE_ROOT_TOKENS, strict=True):
            between = body.split(heading, 1)[1].split(token, 1)[0]
            assert between.count("\n") == 1, (name, heading)

        assert body.count("**") >= 6, name  # every heading is bold in the body, not supplied by the token


def test_coding_ultra_skills_guidance_points_at_the_body_paragraphs_not_catalog_sections() -> None:
    body = _body("coding-ultra")

    # The guidance describes the three paragraphs the body itself writes ...
    for heading in ULTRA_SKILL_HEADINGS:
        assert heading in body
    assert "delivered under the **Style skills**, **Project skills**, and **Global skills** paragraphs" in body
    assert "Read them in that precedence order" in body
    # ... never a section header or an automatic bundle listing the token no longer produces
    assert "grouped into sections whose headers name the root" not in body
    assert "is listed automatically" not in body
    assert "Each section header names the root" not in body
    # The bundle is reached only through the dynamic home token, never a machine's absolute path
    assert "~/.miniouto/skills" not in body and "/home/" not in body


@pytest.mark.parametrize("style", DETAILED_STYLE_FAMILY)
def test_detailed_styles_frame_the_embedded_agents_md_block(style: str) -> None:
    body = _body(style)

    assert "# AGENTS.md (project instructions" in body
    assert "# End of AGENTS.md" in body


# ── Bundled skill content: the defects a review found, pinned so they stay fixed ──
#
# `test_style_skills_seed.py` proves the bundle is *seeded*; these prove what the
# real bundled SKILL.md files *say*. Each test reads the shipped file (never a fake)
# and pins one behaviour that was wrong once. Keep each assertion to the decisive
# literal, so a reworded sentence that keeps the behaviour still passes.


def _skill(style: str, name: str) -> str:
    return (BUNDLED_SKILLS_DIR / style / name / "SKILL.md").read_text(encoding="utf-8")


def _fenced_bash(text: str) -> list[str]:
    """The contents of every ```bash block, verbatim."""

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


@pytest.mark.parametrize("style", ALL_BUNDLED_STYLES)
def test_no_bundled_skill_shows_an_art_driven_click(style: str) -> None:
    # The tool itself says `screen` coordinates are an approximation, not click
    # coordinates. A skill that converts art cells to pixels and clicks contradicts it.
    for name in ("computer-gui",):
        text = _skill(style, name)
        assert "Convert art cells to pixels" not in text
        assert "clicking from art is an approximation" not in text


def test_every_bundle_names_the_same_firefox_profile_procedure() -> None:
    # Measured on Firefox 161: it refuses to start on a profile path that does not
    # exist, whichever flag is used, and never creates the directory itself.
    for style in ALL_BUNDLED_STYLES:
        text = _skill(style, "computer-gui")
        assert "mkdir -p /tmp/" in text, f"{style}: no step creates the profile directory"
        assert "fresh profile directory is created on first use" not in text
        assert "firefox --no-remote --profile" in text
        assert "--new-instance --profile" not in text, f"{style}: divergent Firefox flag"


def _shell_split(command: str) -> tuple[list[str], bool]:
    """Split ``command`` into shell words; return ``(words, has_heredoc)``.

    ``command`` is one shell command, possibly spanning lines. It is tokenised
    whole, as the shell reads it, so a quoted newline stays inside one argument.
    A heredoc operator (``<<'X'``) is removed: its body goes to stdin and adds no
    argument, and ``has_heredoc`` reports that it was there.
    """

    has_heredoc = "<<" in command
    head = command.split("<<", 1)[0] if has_heredoc else command
    return shlex.split(head, posix=True), has_heredoc


def test_ultra_heredoc_edit_example_is_a_valid_rwe_invocation() -> None:
    # Given: `rwe edit FILE OLD NEW …` takes an EVEN number of operands after FILE.
    # The OLD-in-heredoc example once read `rwe edit FILE 'NEW…' <<END` — one
    # operand, which rwe rejects with a usage error (exit 2). Its `-` was missing.
    text = _skill("coding-ultra", "implementation-craft")

    starts = [m.start() for m in re.finditer(r"(?m)^rwe edit ", text)]
    assert starts, "the documented heredoc-edit example is gone"
    for start in starts:
        # When: the command is read up to the closing fence of its code block
        command = text[start : text.find("\n```", start)]
        words, has_heredoc = _shell_split(command)
        # Then: FILE + (OLD NEW)… — a heredoc supplies exactly one `-`, which is an OLD
        operands = words[2:] + (["-"] if has_heredoc else [])
        assert len(operands) % 2 == 0, f"rwe edit takes OLD NEW pairs; got {operands}"
        if has_heredoc:
            assert "-" in operands, f"the heredoc is not bound to a `-` operand: {operands}"


def _curl_commands(text: str) -> list[str]:
    """Every ``curl …`` command a skill shows — fenced and inline, joined across ``\\``."""

    commands: list[str] = []
    sources = _fenced_bash(text) + re.findall(r"`([^`\n]+)`", text)
    for source in sources:
        for line in source.replace("\\\n", " ").split("\n"):
            if line.strip().startswith("curl "):
                commands.append(line)
    return commands


def test_research_skills_never_write_into_the_project_tree() -> None:
    # Given: `researcher-web` is read-only ("Never edit, create, or delete files");
    # a research procedure it follows may write under /tmp only.
    #
    # coding-work/web-research is read by its read-only `researcher` too; its PDF
    # fallback now writes to /tmp as well (fixed by the parent after the review).
    for style in ("coding-ultra", "coding-work"):
        text = _skill(style, "web-research")

        # Then: nothing tells such a role to create a file inside the project tree
        assert "./.miniouto/tmp" not in text, (
            f"{style}: a read-only role is told to create a file in the tree"
        )
        # And: every file curl is asked to write lands under /tmp — in fenced blocks
        # and in table cells alike. (`-o` is "only matching" to grep, not a file.)
        for command in _curl_commands(text):
            words, _ = _shell_split(command)
            for i, word in enumerate(words):
                if word == "-o" and i + 1 < len(words):
                    target = words[i + 1]
                    assert target.startswith("/tmp/"), (
                        f"{style}: curl writes outside /tmp: {target!r}"
                    )


_READ_ONLY_SKILLS = ("test-verification", "validation-command")

# How every bundle words the one rule about a bare `git stash`: it is either a write
# to the tree that is being warned about, or it is forbidden outright.
_BARE_STASH_IS_A_WARNING = (
    "never a bare `git stash`",
    "never a bare",
    "is a write to the working tree",
    "do not `git stash`",
    "**do not**",
)


def _stash_commands(text: str) -> list[str]:
    """Every ``git stash`` the reader could copy and run, fenced or inline."""

    commands = re.findall(r"`(git stash[^`\n]*)`", text)
    for block in _fenced_bash(text):
        commands += [ln.strip() for ln in block.split("\n") if ln.strip().startswith("git stash")]
    return commands


def test_stash_is_never_recommended_to_a_read_only_role() -> None:
    # Given: a stash is a write to the working tree. The bundles must agree on who
    # may run one: never a read-only role, and an editor only as `git stash push --
    # <file>` — never a bare `git stash`, which takes a new test in a tracked file
    # with it and turns a failed test into a false pass.
    for path in sorted(BUNDLED_SKILLS_DIR.glob("*/*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        skill = path.parent.relative_to(BUNDLED_SKILLS_DIR).as_posix()

        # Then: every stash shown with an argument is path-scoped (or is the pop)
        for command in _stash_commands(text):
            assert command in ("git stash", "git stash pop") or command.startswith(
                "git stash push --"
            ), f"{skill}: shows a stash that is not path-scoped: {command!r}"

        # And: a bare `git stash` is only ever named in a line that warns about it
        for line in text.split("\n"):
            if "`git stash`" in line:
                assert any(w in line for w in _BARE_STASH_IS_A_WARNING), (
                    f"{skill}: a bare `git stash` is named without the warning: {line.strip()!r}"
                )

        # And: a read-only role's own procedure never tells it to stash. Every
        # clause that names a stash must forbid it *in that clause* — a "not"
        # elsewhere on the line ("unrelated to this change") does not count.
        if path.parent.name in _READ_ONLY_SKILLS:
            clauses = [
                clause.strip()
                for line in text.split("\n")
                for clause in re.split(r"(?<=[;.)—])\s|,\s", line)
                if "stash" in clause
            ]
            for clause in clauses:
                lowered = clause.lower()
                forbids = re.search(r"\b(?:never|do not|not)\b", lowered)
                warns_of_write = "is a write to the working tree" in lowered
                assert forbids or warns_of_write, (
                    f"{skill}: a read-only role is told to stash: {clause!r}"
                )
            assert not [c for c in _stash_commands(text) if c.startswith("git stash ")], (
                f"{skill}: a read-only role is shown a stash command"
            )


def test_every_bundle_documents_the_bare_stash_trap() -> None:
    # Given: a bare `git stash` takes a new test in an already-tracked file with it.
    # Then: each bundle's editor procedure warns against it, in the same words, and
    # says who may stash at all.
    for style in DETAILED_STYLE_FAMILY:
        text = _skill(style, "implementation-craft")
        assert re.search(r"never a bare `git stash`", text, re.IGNORECASE), (
            f"{style}/implementation-craft: the bare-stash trap is undocumented"
        )
        assert "read-only role never stashes" in text, f"{style}: does not say who may stash"


def test_flaky_test_guidance_does_not_use_an_uninstalled_pytest_plugin() -> None:
    # `--count` is pytest-repeat's flag; it is not a dependency here, and pytest
    # exits 4 on it. The guidance must give a shell loop instead.
    for style in ("coding-ultra", "coding-work"):
        text = _skill(style, "verification")
        for form in ("`pytest --count`", "`pytest tests/test_x.py::test_name -count 3`"):
            assert form not in text, f"{style}: {form} is not a command this project can run"
        assert "for i in 1 2 3" in text


def test_ultra_code_search_multiline_pattern_can_match_a_newline() -> None:
    # Without (?s), `.` never matches a newline, so the documented "correct" pattern
    # returned nothing on the very signature it is documented for.
    text = _skill("coding-ultra", "code-search")
    assert "rg -nU '(?s)def NAME" in text
    assert "Match the header only: `rg -nU 'def NAME" not in text


def test_bundled_skills_do_not_claim_the_computer_tool_is_outo_only() -> None:
    # A delegated run has the same tool list, Computer included.
    for style in ALL_BUNDLED_STYLES:
        text = _skill(style, "computer-gui")
        assert "Only the outo role has this tool" not in text
        assert "Only you have this tool" not in text


def test_bg_acknowledgement_examples_name_the_real_status_file() -> None:
    # The status marker lives in spawn-logs/<id>.json (core/spawn_state.marker_path).
    for style in DETAILED_STYLE_FAMILY:
        text = _skill(style, "delegation-mechanics")
        assert "spawn-state" not in text, f"{style}: names a status path that does not exist"


def test_a_skill_never_points_at_a_skill_its_own_bundle_lacks() -> None:
    for style in ("coding", "default"):
        names = {p.parent.name for p in (BUNDLED_SKILLS_DIR / style).glob("*/SKILL.md")}
        for name in names:
            text = _skill(style, name)
            assert (
                "In the `default` style, follow the `computer-gui` skill" not in text
                or "computer-gui" in names
            ), f"{style}/{name}: points at computer-gui, which this bundle does not ship"


def test_bundled_skills_carry_no_role_persona() -> None:
    for path in sorted(BUNDLED_SKILLS_DIR.glob("*/*/SKILL.md")):
        body = path.read_text(encoding="utf-8")
        assert "You are the **" not in body and "You are **" not in body, path


def test_documented_bundle_counts_match_the_shipped_tree() -> None:
    # docs + AGENTS.md state how many skills each bundle ships. They drift when a
    # skill is added; this keeps the numbers honest.
    #
    # The FIVE ORIGINAL bundles keep the totals the docs have always quoted
    # ("67 skills in total.", "All 67 bundled skills conform"); `coding-simple` is
    # the sixth and is counted separately, so the grand total is derived, not
    # hardcoded — a seventh bundle would otherwise need this test edited.
    original = ("default", "coding", "coding-work", "coding-pro", "coding-ultra")
    every = tuple(
        sorted(p.name for p in BUNDLED_SKILLS_DIR.iterdir() if p.is_dir() and any(p.glob("*/SKILL.md")))
    )
    counts = {
        style: len([p for p in (BUNDLED_SKILLS_DIR / style).iterdir() if p.is_dir()])
        for style in every
    }
    original_total = sum(counts[s] for s in original)
    total = sum(counts.values())
    root = BUNDLED_STYLE_DIR.parent.parent.parent
    for doc, needle in (
        ("AGENTS.md", f"{len(every)} style bundles, {total} skills"),
        ("AGENTS.md", f"SKILL.md bundles ({total} skills)"),
        ("docs/skills.md", f"{original_total} skills in total."),
        ("docs/styles.md", f"All {original_total} bundled skills conform"),
    ):
        assert needle in (root / doc).read_text(encoding="utf-8"), f"{doc}: expected {needle!r}"
    # the sixth bundle's own contribution is stated in the same sentence
    assert f"ships {total - original_total} more, for {total} skills across six bundles" in (
        root / "docs" / "skills.md"
    ).read_text(encoding="utf-8"), "docs/skills.md: the sixth bundle's share is not stated"
    skills_doc = (root / "docs" / "skills.md").read_text(encoding="utf-8")
    for style, count in counts.items():
        line = next(
            ln for ln in skills_doc.split("\n") if f"{style}-skills/skills/<skill>/SKILL.md" in ln
        )
        assert line.rstrip().endswith(f"# {count}") or line.rstrip().endswith(
            f"# {count} skills"
        ), (
            f"docs/skills.md: {style} is listed as {line.split('#')[-1].strip()!r}, the bundle ships {count}"
        )

# ── Alarm, reply and Computer guidance: one rule per body, each pinned here ──
#
# Four rules were written into the bundled bodies and skills in one pass and
# pinned by nothing. Each test below names the regression it holds. Body text is
# whitespace-normalised first: several bodies hard-wrap a command inside its
# backtick span, so a literal that is one line in one body is three in another.

# Every bundled style, the minimal pair first: `coding` and `default` each have
# one role body (`subagent`), the detailed families have five, eight and sixteen.
EVERY_BUNDLED_STYLE = ("default", "coding", *DETAILED_STYLE_FAMILY)
# the bundles that ship an `agent-communication` skill (`coding` ships only `web-research`)
AGENT_COMMUNICATION_BUNDLES = DETAILED_STYLE_FAMILY
# "completion alarm" tied to "response that starts it" in one clause. The `**`
# and "in the" parts are optional because coding-pro/coding-work bold or repeat
# them; `default.md`'s outo body says "very response", every other body "same".
_ALARM_IN_STARTING_RESPONSE = re.compile(
    r"(?i)completion alarm (?:armed|in the) (?:in the )?(?:\*\*)?(?:in the )?(?:\*\*)?"
    r"(?:same|very) response that starts it"
)


def _flat(text: str) -> str:
    """``text`` with every whitespace run collapsed to one space."""

    return re.sub(r"\s+", " ", text)


def _every_body(style: str) -> list[tuple[str, str]]:
    """``("outo", <outo body>)`` then ``(role, <role body>)`` for every role of the style."""

    _, specs = parse_style((BUNDLED_STYLE_DIR / f"{style}.md").read_text(encoding="utf-8"))
    return [("outo", _body(style)), *[(spec.name, spec.prompt) for spec in specs]]


@pytest.mark.parametrize("style", EVERY_BUNDLED_STYLE)
def test_every_body_arms_the_alarm_in_the_response_that_starts_the_work(style: str) -> None:
    # Regression: an agent starts a long job, says "I'll run it and wait" with no
    # alarm armed, and nothing can wake it when the job finishes — the user has
    # to come back and report that it is done.
    bodies = _every_body(style)
    assert len(bodies) >= 2, style  # the outo prompt plus at least one role

    for role, body in bodies:
        assert _ALARM_IN_STARTING_RESPONSE.search(_flat(body)), (style, role)


@pytest.mark.parametrize("style", DETAILED_STYLE_FAMILY)
def test_every_detailed_role_answers_a_message_in_the_turn_that_read_it(style: str) -> None:
    # Regression: a role acknowledges another agent's question and defers the
    # answer to its final report, or ends the turn — so the sender waits for a
    # message that never arrives. (Only the role bodies carry this rule.)
    for role, body in _every_body(style)[1:]:
        _assert_answers_in_the_turn_that_read_it(style, role, body)


@pytest.mark.parametrize("style", ("default", "coding"))
def test_small_styles_answer_a_message_in_the_turn_that_read_it(style: str) -> None:
    # The same rule, in both bodies of each small style — the outo prompt gets
    # messages from its `subagent` too, not only the other way round.
    for role, body in _every_body(style):
        _assert_answers_in_the_turn_that_read_it(style, role, body)


def _assert_answers_in_the_turn_that_read_it(style: str, role: str, body: str) -> None:
    flat = _flat(body)

    assert "turn that read it" in flat, (style, role)
    assert "miniouto message insert --session" in flat, (style, role)

@pytest.mark.parametrize("style", ("default", "coding"))
def test_small_styles_give_the_literal_reply_command_with_their_own_session(style: str) -> None:
    # Regression: a message names no session of its own, so the receiver has to
    # compose the reply command — and guesses the wrong session.
    for role, body in _every_body(style):
        flat = _flat(body)
        assert "miniouto message insert --session {this_session} --source <their label>" in flat, (
            style,
            role,
        )
        assert "`{this_session}`" in flat, (style, role)  # the body teaches the token's meaning


@pytest.mark.parametrize("style", AGENT_COMMUNICATION_BUNDLES)
def test_agent_communication_skill_shows_the_literal_reply_command(style: str) -> None:
    # Regression: the skill described the reply command in prose, and claimed a
    # message insert was "the only thing that turns" an idle session — a wake is
    # what does, and the TUI delivers too. The literal command must be shown.
    text = _skill(style, "agent-communication")

    assert "Reply with: miniouto message insert --session" in text, style
    assert "only thing that turns" not in text, style


@pytest.mark.parametrize("style", ALL_BUNDLED_STYLES)
def test_orchestrators_never_use_computer_for_what_a_command_already_does(style: str) -> None:
    # Regression: a browser is opened to read a page that `curl` fetches. "Prefer
    # the CLI" was too soft; the body must rule it out outright. (`default.md`
    # writes "NEVER use it", coding-work "Never use `Computer`".)
    assert re.search(
        r"(?i)never use (?:it|`computer`) for anything a command already does",
        _flat(_body(style)),
    ), style


def test_minimal_coding_names_neither_computer_gui_nor_agent_communication() -> None:
    # `coding.md` ships only `web-research`: naming a skill the bundle lacks
    # advertises one the catalog cannot show.
    for role, body in _every_body("coding"):
        assert "computer-gui" not in body, role
        assert "agent-communication" not in body, role


@pytest.mark.parametrize("style", ALL_BUNDLED_STYLES)
def test_computer_gui_skill_description_starts_with_its_read_trigger(style: str) -> None:
    # Regression: a description that only says what the skill covers reads as a
    # reference, so the model clicked first and read afterwards. The catalog
    # line itself must carry the "read BEFORE" trigger.
    assert _skill_description(style, "computer-gui").startswith("Read this BEFORE"), style


@pytest.mark.parametrize("style", AGENT_COMMUNICATION_BUNDLES)
def test_agent_communication_skill_description_starts_with_its_read_trigger(style: str) -> None:
    # Regression: a run composed `message insert` without the skill, and so
    # without its own session in the body or the literal reply command.
    assert _skill_description(style, "agent-communication").startswith("Read this BEFORE"), style


def _skill_description(style: str, name: str) -> str:
    """The frontmatter ``description`` of a bundled skill — the line the catalog lists."""

    match = re.search(r"(?m)^description: (.+)$", _skill(style, name))
    assert match, f"{style}/{name}: no description in the frontmatter"
    return match.group(1).strip()
