# Skills

Skills are **portable, project-shared context blocks** that a style's prompt advertises at runtime through the `{skills}` token. Unlike styles (which are per-installation and live in `~/.miniouto/`), skills live outside that tree, in one of **two default roots** — checked in this order, local first:

```
./skills/                                # project-local, relative to the directory
└── <skill-name>/                        #   you invoked miniouto from — FIRST
    └── SKILL.md

~/.agents/skills/                        # global, the Anthropic convention — SECOND
└── <skill-name>/
    └── SKILL.md
```

Both roots sit outside `~/.miniouto/`, so skills stay portable: a project can check its own `skills/` into version control next to the code it describes, and the global root keeps skills shared across every project and every other tool that follows the same convention.

A skill is a single directory containing one `SKILL.md` file. The directory name is the skill's identifier.

## Bundled per-style skills (a third kind of root)

Besides the two portable roots, every bundled style ships its own skill bundle under a **seeded root**:

```
src/miniouto/default_style/skills/<style>/<skill>/SKILL.md   # source — package data, ships with miniouto

~/.miniouto/skills/                                          # seed target — UNDER ~/.miniouto/
├── default-skills/skills/<skill>/SKILL.md                   # 2 skills
├── coding-skills/skills/<skill>/SKILL.md                    # 1
├── coding-work-skills/skills/<skill>/SKILL.md               # 19
├── coding-pro-skills/skills/<skill>/SKILL.md                # 17
├── coding-ultra-skills/skills/<skill>/SKILL.md              # 28
└── coding-simple-skills/skills/<skill>/SKILL.md             # 6
```

67 skills in total. That count covers the five original bundles; the sixth bundle (`coding-simple`) ships 6 more, for 73 skills across six bundles. They are **not part of the two default roots** (`miniouto skill list` does not show them), and nothing adds them to a catalog implicitly: a `{skills…}` token lists exactly the directories it names (`core/runtime.py:_resolve_skill_roots(arg)` takes no style), so a body reaches a bundle only by naming its root. A bundled style does that in its **Style skills** paragraph through the `{miniouto-home}` token, and places one single-root token per paragraph for the rest:

```
Style skills (this style's bundled methods):
{skills:{miniouto-home}/skills/<style>-skills/skills}

Project skills (project-local):
{skills:./skills}
{skills:./.agents/skills}

Global skills:
{skills:~/.agents/skills}
```

Each token renders a **plain list** — the `# Available Skills` header, its read-the-skill instruction, and one `- <name>: <description>` line per skill, with no path on the line because the root is single. The **Style / Project / Global structure is the body's own prose**: the titles, their order and their precedence live in the paragraphs, not in the catalog — the token never emits a section header or a priority note. The bundled styles do not use the bare `{skills}`: it would mean the two default roots only, and `./.agents/skills/` is not a default root — so they spell each root out, one per paragraph, and avoid the comma-separated multi-root spelling (allowed but discouraged; when used the first root leads and each entry names its root). A **custom style gets no bundle of its own**, so from a custom style the way to reach a bundled style's skills is to add the same `{skills:{miniouto-home}/skills/<style>-skills/skills}` paragraph. `{miniouto-home}` expands to `str(storage_paths.ROOT)` — the absolute `MINIOUTO_HOME` — at call time and BEFORE the `{skills…}` pass, so the token never hardcodes a path and no nested parsing is involved.

**Seeding policy.** `storage/paths.py` owns the mapping — `BUNDLED_SKILLS_DIR = BUNDLED_STYLE_DIR / "skills"` (source), `STYLE_SKILLS_DIR = ROOT / "skills"` (target) — and `ensure_dirs()` runs `_seed_bundled_skills()` on every CLI invocation:

- A bundled file is written only when it is **absent or its bytes differ** from the package copy, so an unchanged tree costs no writes (the same force-refresh policy as the bundled style files, and the reason a bundled skill must never be hand-edited — the next run overwrites it).
- **Supporting files** a `SKILL.md` references (anything else in the skill directory) are synced the same way.
- **A bundled style's seeded root MIRRORS its bundle**: a file is written when absent or when its bytes differ, and a skill directory or file the bundle no longer has is **removed** from `<style>-skills/skills/`. The mirror is scoped to a style the bundle defines; a root whose style it does not (`my-style-skills`, or anything else under `~/.miniouto/skills/`) is never read, written or pruned. To keep a skill of your own, put it under the project's `./skills/` or the global `~/.agents/skills/`, neither of which is under `~/.miniouto/`.
- Missing bundle directory or an OS error (e.g. read-only storage) is a silent no-op; `ensure_dirs()` must stay resilient.

Unlike the two portable roots, these **are** affected by `MINIOUTO_HOME` (they are seeded under `ROOT`), and the `{miniouto-home}` token a body names the root with is read at call time, so the spelled path follows a moved home. `miniouto skill list` reads the two default roots only, so it does not show them; `miniouto skill show <name>` **does** — `get_skill(name, style)` searches the style bundles first, then project, then global, so a name the catalog advertised is always showable by name. Which skills a role actually reads is decided by the style's triggers, not by the catalog alone: see `docs/styles.md` § *Bundled per-style skills*.
A skill is a single directory containing one `SKILL.md` file. The directory name is the skill's identifier.

### Two bundled skills worth knowing by name

Most bundled skills are one role's working method. Two are cross-cutting, and a reader of the style docs will meet them in every bundle that ships them:

- **`agent-communication`** (in the `coding-work`, `coding-pro`, `coding-ultra`, and `coding-simple` bundles) — the procedure for everything that is not *how to delegate* but *how to talk*: messaging a run in flight, a subagent asking or answering its parent, coordinating equal sessions, sibling runs under one parent, an external script — or arming a completion alarm for background work. Its one primitive is `miniouto message insert --session <name> [--kind user|alarm] [--source <label>]`, and the skill is read **before running it or before answering a message from another agent**. It now requires, for every message: the **sender's exact session, named in the body** (`From session my-session: …`) — a subagent cannot discover its parent's session and its parent cannot discover the subagent's, so a message without a return address can only be answered in a report nobody reads; the **recipient's session is known, never guessed** (the `--bg` acknowledgement's `Session:` line, the brief, or the peer's own message), because a wrong name creates a new inbox nobody drains and the command still exits 0; the **literal reply command** at the end of anything that needs an answer — `Reply with: miniouto message insert --session <your-session> --source <its label> "<answer>"` — and an explicit "no reply needed" on a message that does not; **answering through `miniouto message insert`, in the turn that read the question** — never only in a report, never by ending the turn — with a stable `--source` label; and the **alarm rule** — an insert never waits, never polls, and never sleeps; the writer works or ends the turn, and either the owner's loop or the insert's own spawned wake delivers the reply. No async job is left without an alarm: a notifier meant to wake a *later* turn must run detached, after the turn has released ownership.
- **`computer-gui`** (in the `default`, `coding-work`, `coding-pro`, `coding-ultra`, and `coding-simple` bundles) — the GUI-driving procedure for the `Computer` tool. It is read **before the first `Computer` action of a run**, and **whenever a GUI is being considered for something a command may already do**: the skill opens with the "is a GUI required at all?" judgment (the CLI wins whenever a command can do the job) and then covers the spawn → launch → screenshot → act loop, the screenshot-before-click rule, coordinates, multiple screens, browser isolation with a throwaway profile, a provider without vision, and cleanup. The bundle's `description` line carries that trigger, because the description is the only part of a skill the catalog shows.

The `description` line is what makes both reachable: the catalog lists only `name: description`, so a trigger that lives in a body paragraph and not in the description is a skill nobody opens. See `docs/styles.md` § *Alarm obligation guidance in bundled styles* for how the bodies point at them.

## `SKILL.md` format

```markdown
---
name: my-skill                # required
description: Short description of what this skill does and when to use it. Required.
license: Apache-2.0           # optional
allowed-tools: Bash,Write     # optional, comma-separated
hidden: false                 # optional, default false
---

# Body

The actual skill content goes here. This is the body the model reads on
demand — never injected into a prompt. The prompt only ever carries the
catalog entry (name + description) that the style's `{skills}` token
renders.
```

### Frontmatter

The frontmatter is parsed by `storage/skills.py:_parse_skill` using a regex-based extractor (not a YAML library — kept minimal to avoid pulling in `pyyaml`). Each key is on a single line:

```
key: value
```

Multi-line values are not supported.

| Key | Required | Type | Purpose |
|---|---|---|---|
| `name` | yes | str | Skill identifier (should match directory name). |
| `description` | yes | str | Shown in `miniouto skill list` and `miniouto skill show`. |
| `license` | no | str | SPDX identifier or similar. |
| `allowed-tools` | no | str (comma-separated) | Hint to the orchestrator about which tools this skill needs. |
| `hidden` | no | bool (`true`/`false`) | If `true`, the skill is **not listed** by the `{skills}` catalog and is **excluded from `skill list`**. (`skill show <name>` still works on a hidden skill by explicit name.) Only the literal string `"true"` sets the field — anything else (including `"True"`, `"1"`) is treated as `false`. |

If `name` or `description` is missing, the skill is skipped (parsed as `None`).

### Body

Free-form Markdown. This is the actual prompt content. Skills typically describe:
- A specific project's architecture and conventions.
- A workflow or methodology the agent should follow.
- A coding style guide.
- A list of allowed tools or commands.

## How skills reach the prompt

Skills are **lazy-loaded**, and nothing is added to a prompt implicitly any more: the catalog appears exactly where a style body places `{skills}` or `{skills:<dir>…}`, and it lists exactly the roots the token names. The roots come from `core/runtime.py:_resolve_skill_roots(arg)` — the token's argument list, or the two default roots for a bare `{skills}`; no style bundle is ever prepended — and `core/runtime.py:_skills_catalog(roots)` renders them:

```python
def _skills_catalog(roots: list[Path]) -> str:
    entries = [(skill, root) for root in roots for skill in skill_store.list_skills(root)]
    if not entries:
        return ""
    # "# Available Skills", a note that each skill lives in its own directory
    # (<root>/<name>/) and its SKILL.md should be read via Bash when a task
    # matches, then bare "- <name>: <description>" lines (root order, then
    # name); a single root carries no path, several roots name their root.
```

The prompt shape is therefore:

- a `# Available Skills` heading;
- a short instruction telling the model that each skill lives in its own directory (`<root>/<name>/`) and that it should read the SKILL.md (and the files it references) via Bash when a task matches, so skill instructions take precedence over the default workflow;
- one bare `- <name>: <description>` line per skill — **no section headers, no priority note**. With a single root the entries carry no path (the instruction already names the root); with several roots listed comma-separated each entry names the root it came from. A root that yields nothing visible is dropped from the catalog entirely.

The full SKILL.md body is NOT injected; the agent reads it on demand. If a body names no skills token, the model is told about no skills; if the roots yield nothing visible, the token expands to the empty string (no catalog block at all).

**Which directories are listed is the token's choice, nothing more.** `{skills}` (and `{skills:}`) reads the default roots — the invocation directory's `./skills/` **first**, then `~/.agents/skills` — so project-local skills take precedence and a name installed in both is listed twice, once with each root; `{skills:<dir>[,<dir>…]}` reads the named roots instead of the defaults — `~` is expanded, a relative path resolves against the directory miniouto was invoked from, missing or unreadable roots are skipped silently, and entries are ordered by root order then name (a name present in two roots is listed once per root). Listing several roots comma-separated is allowed but **discouraged** — one token per directory keeps each catalog a plain list under its own heading in the body — and when several are listed the first root leads. **Sections are the body's business, not the token's**: a style that wants Style / Project / Global groups writes those paragraphs itself and places one single-root token under each; the bundled styles do exactly that, reaching their own bundle with `{skills:{miniouto-home}/skills/<style>-skills/skills}` (see *Bundled per-style skills* above). The underlying `storage/skills.py:list_skills(directory)` takes that directory, with `None` meaning **both** default roots — `default_roots()` resolves them to `[<invocation cwd>/skills, SKILLS_DIR]`. See `docs/styles.md` § Dynamic tokens.

## CLI

```bash
miniouto skill list                  # list visible skills (hidden skills are EXCLUDED)
miniouto skill show my-skill         # print name/description/license/tools + body
```

`miniouto skill list` shows a rich table titled `Available Skills` with `Name | Description | Root` (description truncated to 80 chars + "…", root dimmed) over the merged local+global set, so a name installed in both shows twice with the root that resolved it. Hidden skills never appear in this list — to view one, call `skill show <name>` explicitly (which does not filter on `hidden`).

## Adding a skill

```bash
mkdir -p ~/.agents/skills/my-skill
$EDITOR ~/.agents/skills/my-skill/SKILL.md
```

That's it. The skill is picked up on the next `miniouto` invocation. No "install" step.

To check a skill into a project's git repo, put it in the project's `skills/` — a default root, so it is discovered with no extra wiring:

```bash
cd ~/projects/myproject
mkdir -p skills
cp -r ~/.agents/skills/my-skill skills/
git add skills
```

Anyone who clones that repo gets the skill the next time they run miniouto **from that project directory**. (`.agents/skills/` works too, named explicitly: `{skills:./.agents/skills}`.)

## Removing a skill

```bash
rm -rf ~/.agents/skills/my-skill     # global
rm -rf ./skills/my-skill             # project-local
```

Takes effect on the next chat turn.

## API reference (`storage/skills.py`)

```python
SKILLS_DIR = Path.home() / ".agents" / "skills"   # NOT under ~/.miniouto/

@dataclass
class Skill:
    name: str
    description: str
    content: str
    license: str | None = None
    allowed_tools: str | None = None
    hidden: bool = False
    directory: Path = SKILLS_DIR   # the root this entry was found under
```

| Function | Returns | Notes |
|---|---|---|
| `default_roots(cwd: Path \| None = None)` | `list[Path]` | the two default roots, LOCAL first: `[<cwd or INVOCATION_CWD>/skills, SKILLS_DIR]` |
| `list_skills(directory: Path \| None = None)` | `list[Skill]` | walks every subdir of each root, parses `SKILL.md`, **filters out hidden skills**, and stamps each `Skill.directory` with the root it came from. `None` = **both** default roots (local first, so a name in both lists twice); a named root is what a style's `{skills:<dir>}` token asks for and is read alone. A missing or unreadable root contributes nothing rather than raising |
| `bundled_roots(style: str \| None = None)` | `list[Path]` | the seeded per-style roots under `STYLE_SKILLS_DIR` — `[]` when that dir is missing. With `style`, that style's `<style>-skills/skills` root comes **first**, then every other `<name>-skills/skills` in alphabetical order. Read at call time, so it follows `MINIOUTO_HOME`. Not part of the default roots: `list_skills(None)` never sees them |
| `current_style_name()` | `str \| None` | `settings.style`, or `None` when unset — what `miniouto skill show` feeds `get_skill` so the configured style's bundle is searched first |
| `get_skill(name, *, style=None)` | `Skill \| None` | searches **bundle → project → global**: every `bundled_roots(style)` root (that style's bundle leading), then the two default roots local-first; the first `SKILL.md` found is parsed and returned with `Skill.directory` set to the root it came from. `style` only reorders the bundles — a name shipped by another style is still found |
| `get_skill_content(name, *, style=None)` | `str \| None` | shorthand for `get_skill(name, style=style).content` |
| `_parse_skill(path, directory=SKILLS_DIR)` | `Skill \| None` | internal: regex frontmatter parser |
| `_skills_in(root)` | `list[Skill]` | internal: the one-root walk `list_skills` fans out over |
| `_extract_field(frontmatter, field)` | `str \| None` | internal: single-line `key: value` extractor |

> **Note:** `storage/skills.py` is NOT re-exported in `storage/__init__.py`'s `__all__`. The `core` and `cli` layers import it directly via `from ..storage import skills as skill_store`. Don't add it to `__all__` without auditing the import sites first.

## Why skills live outside `~/.miniouto/`

Skills are intended to be:

- **Project-shared** — checked into a repo's `skills/` (a default root, discovered automatically) or `.agents/skills/` (named explicitly with `{skills:./.agents/skills}`) — see Adding a skill above.
- **Cross-installation** — the same skill works regardless of which machine or virtualenv you're running miniouto from.
- **Cross-tool** — `~/.agents/skills/` is the Anthropic skill convention; other tools (Claude Code, etc.) read from the same location.

The per-installation config (providers, styles, settings, sessions) lives in `~/.miniouto/` because it's environment-specific. Skills are content, not configuration.

**The one exception: the bundled per-style skills** (above) are seeded **under** `~/.miniouto/skills/<style>-skills/skills/`. They are not user content — they are shipped defaults that miniouto owns and force-refreshes, exactly like the bundled style files in `~/.miniouto/style/` — so they follow `MINIOUTO_HOME` with the rest of the installation. This does not change the rule for *your* skills: the two portable roots stay outside `~/.miniouto/`, and `list_skills(None)` never reads the seeded tree (the bundles reach the catalog only when a body names the root, `{skills:{miniouto-home}/skills/<style>-skills/skills}`, and `get_skill` through its own bundle search).
