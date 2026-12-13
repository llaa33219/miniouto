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
├── coding-work-skills/skills/<skill>/SKILL.md               # 18
├── coding-pro-skills/skills/<skill>/SKILL.md                # 16
└── coding-ultra-skills/skills/<skill>/SKILL.md              # 28
```

65 skills in total. They are **not part of the two default roots** (`miniouto skill list` does not show them), but they reach the catalog automatically: a `{skills…}` token **always leads with the current style's own bundle root** (`STYLE_SKILLS_DIR/<style>-skills/skills`, when it exists on disk — `core/runtime.py:_resolve_skill_roots(arg, style)`), so a bundled style never spells its own bundle path. Each bundled style writes its token as:

```
{skills:./skills,./.agents/skills,~/.agents/skills}
```

and the catalog that reaches the model is split into **three sections — Style / Project / Global**, in that precedence order: the bundle's skills come first (under a **Style skills** header that names the bundle root once), then the project-local and global ones, each entry a bare `- <name>: <description>` (no per-line path). The bundled styles do not use the bare `{skills}`: it would mean the bundle plus the two default roots only, and `./.agents/skills/` is not a default root — so they spell the three roots out, and the bundle is still added in front of them. A **custom style gets no bundle of its own**, so from a custom style the way to reach a bundled style's skills is to name that root explicitly (`{skills:~/.miniouto/skills/<style>-skills/skills,./skills,…}`), and the catalog files it under **Style skills** because of where it lives, not how it was spelled.

**Seeding policy.** `storage/paths.py` owns the mapping — `BUNDLED_SKILLS_DIR = BUNDLED_STYLE_DIR / "skills"` (source), `STYLE_SKILLS_DIR = ROOT / "skills"` (target) — and `ensure_dirs()` runs `_seed_bundled_skills()` on every CLI invocation:

- A bundled file is written only when it is **absent or its bytes differ** from the package copy, so an unchanged tree costs no writes (the same force-refresh policy as the bundled style files, and the reason a bundled skill must never be hand-edited — the next run overwrites it).
- **Supporting files** a `SKILL.md` references (anything else in the skill directory) are synced the same way.
- **User additions are preserved**: a skill directory you add under `<style>-skills/skills/`, or an extra file you put inside a bundled one, is never deleted — the seeder only adds and overwrites bundled names.
- Missing bundle directory or an OS error (e.g. read-only storage) is a silent no-op; `ensure_dirs()` must stay resilient.

Unlike the two portable roots, these **are** affected by `MINIOUTO_HOME` (they are seeded under `ROOT`), and the bundle root is read at call time so it follows a moved home. `miniouto skill list` reads the two default roots only, so it does not show them; `miniouto skill show <name>` **does** — `get_skill(name, style)` searches the style bundles first, then project, then global, so a name the catalog advertised is always showable by name. Which skills a role actually reads is decided by the style's triggers, not by the catalog alone: see `docs/styles.md` § *Bundled per-style skills*.
A skill is a single directory containing one `SKILL.md` file. The directory name is the skill's identifier.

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

Skills are **lazy-loaded**, and nothing is added to a prompt implicitly any more: the catalog appears exactly where a style body places `{skills}` or `{skills:<dir>…}`. The roots come from `core/runtime.py:_resolve_skill_roots(arg, style)` — the current style's bundle root first (when it exists on disk), then the token's argument list, or the two default roots for a bare `{skills}` — and `core/runtime.py:_skills_catalog(roots)` renders them:

```python
def _skills_catalog(roots: list[Path]) -> str:
    entries = [(skill, root) for root in roots for skill in skill_store.list_skills(root)]
    if not entries:
        return ""
    # "# Available Skills", a note that each skill lives in its own directory
    # (<root>/<name>/) and its SKILL.md should be read via Bash when a task
    # matches, plus a priority note (style → project → global); then one
    # "## <Section> (<subtitle>) — <root>/<name>/ …" header per NON-EMPTY
    # section (Style / Project / Global, roots classified by WHERE they live)
    # and bare "- <name>: <description>" lines under it (no per-line path).
```

The prompt shape is therefore:

- a `# Available Skills` heading;
- a short instruction telling the model that each skill lives in its own directory (`<root>/<name>/`) and that it should read the SKILL.md (and the files it references) via Bash when a task matches, so skill instructions take precedence over the default workflow;
- a one-line **priority note**: *Style skills first, then project, then global* — a name in several sections means read the style copy for this style's method, the project copy for project-specific work, the global one for general;
- one `## <Section> (<subtitle>) — <root>/<name>/ [or <root>/<name>/…]` header per **non-empty** section, in the order **Style skills → Project skills → Global skills**, each header naming that section's roots once;
- under each header, one bare `- <name>: <description>` line per skill — **no path on the entry line**; the section header is where the path lives. A section with no visible skill is omitted entirely.

The full SKILL.md body is NOT injected; the agent reads it on demand. If a body names no skills token, the model is told about no skills; if the roots yield nothing visible, the token expands to the empty string (no catalog block at all).

**Which directories are listed is the style's bundle first, then (by default) two roots, and beyond that the token's choice.** Every `{skills…}` token leads with the **current style's bundled root** (`STYLE_SKILLS_DIR/<style>-skills/skills`) when it exists on disk — added automatically by `_resolve_skill_roots(arg, style)`, never spelled in the body, and not duplicated when a body lists it itself. `{skills}` (and `{skills:}`) then reads the default roots — the invocation directory's `./skills/` **first**, then `~/.agents/skills` — so project-local skills take precedence and a name installed in both is listed twice, once under each root's section; `{skills:<dir>[,<dir>…]}` reads the named roots instead of the defaults — `~` is expanded, a relative path resolves against the directory miniouto was invoked from, missing or unreadable roots are skipped silently, and within a section entries are ordered by root order then name (a name present in two roots is listed in each section it lives in). The underlying `storage/skills.py:list_skills(directory)` takes that directory, with `None` meaning **both** default roots — `default_roots()` resolves them to `[<invocation cwd>/skills, SKILLS_DIR]`. See `docs/styles.md` § Dynamic tokens.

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

**The one exception: the bundled per-style skills** (above) are seeded **under** `~/.miniouto/skills/<style>-skills/skills/`. They are not user content — they are shipped defaults that miniouto owns and force-refreshes, exactly like the bundled style files in `~/.miniouto/style/` — so they follow `MINIOUTO_HOME` with the rest of the installation. This does not change the rule for *your* skills: the two portable roots stay outside `~/.miniouto/`, and `list_skills(None)` never reads the seeded tree (the bundles reach the catalog through the `{skills…}` token's automatic first root, and `get_skill` through its own bundle search).
