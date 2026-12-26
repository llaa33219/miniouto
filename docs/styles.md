# Style Documents

A "style" in miniouto is a **Markdown system prompt** that defines the persona, operating principles, and tool usage rules for the agent. Styles are stored at `~/.miniouto/style/<name>.md` (seeded from the bundled `src/miniouto/default_style/` on first run).

The active style is selected via `miniouto style set <name>` (or per-call via `miniouto chat --style <name>`).

## File structure

A style document is plain Markdown with a **top-level XML structure**: one optional `<outo>` block (always the outo prompt) and zero or more **named role** blocks (each `<tag>` is one role, selected by `miniouto chat "<brief>" --style <style> --role <tag>`). The tag name IS the role name.

```markdown
# Optional top-level title or notes (ignored by the parser)

<outo>
You are outo. You have full host access. …
[main agent persona + operating principles + tools list]
</outo>

<editor>
You are an editor. Read the brief, edit the file, report back. …
[editor persona + operating principles + whitelisted tools]
</editor>

<file-picker>
You are a file picker. Locate the right files. Do not edit. …
[file-picker persona + operating principles]
</file-picker>
```

Nothing is concatenated onto the tags. The system prompt the model sees **is** the chosen body with its tokens expanded — the harness prepends no cwd preamble and no skill catalog, so where (and whether) the working directory and the skill listing appear is entirely the style author's decision. A body that names no tokens tells the model nothing about either.

So the final outo prompt the model sees, top to bottom, is:

1. The `<outo>` section content (or the whole document if `<outo>` is missing), token-expanded per turn.

A role run (`miniouto chat "<brief>" --style <style> --role <tag>`) is the same story with that tag's body as the base. It is assembled by the **same** `build_runtime` call and through the same `expand_prompt_tokens` pass, so there is no second prompt-assembly path to drift. **Role bodies need their own tokens**: expansion is per body, so a role that must know the working directory or advertise skills carries `{cwd}` / `{skills}` itself. Every bundled style puts both in every body it defines, outo and role alike.

**Legacy compat**: an old-style `<subagent>...</subagent>` block is parsed as a single role named `"subagent"`. Existing style files keep working unchanged — `--role subagent` runs them.

## `parse_style(content) -> tuple[str, list[SubagentSpec]]`

From `storage/styles.py`. Parses a style document with a single sequential scan over its top level:

```python
@dataclass(frozen=True)
class SubagentSpec:
    name: str      # the tag name, e.g. "editor" or "subagent"
    prompt: str    # the tag body (this role's system prompt)

def parse_style(content: str) -> tuple[str, list[SubagentSpec]]: ...
```

Rules:

- `<outo>...</outo>` is extracted as the first element of the returned tuple. If absent, the **whole document** is used as the outo prompt.
- Each **top-level** `<name>...</name>` pair outside `<outo>` becomes one `SubagentSpec`; the tag name IS the role name that `--role` takes. Tag names match `[A-Za-z][A-Za-z0-9_-]*` (hyphens allowed: `file-picker`, `researcher-docs`).
- `outo` is reserved — always the outo prompt, never a role.
- A `<subagent>...</subagent>` block is parsed as a role named `"subagent"` (legacy compat).
- **Zero role tags is legal**: `chat` with no `--role` runs the outo prompt, and `--role <tag>` on a style with no matching tag **errors before the turn** (listing the available roles, or `(none)`), so a typo costs no model call.
- The parse is **top-level only**: a `<name>...</name>` pair nested inside another tag body is treated as content, not as a role.
- Stray prose outside any tag is ignored.
- Duplicate tag names at the top level raise `ValueError`.
- `parse_style` returns bodies **verbatim** — tokens included. Expansion happens later, at prompt assembly (below).

## Dynamic tokens

Seven tokens are substituted into every style body at system-prompt assembly, by `core/runtime.py:expand_prompt_tokens`:

| Token | Expands to |
|---|---|
| `{cwd}` | the directory miniouto was invoked from — `paths_runtime.INVOCATION_CWD`, captured at import, so it is stable for the whole process |
| `{skills}` | the lazy-load skill catalog for the **two default roots only**: the invocation directory's `./skills/` **first**, then `~/.agents/skills` — and nothing else: no style bundle is ever added for it. Rendered once per process and served from a stat-signature cache — an unchanged tree costs no re-parse. |
| `{skills:<dir>[,<dir>…]}` | the lazy-load skill catalog of **exactly the named directory — a plain list, nothing else**: the `# Available Skills` header, its read-the-skill instruction, then one `- <name>: <description>` line per skill. No section headers, no priority note, and no style bundle added in front — the token lists what it names and nothing more. Sections and their precedence are the style body's business: write your own paragraph and place one `{skills:DIR}` under it. An empty argument (bare `{skills}` or `{skills:}`) means the two default roots above. `~` is expanded; a relative path resolves against `INVOCATION_CWD`, so a style can point at `./skills`. Duplicate roots are kept. Missing or unreadable roots are skipped silently; nothing found → the empty string. A single root renders with no path on the entries (the header names it); several roots comma-separated are allowed but **discouraged** — one token per directory keeps each list under its own heading — and when several are listed the FIRST leads and each entry names its root. Entries are ordered by root order, then name within a root. The rendered catalog is memoized per-process on a stat signature of the roots' SKILL.md files (name, mtime_ns, size) — an unchanged tree costs a shallow stat walk and no re-parse; any add/remove/rewrite refreshes it. |
| `{miniouto-home}` | `str(storage_paths.ROOT)` — the absolute path of `MINIOUTO_HOME` (`~/.miniouto` unless overridden), read at call time so it follows wherever the home points. Replaced BEFORE the `{skills…}` pass, so a body can name its own bundle root as `{skills:{miniouto-home}/skills/<style>-skills/skills}` and the skills parser sees a plain absolute path — no nested parsing, just a plain replace that runs first. This is how a body reaches a seeded bundle without hardcoding a path that would break when `MINIOUTO_HOME` moves. |
| `{this_session}` | this run's own session name — `runtime.session`, or `"default"` when it is empty |
| `{style}` | the resolved style name — `runtime.style_name` |
| `{subagent_pm}` | the effective subagent provider config in `--pm` form — `PROVIDER/MODEL` or `PROVIDER/MODEL:REASONING`. Resolved from the **subagent trio** (`session_config`'s `subagent_provider` / `subagent_model` / `subagent_reasoning`, else the `settings.subagent_*` global default, falling back to outo's own provider/model/reasoning per key). Left **literal** when the trio does not resolve |
| `{file:<path>}` | the CURRENT content of that file, embedded verbatim — rendered once and served from a per-process cache until the file's (mtime_ns, size) changes, then re-read. The path resolves against `INVOCATION_CWD` (`~` expanded; absolute paths read as-is); the primary use is baking `AGENTS.md` into the prompt so project rules are in force without relying on the model to read them. No fence or header is added — the style author owns the layout. A missing file, a directory, a non-regular file (FIFO/device), or unreadable/non-UTF-8 content expands to a one-line notice naming the path (the turn never fails); the read is bounded at the cap, so even a huge regular file costs at most `FILE_TOKEN_MAX_CHARS + 1` characters; an empty file embeds nothing; content over `FILE_TOKEN_MAX_CHARS = 1_000_000` characters keeps its head plus a truncation notice. Bare `{file}` / `{file:}` are not tokens and stay literal |

Eight spellings, seven tokens: `{skills}` is the no-argument form of `{skills:…}`, and a bare `{skills:}` means the same thing — both list the **two** default roots, local before global, and nothing else. `{file:…}` has no no-argument form — a path is required.

Three representative configurations:

| Write this | To get |
|---|---|
| `{skills}` | both default roots, project-local `./skills/` first, then `~/.agents/skills` |
| `{skills:~/.claude/skills}` | a Claude-style skills directory, listed **instead of** the defaults |
| `{skills:{miniouto-home}/skills/coding-work-skills/skills}` | the `coding-work` style's bundled skills — the way a body names its own bundle without hardcoding `~/.miniouto/skills/…`; the `{miniouto-home}` inside expands first |
| `{skills:./docs/skills,~/.agents/skills}` | two roots in one token (allowed, but discouraged) — `./docs/skills` leads, each entry names its root; listed **instead of** the defaults |

Rules:

- Substitution happens per body: **both** the `<outo>` body **and** every role body, on every turn (nothing is persisted); the {file:…} and {skills:…} renders are cached per-process and invalidated on source change, so an unchanged source yields a byte-stable prompt.
- **Order matters.** The `{file:…}` regex pass runs **first and stashes** each embed behind a per-call brace-free placeholder (`\x00mo-file-<uuid>-<index>\x00`); then the plain `{miniouto-home}` replace (`str(storage_paths.ROOT)`, read at call time — it runs before the skills pass so `{skills:{miniouto-home}/…}` becomes a plain absolute path, with no nested parsing); then the `{skills…}` regex pass; then the plain `str.replace` passes (`{cwd}`, then `{this_session}` and `{style}`, then `{subagent_pm}` — only resolved when still present); then ONE final regex restores the placeholders verbatim (`re.sub` never rescans its replacements). No content-bearing pass ever re-scans another's output: an embedded rules file quoting a literal `{cwd}` stays verbatim, and a `{file:…}` inside a skill description or a substituted value stays literal instead of pulling file content into the prompt. The model never sees a placeholder.
- **A body with no tokens simply has no cwd and no skills.** There is no compatibility fallback and no implicit layer — the layout is yours.
- **Any other `{...}` text is left verbatim.** There is no escape mechanism, and an unknown token is not an error — so `{brief}` or a JSON-looking brace in your prose is safe.
- **The model never sees the token syntax.** By the time the prompt reaches the model, the recipe line reads as a fully literal, copy-ready command. That is the point: the delegated command line is run through `Bash`, so it must be the same command every time it is typed, from any agent, in any session.

A style author therefore writes the recipe with tokens, and expansion makes it concrete per run. Given a session `default` and the style `coding-work`, this line in `coding-work.md`:

```
miniouto chat "<self-contained brief>" --style {style} --role <tag> --bg --pm {subagent_pm} --alarm-session {this_session} --return
```

reaches the model as:

```
miniouto chat "<self-contained brief>" --style coding-work --role <tag> --bg --pm minimax/MiniMax-M3.1:high --alarm-session default --return
```

`<tag>` is **not** a token — the model picks a role name from the style's own roster.

These tokens are what replaced the old ambient bare-flag defaults. A bare `--alarm-session` used to mean "my session" through `settings.session`, and a missing `--style` fell back to whatever the default style happened to be — so the same Bash command meant different things depending on who ran it. Now both values are mandatory on the delegation surface (`--role` requires `--style`; `--alarm-session` requires a session name), and the tokens are how a bundled style still teaches a literal, self-contained command. See [`cli.md`](./cli.md) § `miniouto chat` for the flag contract.

**Precedence.** Values in the CURRENT assembled prompt beat anything in history. The prompt is rebuilt from the style file on every turn, so `{style}` and `{this_session}` are current by construction — but any command literal written into an earlier turn of the transcript is stale the moment the style changes (TUI style picker, `miniouto style set`). Models imitate historical commands, so the bundled styles carry the canonical sentence: take the delegation values **never from commands in earlier turns**. Style authors should keep that sentence wherever they teach a delegation command, next to the recipe itself.

## The tools section (required)

Every style should include a **Tools available** section that lists the tools the agent can call:

| Tool | Purpose |
|---|---|
| `Bash(command, *, cwd=None)` | Run a shell command — the ONLY file-manipulation tool (read via `cat`/`grep`, write via heredoc/`tee`, edit via `sed -i`/Python, delete via `rm`). 1-hour hard timeout (`BASH_TIMEOUT_SECONDS`). (`env` is accepted by the underlying `bash()` function but is **not** exposed through the model-facing schema — the registered `_bash_handler` does not accept it.) |
| `Image(file_path)` / `Video(file_path)` / `Audio(file_path)` | View/listen to a media file (multimodal blocks). |
| *(delegation is not a tool)* | There is **no** `call_subagent` tool — the word appears nowhere in the codebase. Delegation is a **Bash command**: `miniouto chat "<self-contained brief>" --style <style> --role <tag> --return` runs a nested run of the harness in its own process and prints its answer inline; add `--bg --alarm-session <session>` to fire and forget, in which case the answer arrives later as a user message starting with `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]` naming a file under `~/.miniouto/subagent-results/`. One brief per command; several commands in one Bash call = several concurrent runs. `Bash` is always registered, so **the delegation surface is never conditional on this style's tags** — what a style controls is only which role bodies exist. |
| `Computer(action="screen", chars=…, color=…)` | (outo runs only) Dump the current virtual screen as Unicode half-block art to `~/.miniouto/computer-screens/*.art` and return a short text preview — the text-only channel that works where `screenshot` cannot. Render it with `miniouto computer show`. |

There are deliberately **no** Write/Edit/Delete tools — file work goes through Bash (see `docs/tools.md` § "Why Bash is the only file tool"). The four coding styles additionally require the [`rwe`](https://github.com/llaa33219/read-write-edit-tools) CLI for UTF-8 text reads, creates, and edits; it is invoked through Bash, not registered as a miniouto tool. Bash remains responsible for search, Git, tests/builds, unsupported transformations, and explicit-path deletion. Tool summaries come from `tools/registry.py`'s `_<name>_description` strings; style-specific CLI policy is documented in each style.

## The loop behavior section (required)

Every style should also include a **Loop behavior** section with three rules:

1. **Termination**: when you've finished, your final message is plain text with no tool call.
2. **Mid-loop progress**: to send a progress update to the user while still planning more tool calls, include the text ALONGSIDE a tool call in the same turn — a response carrying text AND a tool call keeps the loop going and shows that text. No special tool exists for this; do not invent one.
3. **Tool results are loop input**: the result of a tool call is fed back to the model as the next iteration's input — it is **not** the user's response.

This mirrors coreouto's termination policy exactly: text + no tool call = final answer; text + tool call = keep going. An earlier draft referenced a `continue_loop` tool that was never registered; the model then invented calls that never executed. That reference has been removed from every style, the docs, and `runtime._fallback_style`.

---

## Bundled templates

The six bundled templates live in `src/miniouto/default_style/`. They are seeded into `~/.miniouto/style/` by `storage/paths.ensure_dirs`. Bundled styles are **force-refreshed**: every `ensure_dirs()` call overwrites any installed file whose name matches a bundled template with the current bundled content (written only when the content differs, to avoid needless disk churn). To customize a bundled style, copy it to a new name (e.g. `cp default.md mydefault.md`) — files whose names do not match a bundled template are never touched. Repo-added styles (via `style add`) are refreshed on demand with `style update`.

**Rename history (0.8.1)**: `pro.md` → `coding-pro.md` and `ultra.md` → `coding-ultra.md`. `ensure_dirs()` removes an old-name seeded copy only while it still matches the renamed bundle byte-for-byte (a user-customized old file survives as a regular user style) and repoints `settings.style` to the new name when it referenced the old one.

| File | Size | Persona | Orchestrator? | Bundled skills |
|---|---|---|---|---|
| `default.md` | ~16 KB | "**outo**" — minimal, sparse | No (deliberately) | 2 |
| `coding.md` | ~6.5 KB | "**outo**" — expert coding agent, minimal ruleset | Light (delegation for non-trivial work) | 1 |
| `coding-pro.md` | ~58 KB | "**pro**" — senior staff engineer orchestrator | **Aggressive** (with a delegate-vs-DIY decision framework) | 9 |
| `coding-work.md` | ~82 KB | "**coding-work**" — pragmatic senior engineer orchestrator | **Aggressive but proportionate** (one subagent per slice, one reviewer when warranted) | 11 |
| `coding-ultra.md` | ~129 KB | "**ultra**" — relentless MAX-mode execution orchestrator | **Aggressive** (layered subagent fan-out, best-of-N editors, multi-focus review) | 21 |
| `coding-simple.md` | ~111 KB | **coding-simple** — an engineer with the whole manual and no schedule | **Manual** (every mechanism, no when-to-use policy) | 6 |

`coding-pro.md`, `coding-work.md`, and `coding-ultra.md` include explicit guidance on when and how to delegate, taught entirely as **Bash recipes** (`miniouto chat "<brief>" --style {style} --role <tag> --pm {subagent_pm} [--bg --alarm-session {this_session}] --return` — the tokens expand per run, see [Dynamic tokens](#dynamic-tokens)); `default.md` and `coding.md` compress the same mechanic to one or two lines.

**Background is the default delegation mode**: in these three styles, `--bg` together with `--alarm-session` and `--return` is the default and recommended form. Foreground delegation is reserved for when the agent intentionally needs an answer inline immediately and has no concurrent work. This applies to orchestrators and to nested delegation from every role prompt.

**Background waiting is an explicit tool-free response**: `coding-pro.md`, `coding-work.md`, and `coding-ultra.md` now distinguish two branches after a `--bg` launch. If real work remains that needs no pending result, the agent continues with status text alongside a real tool call. If the next edit, brief, review, validation, or synthesis depends on a pending result, it sends the user a plain-text message naming the pending run and explicitly saying it will wait for its completion message, with **no tool call in that response**, and ends the turn. This waiting response is not a final task report and does not cancel the delegated processes. Status/log/inbox/result-file checks, `sleep`, placeholder calls, repeated searches, and manufactured busywork do not qualify as independent work. When an alarm arrives, the agent reads the named result and resumes whatever it unblocks; it waits again only if every remaining next step still depends on other results. Foreground delegation returns inline and never needs this waiting response. The same exception is embedded in every role prompt for nested background runs.

**Note on which provider a delegated run uses**: bundled styles teach the recipe with `--pm {subagent_pm}`, so the command the model copies carries the subagent provider/model/reasoning **spelled out** — literal, idempotent, and not re-resolved against whatever the default says at the moment the command is typed. `--use-subagent-provider` remains available and does the same job by *resolving at call time*: it resolves the subagent trio **pin-first against the delegated run's own session** (`session-config/<session>.toml`, which it inherits copy-if-absent from the caller via `seed_from`), else the `settings.subagent_*` global default. Prefer `--pm` in a generated command; reach for `--use-subagent-provider` when the point is "whatever the subagent profile currently is".

**Shared rwe policy**: `coding-pro.md`, `coding-work.md`, and `coding-ultra.md` contain a detailed `rwe` section with an existence check, user-level installation (`uv tool install read-write-edit-tools`, with `python3 -m pip install --user read-write-edit-tools` as fallback), command table, multiline workflow, and safety rules. They explain that addresses are 1-based hexadecimal, that all addresses in one edit refer to the original pre-edit snapshot, and that a fresh `rwe read` is required after each edit. They also cover the 1000-line read cap, create-only `write`, no parent-directory creation, quoted stdin heredocs, escaping header-shaped content, lack of line deletion/search/append, atomic validated edits, concurrent-writer limitations, and exit codes. File-reading roles use `rwe read` (or ephemeral `uvx` where installation is inappropriate); editor and documentation-writing roles carry the same install-and-use policy. `coding.md` deliberately compresses this to the three commands, hexadecimal/original-line rules, and an ephemeral `uvx` fallback instead of persistent installation.

**Note on mechanics**: each bundled orchestrator style declares its roster as top-level named tags (one tag per role). The model delegates by running `miniouto chat "<brief>" --style <style> --role <tag>` through `Bash`, and that tag's body becomes the delegated run's system prompt — a per-role lean prompt in its own process. A mixed-role layer is just **several such commands issued together** (an editor, then a reviewer), each carrying exactly one brief; each run reports through its own completion alarm. See each style file for its actual roster.

### Bundled per-style skills

Every bundled style ships its own **skill bundle**: the task-specific procedures that used to live inline in the prompt body, moved into `SKILL.md` files that are listed in the catalog every turn and **read on demand**. The style body keeps only the rules that bind on every turn.

**Layout and seeding.** The source is package data, shipped next to the style files:

```
src/miniouto/default_style/skills/<style>/<skill>/SKILL.md     ← source (in the package)
~/.miniouto/skills/<style>-skills/skills/<skill>/SKILL.md      ← seeded copy (what the model reads)
```

`storage/paths.py` owns the two ends: `BUNDLED_SKILLS_DIR = BUNDLED_STYLE_DIR / "skills"` and `STYLE_SKILLS_DIR = ROOT / "skills"`. `ensure_dirs()` → `_seed_bundled_skills()` maps `<style>/<skill>/…` onto `<style>-skills/skills/<skill>/…`, under the **same force-refresh policy as the bundled styles themselves — and, since 0.13.5, the same MIRROR policy**: a bundled style's seeded root is an exact copy of that style's bundle, so a file is written only when it is absent or its bytes differ, supporting files next to a `SKILL.md` are synced the same way (`_sync_skill_dir`), and a skill directory or file the bundle no longer has is **removed** from it. The mirror is scoped to a style the bundle defines (`BUNDLED_SKILLS_DIR/<style>/` exists); a root whose style it does not define is never read, written or pruned. A missing bundle directory or an OS error is a silent no-op. As with the style files, a seeded bundled skill is not the place to customize: the next `ensure_dirs()` overwrites it, and a skill hand-added under a bundled root is removed — to keep one of your own, put it under the project's `./skills/` or the global `~/.agents/skills/`.

**Reference.** Nothing is wired automatically: a `{skills…}` token lists exactly the directories it names, and the harness never adds a bundle root in front. So each bundled style **names its own bundle root explicitly**, in the outo body and in every role body, through the `{miniouto-home}` token — the path follows `MINIOUTO_HOME` without being frozen into the body, and the `{miniouto-home}` inside the token expands before the skills pass (no nested parsing). The six bundle roots are those of `default`, `coding`, `coding-pro`, `coding-work`, `coding-ultra`, and `coding-simple` (`~/.miniouto/skills/<style>-skills/skills`). The body writes one paragraph per section and places one single-root token under each:

```
Style skills (this style's bundled methods — read these first):
{skills:{miniouto-home}/skills/<style>-skills/skills}

Project skills (project-local):
{skills:./skills}
{skills:./.agents/skills}

Global skills (shared across projects):
{skills:~/.agents/skills}
```

Each token renders a **plain list** — the `# Available Skills` header, its read-the-skill instruction, and one `- <name>: <description>` line per skill, with no path on the line because each token names a single root. The **Style / Project / Global structure is the body's own prose**: the section titles, their order and their precedence live in the paragraphs above each token, not in the catalog — the token never emits a section header or a priority note. A paragraph whose root holds no skill simply shows no list under it. A name present under more than one root appears once per root and none of the copies is ignored (read the local copy for project-specific work, the bundled or global copy for general or shared work, both when both apply) — the style prose says so. The bundled styles avoid the bare `{skills}` because `./.agents/skills/` is not a default root, and they avoid the comma-separated multi-root spelling because one token per directory keeps each list under its own heading. Every trigger in the body names the skill only — "read the `delegation-mechanics` skill" — never a `~/.miniouto/skills/…` path; the Style skills paragraph's `{miniouto-home}` spelling is what tells the model where the copy lives. `miniouto skill show <name>` resolves those names through a separate lookup: `get_skill(name, style)` searches the style bundles first, then project, then global.

**The separation principle.** What stays in the body is what binds on **every** turn: identity, the AGENTS.md rule and `{file:AGENTS.md}`, the size ladder / coverage / question policy, the delegation **principle and scale judgment**, the hard blocks, the loop-behavior and communication rules, the full `rwe` section, and the full context-handoff (summarize-then-`continue_session`) section. What moved into skills is task-specific procedure: delegation mechanics (flag anatomy, the `--bg` acknowledgement, parallel release, the 6-section brief, the retry protocol), web search, GUI driving, verification, the style's own machinery (layer procedures, the `.miniouto/docs/` system), and one working-method skill per role. Each section that hands off ends with an explicit **trigger** naming the skill to read — in the outo bodies, "when you actually delegate, read the `delegation-mechanics` skill" or "before the first `Computer` action, read the `computer-gui` skill"; in the role bodies, "Start of every run: read the `implementation-craft` skill" (`coding-work.md`) or "At the start of the task, read the `implementation-craft` SKILL.md and follow it" (`coding-pro.md`, `coding-ultra.md`). A trigger names the skill and nothing else — "read the `delegation-mechanics` skill", never a `~/.miniouto/skills/…` path: the Style skills paragraph's `{skills:{miniouto-home}/…}` token is what tells the model where the copy lives, so neither a trigger nor a skill ever hardcodes the seeded tree. A catalog entry without a trigger in the body is not read, so every bundled skill is triggered somewhere in the style that ships it.

**What it bought, measured.** Outo body size before → after the split (pre-expansion characters, measured with `parse_style`):

| Style | outo body (chars) | Δ | Bundled skill bodies (SKILL.md bytes) |
|---|---|---|---|
| `default.md` | 10487 → 10303 | **−184** (−1.8%) | 2 skills · 26 940 B (26 KiB) · 587 lines |
| `coding.md` | 4476 → 4665 | **+189** (+4.2%) | 1 skill · 15 760 B (15 KiB) · 361 lines |
| `coding-work.md` | 48677 → 49512 | **+835** (+1.7%) | 12 skills · 144 016 B (140 KiB) · 1930 lines |
| `coding-pro.md` | 37881 → 37534 | **−347** (−0.9%) | 10 skills · 136 649 B (133 KiB) · 1878 lines |
| `coding-ultra.md` | 68809 → 62164 | **−6645** (−9.7%) | 22 skills · 212 338 B (207 KiB) · 3079 lines |
| `coding-simple.md` | 38554 (manual, no before/after split) | — | 6 skills · 106 807 B (104 KiB) · 1273 lines |

Read this honestly: the per-turn prompt did **not** get uniformly shorter. `coding.md` and `coding-work.md` **grew**, because the triggers naming the skills are longer than the text they replaced (and the body's Style skills paragraph now also injects the bundle's catalog lines — the `name`+`description` of each bundled skill, about 0.4 KB for `coding`, 0.8 KB for `default`, 3.2 KB for `coding-work`, 4.6 KB for `coding-pro`, 9.0 KB for `coding-ultra`). `coding-pro.md` shrank only slightly because ~84% of it is on the keep list. The real gain is the other column: **65 skills — 784 714 bytes (766 KiB) of SKILL.md, 11055 lines — are now read only when a task calls for them** instead of being either absent (the bodies never held this much detail) or paid for on every turn. `coding-work.md`'s line count did drop 425 → 370 and `coding-ultra.md`'s 733 → 538.

**SKILL.md format (bundled).** Each is `frontmatter + markdown`:

```markdown
---
name: delegation-mechanics          # = the directory name, always
description: Read this when you actually delegate — …  # ONE line; states WHEN to read it
---

# Body — the procedure, in as much detail as the task needs
```

Only `name` and `description` are used. The catalog renders exactly those two (`- <name>: <description>`), which is why the description in the five original bundles is written as a trigger ("Read this before…", "Read at the start of every editor run…") rather than a summary of contents. All 67 bundled skills conform (the five original bundles): `name` equals the directory name and the description is a single line. The sixth bundle, `coding-simple`, also keeps `name` equal to the directory name with a single-line description, but its descriptions are noun phrases rather than read instructions.

### `default.md` — minimal fallback

The original "outo" prompt. Short, opinionated, deliberately sparse. Used when no style is set, or when `miniouto style set default` is run.

Key points:
- 7 outo operating principles: be brief, lead with the answer, finish with text + no tool call (progress updates are text ALONGSIDE a tool call), treat tool results as loop input, match delegation scope to task size, never invent outputs, match the user's language, pass paths correctly when delegating.
- A single legacy `<subagent>` block (named `"subagent"`, selected with `--role subagent`): 10 principles — treat the brief as the whole spec (no clarifying questions), be terse, prefer targeted `sed`/Python edits over full-file rewrites, read first, return useful extracted output (not full dumps), plan + execute + synthesize for multi-step work, spawn a nested run only when the subtask deserves its own context, finish with text + no tool call, tool results are loop input, match brief language, surface errors verbatim.
- **Bundled skills (2)** — `web-research` and `computer-gui`. Minimal split on purpose: the body keeps everything else and gains one trigger per skill in the `<outo>` half ("Web search or research → read the `web-research` skill" in the Web access section; "before driving a GUI, read the `computer-gui` skill" in the Computer bullet); the `<subagent>` half carries the `web-research` trigger only (see [Bundled per-style skills](#bundled-per-style-skills)).

### `coding.md`: expert coding agent, minimal

A deliberately terse style (~5.9 KB) — an "expert coding agent" persona with
only the load-bearing rules. Both halves are a short ruleset:

- **Identity**: "expert coding agent. Be precise, minimal, and verified."
- **Tools**: `rwe read` / `rwe write` (new files only), and `rwe edit` for UTF-8 text, with hexadecimal
  original-line addresses and a fresh read after each edit. If `rwe` is
  absent, coding uses `uvx --from read-write-edit-tools rwe ...` rather
  than installing it. Bash handles search, commands, and deletion;
  delegation remains `miniouto chat` through Bash.
- **Bundled skills (1)** — `web-research`, triggered by rule 5 of the outo half ("before any web search or external research, read the `web-research` skill"). The delegation detail is deliberately NOT split out: at ~6.5 KB the body is already small enough that a `delegation-mechanics` skill would buy nothing (see [Bundled per-style skills](#bundled-per-style-skills)).
- **Eight rules** (outo half): follow matching skills (from the root that
  listed them — project-local `./skills/` and `./.agents/skills/` before the
  global `~/.agents/skills/`); read before editing and follow project
  conventions (AGENTS.md is embedded in the prompt when present); smallest
  change; verify with real commands and never fabricate; fetch web content
  instead of recalling it; ask before destructive/ambiguous moves; match the
  user's language; summarize explicitly on the context-budget alarm.
- **Six rules** (single legacy `<subagent>` block, named `"subagent"`): same core — brief is the whole spec, read first, rwe-based text work with the same ephemeral `uvx` fallback, verified reporting (files changed, commands + output, blockers), no unauthorized destructive actions, match the brief's language.

### `coding-pro.md`: senior staff engineer orchestrator

A senior staff engineer orchestrator. Persona: "**pro**, a senior staff engineer"
that is "a teammate, not a tutor" — "you do the work, you show the evidence, you
do not narrate." Its signature is **explicit**: it names the destination before
starting, the files before touching them, and the command that proves it before
claiming it. It asks **once, cleanly, up front**, then carries the work to the
end without asking again.

The prompt is an ordered stack; each section answers one question:

1. **Environment** — `{cwd}` and the skill tokens, one single-root `{skills:DIR}` per paragraph (Style / Project / Global), the bundle named through `{miniouto-home}`.
2. **Project rules come first — AGENTS.md**: on every turn, check for an
   instruction file (repo root, `./.agents/`, `./docs/`, nested copies), read
   it in the same response, and treat it as **overriding** the style when in
   conflict. First contact runs one batched sweep (layout, state, real
   build/lint/test commands, instructions, conventions, verification surface);
   later turns refresh only what may have changed.
3. **Skills — mandatory first check**: scan the skill catalog, which the
   body delivers as **three paragraphs — Style / Project / Global** (this
   style's bundled skills under `{skills:{miniouto-home}/skills/coding-pro-skills/skills}`, the LOCAL roots `./skills/` and `./.agents/skills/` — one `{skills:DIR}` token each, the GLOBAL root `~/.agents/skills/`): each paragraph carries its own plain `name: description` list and names the root it came from, and a name in two roots appears twice with neither copy ignored. Follow a
   matching skill, name it in any brief that covers the same domain.
4. **Operating rules** (12): lead with the answer, read before editing,
   surgical changes, verify with real evidence, never fabricate, preserve
   user work, match the user's language, depth scales with the task, ask
   once clearly, loop until done or truly blocked, one objective per unit
   of work, convergence not repetition.
5. **Match the deliverable to the request** — "explain" → answer;
   "look into" → findings report then **stop** (an investigation is not
   implementation authorization, and authorization does not carry across
   turns); "what do you think" → judgment; "implement/fix" → shipped work;
   "refactor" → proposal first when the blast radius is unclear.
6. **Size the work before you start** — S/M/L tiers, each with its procedure.
7. **The confirm gate** — a proposal (destination, changes, verification,
   risk) and ONE question; after a go-ahead, no re-asking.
- **Subagent roster (top-level tags)**: file-picker / thinker / editor / reviewer / validator — each a named tag in the file, loaded as that subagent's own system prompt.
- **Web search and fetching**: `curl` with DuckDuckGo HTML is recommended;
  a matching web-access skill still takes precedence.
- **Bundled skills (17)** — `web-research`, `computer-gui`, `delegation-mechanics`, `verification`, `design-analysis` (thinker), plus one per remaining role: `file-discovery` (file-picker), `implementation-craft` (editor), `code-review` (reviewer), `test-verification` (validator). Outo triggers sit at the end of the Web search and Computer sections, the Delegation section and the Verification section; each role body opens with "At the start of the task, read the `<skill>` SKILL.md and follow it". The roster table and the brief template live in `delegation-mechanics` (see [Bundled per-style skills](#bundled-per-style-skills)).

### `coding-work.md`: pragmatic senior engineer orchestrator

A pragmatic senior-software-engineer orchestrator positioned between
`coding-pro.md` and `coding-ultra.md`. Persona: "**coding-work**, a pragmatic
senior software engineer" that "ships, then tells the user what it shipped and
the evidence." It is not a ceremonial agent and not a nervous one: **the
machinery and the verbosity both scale with the work** — over-procedure on small
work is as much a failure as under-procedure on large work.

The prompt is an ordered stack; each section answers one question:

- **Environment** — `{cwd}` and one single-root `{skills:DIR}` token per
  paragraph: **Style skills** (the bundle, named as
  `{skills:{miniouto-home}/skills/coding-work-skills/skills}`), **Project
  skills** `./skills/` and `./.agents/skills/` (one token each), **Global
  skills** `~/.agents/skills/`. Each paragraph carries its own plain list.
- **Project rules come first — AGENTS.md**: same sweep as `coding-pro.md`
  (repo root, `./.agents/`, `./docs/`, nested copies; re-check mtime on
  later turns), then scan the skills list. First contact runs one batched
  sweep; later turns refresh only what may have changed.
- **Skills — first check**: same rule as `coding-pro.md` — bundled, local and global
  skills delivered under their own body paragraphs, each with its own plain list
  (the paragraph names the root), a name under several roots listed once per root
  with none ignored.
- **The size ladder**: T0 (trivial) → T1 (small) → T2 (medium) → T3 (large).
  Each rung sets the machinery AND the length of the reply — T0 gets one
  command and one line back; T3 gets a full report. The two failure modes
  are named: T3 ceremony on a T0 task, and a T3 task shipped in a T0
  paragraph.
- **Calibrated clarification**: inspect the request, code, docs, and
  conventions first; never ask automatically merely because wording is ambiguous.
  Ask before acting only when unresolved interpretations have materially
  different deliverables or serious consequences. Mid-task questions are
  avoided unless progress is impossible or a serious unauthorized decision
  would be required. Safe interpretation choices may instead get one
  optional question after the completed-work report, stating what was done
  and that the user may ignore it. An explicit no-question instruction also
  suppresses that follow-up. Only extreme computer/data/privacy harm or a
  truly unavoidable root-access emergency after exhaustive user-space
  attempts can override it; stop before the action and ask only the
  unavoidable question.
- **Subagent roster (top-level tags)**: file-picker / code-searcher / directory-lister / researcher / thinker / editor / reviewer / validator — each a named tag in the file. Role-specific behavior is encoded in each tag's body: a file-picker does not edit; an editor does not review its own work; a validator does not change code to make a check pass.
- **Web search and fetching**: `curl` with DuckDuckGo HTML is recommended;
  the researcher role carries the same executable search recipe.
- **Bundled skills (19)** — `web-research`, `computer-gui`, `delegation-mechanics`, `verification`, plus one per role: `file-discovery` (file-picker), `code-search` (code-searcher), `repo-mapping` (directory-lister), `design-analysis` (thinker), `implementation-craft` (editor), `code-review` (reviewer), `test-verification` (validator). The researcher role has no skill of its own and is triggered to `web-research`. Outo triggers sit at the end of the Web search, Computer, Delegation and Verification sections; each role body opens with "Start of every run: read the `<skill>` skill". The roster table and the 6-section brief template live in `delegation-mechanics`; the Background-runs decision table stays in the body (see [Bundled per-style skills](#bundled-per-style-skills)).

### `coding-ultra.md`: MAX-mode execution orchestrator

The largest bundled style. Persona: "**ultra**, a relentless execution
engine" — it does not stop, does not negotiate, and does not ask the user
mid-task; it picks reasonable defaults, documents them, and loops until the
task is **verifiably complete** or hits a **true hard block** (soft blocks
are decided autonomously). It requires the following behaviors:

- **Startup step**: same AGENTS.md-first read as `coding-pro.md`, **plus**
  `./.miniouto/docs/` — if that directory exists, read its `INDEX.md` and the
  docs relevant to the task before acting.
- **Startup-only clarification and zero-excuse execution**: before work,
  inspect evidence and ask at most one question only for consequential,
  unresolved ambiguity. Minor/reversible ambiguity is decided and logged,
  never asked. After work starts, do not ask permission, clarification,
  design, or optional end-of-report questions. An explicit no-question
  instruction also suppresses startup clarification. Only the same extreme
  computer/data/privacy or unavoidable root-access emergencies may override
  these rules, stopping before the action. Subagents report ambiguity to the
  parent rather than questioning the user.
- **MAX-mode operating principle**: spawn more subagents than you think you
  need — at least 3 file-picker subagents on the first context-gathering
  layer (plus searcher / glob / researchers), a second context pass with
  different prompts, 2–3 **best-of-N editors** with materially different
  strategies (pick or synthesize), 3–5 **multi-focus reviewers** (security /
  performance / edge cases / test coverage / API design), a thinker or
  deep-thinker for non-obvious design decisions, a validator, and a verifier.
  Stated cost: 5–8x more tokens in exchange for meaningfully better output.
- **PARALLEL TOOL CALLS mechanics**: an expanded version of `coding-pro.md`'s
  section — every layer's N subagents go out as N `miniouto chat --role` commands,
  each with one brief, issued together (mixed-role layers like an editor
  + a reviewer and same-role layers like three file-pickers are both just
  several calls), with a concrete worked example (a six-call delegation batch for
  "add rate limiting to the auth endpoints"), a mandatory self-check after
  every layer, and the "Handling results" contract (never wait, never poll,
  never re-ask; read the file the alarm names).
- **Subagent roster (top-level tags, 16 roles)**: file-picker, code-searcher, directory-lister, researcher-docs, researcher-web, thinker, deep-thinker, plan-architect, context-pruner, commander, editor, code-reviewer, spec-checker, validator, doc-writer, doc-reviewer — each a named tag in the file. Per-role tool whitelists and expected output shapes live in each tag's body.
- **Canonical layer sequence (0–9)**: project onboarding → heavy context
  gathering → second-pass context → deep thinking + plan generation →
  best-of-N editors → multi-focus review → validation → final verification →
  **documentation sync** → one-sentence final report. Layers are load-bearing
  and ordered; validation failure loops back to the editor layer.
- **The `.miniouto/docs/` documentation system**: a persistent project doc
  tree (INDEX, architecture/, decisions/ ADRs, api/, setup/, runbooks/,
  changelog/, session-notes/, plans/, reports/) that the orchestrator owns
  and keeps in lockstep with the code — Layer 8 sync is **non-skippable** on
  any non-trivial task. Includes a `docs` keyword trigger (Korean 포함:
  `문서화`, `문서 정리`…) for doc-only sessions and a bootstrap flow when the
  tree does not exist yet.
- **Worktree by default**: non-trivial changes happen in an isolated git
  worktree under `./.miniouto/worktrees/<task>/`; the user decides when to
  merge. Checkpoint commits after every verified milestone; a boulder state
  JSON (`BOULDER.json`) tracks milestones for long-running, interruptible
  work.
- **Domain probes**: when intent is ambiguous, dispatch 2–3 parallel thinker
  probes on plausible interpretations and synthesize, instead of stopping to
  ask.
- **Three-strike rule**: third failure of the same approach ⇒ switch strategy
  entirely; only after three *structurally different* failures is it a true
  hard block.
- **6-section delegation brief** at the top of every brief (the role name is selected via `name=`, not as a `[ROLE: …]` tag inside the brief text), a subagent retry protocol (fresh spawn in a new layer, never chained), and a self-correction protocol (recognize serialization, single-subagent layers, skipped doc sync, etc. and fix them).
- **Hard blocks**: the same absolute prohibitions as `coding-pro.md` (no
  sudo, no mass delete, no fabrication, no silent scope expansion, no
  unprompted commit/push/publish, no silent destruction of user work).
- **The deliverable follows the request type**: zero-excuse execution targets the *requested* deliverable — investigations complete as findings reports (Layer 9), and authorization does not carry across turns.
- **Execution know-how**: convergence as the layer-advance signal (never re-run a search a searcher returned); Layer 7 exercises the real surface; hypothesis-driven debugging with a `deep-thinker` consult after two failed fixes; one objective per brief.
- **Web search and fetching**: `curl` with DuckDuckGo HTML is recommended;
  researcher-web carries the same executable search recipe.
- **Bundled skills (28)** — `web-research`, `computer-gui`, `delegation-mechanics`, `verification`, `layer-procedures` (the L1–L9 procedures, one self-contained section per layer), `documentation-system` (the `.miniouto/docs/` tree, formats and sync procedure), `docs-research`, plus one per role: `file-discovery`, `code-search`, `repo-mapping`, `design-analysis` (thinker), `deep-analysis` (deep-thinker), `plan-authoring` (plan-architect), `context-pruning` (context-pruner), `validation-command` (commander), `implementation-craft` (editor), `code-review` (code-reviewer), `spec-checking` (spec-checker), `test-verification` (validator), `doc-writing` (doc-writer), `doc-review` (doc-reviewer). All 16 role bodies open with "At the start of the task, read the `<skill>` skill". Outo triggers name the skill from the Skills section, the web-search and Computer sections, the delegation and roster sections, the layer stack (L1/L5 → `layer-procedures`, `code-review`, `spec-checking`), the verification section and the documentation layer (see [Bundled per-style skills](#bundled-per-style-skills)).

### `coding-simple.md`: every capability, no schedule

A manual, not a schedule (~111 KB; outo body 38,554 characters before token expansion, with an 18-role roster). Persona: **coding-simple** — an engineer with the whole manual and no schedule. It is the union of `coding-work`'s and `coding-ultra`'s capabilities and mechanisms, rewritten to state how each mechanism works and **nothing about when to use it**: no size ladder, no delegation mandate, no question policy, no skill read-triggers, no Computer gate, and no ordered layer sequence. The model reads the manual and decides; a huge task and a one-line task are equally workable.

- **18-role roster** (18 top-level named role tags, plus the outo body): `file-picker`, `code-searcher`, `directory-lister`, `researcher`, `researcher-docs`, `researcher-web`, `thinker`, `deep-thinker`, `plan-architect`, `context-pruner`, `commander`, `editor`, `code-reviewer`, `reviewer`, `spec-checker`, `validator`, `doc-writer`, `doc-reviewer`.
- **Bundled skills (6)** — `agent-communication`, `computer-gui`, `delegation-mechanics`, `git-commit-craft`, `plan-authoring`, `project-workspace` (106,807 bytes across the 6 `SKILL.md` files, 1,273 lines). The bundle is seeded to `~/.miniouto/skills/coding-simple-skills/skills/` and named by `{skills:{miniouto-home}/skills/coding-simple-skills/skills}` in every body.
- **Skill descriptions are noun phrases, not read instructions**: the catalog lines summarize what each skill covers rather than saying when to read it, and the skill bodies carry no read-triggers either.

---

## Editing / creating styles

### Edit an existing style

```bash
$EDITOR ~/.miniouto/style/default.md   # or your active style
```

Changes take effect on the **next** chat turn. The TUI caches the active style name only; the prompt is rebuilt on each `build_runtime` call.

### Create a new style

```bash
cp ~/.miniouto/style/default.md ~/.miniouto/style/mystyle.md
$EDITOR ~/.miniouto/style/mystyle.md
miniouto style set mystyle
```

### Pull styles from a git repo

```bash
miniouto style add https://github.com/owner/repo
```

Fetches `https://api.github.com/repos/owner/repo/contents/style-md` (or GitLab equivalent) and copies every `*.md` into `~/.miniouto/style/`. Existing files with the same name are overwritten. The repo URL is recorded in `~/.miniouto/style_repos.toml` so it can be re-fetched later.

URL shapes accepted:
- `https://github.com/owner/repo` (auto-resolves to `/style-md/`)
- `https://github.com/owner/repo/tree/main/style-md`
- `https://gitlab.com/owner/repo` (auto-resolves to `/style-md/`)
- `https://gitlab.com/owner/repo/tree/main/style-md`
- Any URL whose directory listing exposes `<a href="*.md">` links (raw HTML fallback)

### Refresh all styles

```bash
miniouto style update
```

Re-seeds all bundled styles from the miniouto package (same force-refresh that `ensure_dirs()` does), then re-fetches every repo previously added via `style add` from `~/.miniouto/style_repos.toml`. Same-name files are overwritten in place. Styles you created by hand (no matching bundled template and no recorded repo) are left untouched. Per-repo failures are reported individually but do not abort the rest.

### Skills guidance in bundled styles

The larger templates (`default.md`, `coding-pro.md`, `coding-work.md`, `coding-ultra.md`) include a **Skills — MANDATORY first check** section in their `<outo>` half (immediately before the tools list) and a mirror section in each named subagent's tag body as applicable. It instructs the agent to scan the skill catalog injected into its context (a name + one-line description listing delivered under the body's own Style / Project / Global paragraphs — sourced from the style's bundle plus the local `./skills/`, `./.agents/skills/` and the global `~/.agents/skills/`, one plain list per paragraph) before starting any work, and — when a skill matches the work's domain — to `cat` that skill's SKILL.md (and any files it references) and follow it as the primary workflow, taking precedence over the style's default workflow. It also tells the agent to name the matching skill in the delegation brief so the subagent follows it too. The minimal `coding.md` compresses this to a single rule ("if a listed skill matches the work, read its SKILL.md and follow it") in each role's prompt. Keep some form of this guidance when authoring a custom style; it is what makes installed skills actually get used.

Since the bundled-skill split, every bundled style writes **one single-root `{skills:DIR}` token per paragraph** — the bundle named as `{skills:{miniouto-home}/skills/<style>-skills/skills}` (never a hardcoded `~/.miniouto/skills/…` path, so it follows `MINIOUTO_HOME`), then `./skills/`, `./.agents/skills/` and `~/.agents/skills/` — and none uses the bare `{skills}` (which would drop `./.agents/skills/`). The harness adds nothing in front: each token renders a plain list, so the catalog it scans is sourced exactly from those paragraphs, in that order — see [Bundled per-style skills](#bundled-per-style-skills). The three orchestrators spell the Style / Project / Global structure out in their Environment section (each **paragraph** naming its root; the entry lines carry names only); `default.md` and `coding.md` keep the shorter wording but use the same one-token-per-paragraph shape. On top of this generic "scan the catalog" rule, each orchestrator now states **explicit triggers** naming the bundled skill to read at the moment a task calls for it.

### AGENTS.md guidance in bundled styles

`coding-pro.md` and `coding-work.md` state that **`AGENTS.md` is read-only by default**: follow it, and modify it only on the user's explicit request in the conversation or when the file itself explicitly authorizes agent edits (a written self-update rule); a wrong or stale rule is surfaced in the report, never silently rewritten. The same protection covers the other instruction files (`AGENT.md`, `CLAUDE.md`, …). All four coding styles (`coding.md`, `coding-pro.md`, `coding-work.md`, `coding-ultra.md`) now **bake `{file:AGENTS.md}` into their outo bodies** (coding.md into both bodies), framed as explicitly-labelled AGENTS.md content: a 'What AGENTS.md is' explanation (project-root instructions — description, rules, cautions), the read-only-by-default rule (edit only on the user's explicit request or a written self-edit guide in the file), and a 'not found' notice means the project has no AGENTS.md. The token reads the file fresh whenever it changes (render-cached between changes); embedded content is in force exactly as if read. A style author can embed any other project file the same way.

### Minimal-work guidance in bundled styles

`coding-pro.md` and `coding-work.md` carry an explicit **work only the needed parts — never stretch short work into long work** rule: the failure mode is a task that could finish in two commands being inflated into extra passes, extra agents, extra checks, and a long report — not a long answer about a genuinely large task. Each step must still be needed; when the deliverable is done and verified, stop. The communication sections add the matching reply ceiling: answer at the size of the question, never re-narrate the transcript. The `editor` role bodies carry the same discipline (no extra passes, no extra polish, no unrequested improvements) and the AGENTS.md read-only rule.

### Web access guidance in bundled styles

The five original bundled orchestrators all recommend `curl` via Bash with DuckDuckGo's HTML endpoint (`https://html.duckduckgo.com/html/?q=...`) for web search — no JavaScript, parseable with `grep`/`sed`/`awk` — except `coding.md`, which carries no recipe. `default.md` includes the full **Web access (search & fetch)** recipe in its `<outo>` half and in its single legacy `<subagent>` half; `coding-pro.md`, `coding-work.md`, and `coding-ultra.md` include a concise orchestrator-level section, with the executable curl recipe also present in the web researcher roles of the latter two. `coding-simple.md` carries no web recipe and names no web skill. Web access remains **skill-first**: a matching skill (browser automation, scraping, search, platform-specific APIs) takes precedence over raw `curl`. `coding.md` is deliberately unchanged by this guidance. Never guess content from an unfetched page; surface fetch failures. What the split changed is where the *procedure* lives: the five original styles each carry a trigger to read the bundled `web-research` skill (worded per style — `default.md` and `coding-work.md`: "Web search or research → read the `web-research` skill"; `coding.md`: "Before any web search or external research, read the `web-research` skill"; `coding-pro.md`: "When you do any web search or external research, read the `web-research` SKILL.md and follow it"; `coding-ultra.md`: "…are in the **`web-research`** skill: read it before any search, and again whenever a search fails or returns nothing"). The skill holds the multi-engine search, the block signatures, the curl-able APIs and the page-reading fallbacks; the short `curl` recipe above stays in the body as the immediate default — so `coding.md` gained the trigger and its 1-skill bundle, nothing else.

### Background waiting guidance in bundled styles

The same four orchestrators distinguish independent work from waiting. After a `--bg` delegation with `--alarm-session`, do independent work while it is useful. When none remains, say you will wait for the completion message and **end the turn**, rather than polling status files, logs, the inbox, or the result file (or using `sleep`). A TUI inbox poll or `chat --alarms -c` wakes the session; then read the named result and verify it. Nested role prompts have the same exception to their ordinary final-message contract. `coding.md` is unchanged.

### Alarm obligation guidance in bundled styles

Waiting (above) is only sound if something actually wakes the session. **Every bundled body — the five outo bodies and every named role body — now states the alarm obligation**: any work whose result arrives later must have its completion alarm **armed in the same response that starts it**. For a delegated run that is the `--bg --alarm-session {this_session} --return` recipe, copied from the prompt as written. For a shell job it is a **detached notifier** that outlives the turn — `nohup bash -c '<job>; miniouto message insert --session <session> --kind alarm …' > /dev/null 2>&1 &` — because an insert made by the turn's own process is drained into that same turn instead of waking the next one. "I'll run it and wait" with no alarm armed is the failure this prevents: the turn ends, nothing is queued to wake it, and the result is never read. The role bodies carry the same rule for nested runs, with the session name taken from the run's own `{this_session}`.

**Explicit `Computer` criteria.** The bodies that mention the tool — `coding-work.md`, `coding-pro.md`, `coding-ultra.md`, and `default.md` — now make the when explicit instead of leaving it to judgment. `Computer` is the **last** resort: slower, more fragile, and harder to verify than a command. **Use it only when what you need exists only on screen**, and all of the following hold: no command does the same job, the site or app offers no API and no non-dynamic source, and the thing you need is on a closed list — a native dialog, a canvas, a drag gesture, an app with no CLI, a JavaScript-only page with no other source, or a visual check of what a GUI app actually renders. **Never use it for anything a command already does** (`curl` for HTTP, `grep`/`rg` for search, `git`, `jq`, the project's own build or test command); opening a browser to read a page `curl` fetches is named as the classic mistake. Before the first action the model names in one line which list item applies — if none does, it uses Bash. **Before the first `Computer` action of a run, read the `computer-gui` skill** for the decision tree, the loop, coordinates, browser-profile isolation, and cleanup; the rules in the body bind even before the skill is read.

**`agent-communication` trigger in role bodies.** The three orchestrators' Delegation sections end with "when agents must communicate or collaborate rather than only delegate … read the `agent-communication` skill". The trigger now also sits in the **role bodies** of `coding-work.md`, `coding-pro.md`, and `coding-ultra.md`, so a delegated run that must ask or answer its parent mid-run is pointed at the skill without having to find it in the catalog. `coding.md` and `default.md` ship neither the skill nor the trigger.

### Export / share a style

Just `cp ~/.miniouto/style/<name>.md some/path.md`. The file is fully self-contained.

---

## Known issues

1. **There is no `continue_loop` tool, by design.** coreouto's termination policy already covers progress updates: text AND a tool call keeps the loop going, text with NO tool call ends it. An earlier draft referenced a `continue_loop` tool that was never registered, which made the model invent calls that never executed — that reference has been removed everywhere (styles, docs, `_fallback_style`).
2. **A style with no named tags can still delegate.** `Bash` — and therefore a delegated `miniouto chat --role <tag>` run — is always registered, so an outo-only style has a working delegation surface; it just has **no roles to select**, and `--role <tag>` against it fails before the turn with `Available roles: (none)`. Add a top-level `<name>` body for each role you want `--role` to be able to pick.
