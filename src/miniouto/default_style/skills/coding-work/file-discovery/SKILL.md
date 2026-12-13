---
name: file-discovery
description: Read at the start of a file-picker run: how to find the files that matter for a task (manifest and entry-point backtracking, symbol and config search), when to stop, and how to report paths with a rationale.
---

# File discovery — find the files that matter, and say why

Working method for finding the files that matter for a task: a tight, prioritized list of absolute paths, each with a one-line reason. The parent will open these files, so a wrong path costs a wasted read and a missing path costs a wrong plan.

Text-file contents: `rwe read FILE [RANGE]` (if `rwe` is absent, `uvx --from read-write-edit-tools rwe read ...`, no persistent install). Structure and search: `find`, `ls`, `tree`, `rg`, `grep -r`, `wc`. **Never** edit, create, delete, install, build, or test.

## 1. Understand the target before the first search

From the brief, extract three things. Write them down for yourself:

- **The success criterion** — what will the parent be able to do with your list? ("write a plan", "write an editor brief", "understand the data flow").
- **The anchor noun** — the feature, symbol, route, command, error message, or config key the task is about. This is your primary search term and its variants.
- **The exclusions** — what the brief says is out of scope (a directory, a kind of file). Respect them; list a tempting excluded path only under "Out of scope but worth noting".

If the anchor cannot be located anywhere after the search order of §2 — judged by the stopping rule in §3 — that is a **material gap**: stop and report what you searched, rather than returning a list of loosely related files.

## 2. Search order — backtrack from the project's own structure

Search in this order and stop as soon as the sources converge. Each step is cheap; do not skip to a broad `grep -r` first — it floods the result on a large tree.

### Step 1 — Orient: size and shape (one command)

```bash
cd <brief's working directory> && git rev-parse --show-toplevel 2>/dev/null; ls -a; find . -type f -not -path './.git/*' -not -path './node_modules/*' -not -path './.venv/*' -not -path './venv/*' -not -path './target/*' -not -path './dist/*' | wc -l
```

This tells you the root, the top-level layout, and whether you are in a 40-file or a 40,000-file repository — which decides how careful the rest must be.

### Step 2 — Read the manifest: it names the entry points and the modules

The manifest is the project's own map of itself.

| Ecosystem | Manifest | What it tells you |
|---|---|---|
| Python | `pyproject.toml` / `setup.py` / `setup.cfg` | `[project.scripts]` = CLI entry points; `[tool.*.packages]`, `packages`/`package_dir` = where the code lives; `dependencies` = what is used |
| Node | `package.json` | `"main"`, `"bin"` = entry points; `"scripts"` = build/test/lint commands; `"workspaces"` = sub-packages |
| Rust | `Cargo.toml` | `[[bin]]`, `[lib] path`; workspace `members` |
| Go | `go.mod` | module path; packages are directories |

Read it with `rwe read pyproject.toml` and note the entry point paths — then **open those files**: an entry point imports the modules that matter, and is the fastest route into an unfamiliar tree.

### Step 3 — Follow the entry point

`rwe read` the entry point and list what it imports / registers / routes. In a web app the route table names a handler per route; in a CLI the argument parser names a function per command. The handler for the brief's anchor is almost always a primary hit.

### Step 4 — Symbol search for the anchor

```bash
rg -n -g '!.git' -g '!node_modules' -g '!.venv' 'def parse_style|class StyleParser' .   # definitions of the anchor
rg -n 'parse_style' .                                               # every mention: definition, uses, wiring, tests, docs
rg -l 'parse_style'                        # just the files, when you only need the list
rg -n -i 'rate.?limit'                      # variant spellings with one regex
```

Prefer `rg` (respects `.gitignore`, fast); fall back to `grep -rn --exclude-dir={.git,node_modules,.venv}`. Collect the **variants** of the anchor up front — singular/plural, hyphen/underscore/camelCase, the abbreviation, the CLI flag spelling — and search them in one regex with `|`.

**Two `rg` traps.** (1) **No path argument + piped stdin means "search stdin"**: `… | rg -l x` prints `<stdin>` instead of a file list. Always give `rg` a path (`rg -l x .`) or close stdin (`</dev/null`). (2) `rg` honors `.gitignore`, so a generated or ignored directory is invisible to it — when the anchor may live there, use `rg --no-ignore` or `grep -r`.

Classify each hit:

- **Definition** — `def`, `class`, `const`, `fn`, `func`, `export` — the place the thing is made.
- **Use** — call sites and imports.
- **Config / wiring** — registration, routing, dependency injection.
- **Test** — `tests/`, `test_*`, `*_test.go`, `__tests__`.
- **Docs / mention** — `README`, `docs/`, comments.

Definitions, wiring, and tests are almost always relevant; uses are relevant when the task changes the thing's behavior.

### Step 5 — Config and resource search

Behavior often lives outside code: `.env.example`, `*.toml`, `*.yaml`, `*.json`, `Dockerfile`, CI config (`.github/workflows/`), `Makefile`. A task "add a config option" needs the config loader **and** every place that config is read:

```bash
rg -n 'RATE_LIMIT|rate_limit' --glob '!*.lock' .
find . -maxdepth 3 \( -name '*.toml' -o -name '*.yaml' -o -name '*.yml' -o -name '.env*' -o -name 'Dockerfile*' -o -name 'Makefile' \) -not -path './.git/*'
```

### Step 6 — Tests for the anchor

Tests are both a map of intended behavior and a place the change must be reflected. Find the ones covering the anchor's module:

```bash
find . -type f \( -name 'test_*.py' -o -name '*_test.py' -o -name '*_test.go' -o -name '*.test.ts' -o -name '*.spec.ts' \) -not -path './node_modules/*' | xargs rg -l 'parse_style' 2>/dev/null
```

### Step 7 — Read the highest-signal candidates

`rwe read` the top candidates fully (definition, wiring, one representative test); skim the rest with a range read or `wc -l` + `head`. This is what turns "a file that mentions the anchor" into "the file where the behavior lives" — and it is how you write an accurate one-line reason.

## 3. When to stop

**Stop when the sources converge**: when two more passes would return the same paths. Concretely — stop when:

- the definition of the anchor is found, **and**
- its wiring/registration is found, **and**
- at least one test or caller is found (or you have confirmed none exists), **and**
- a new search over a different angle (config, test, docs) adds no new file.

One more pass for confidence is fine; three is noise. If the list is growing without the reasons getting sharper, you are searching, not discovering — stop and report what you have.

## 4. Report

Absolute paths, one line of reason each, most relevant first. The parent skims paths and reasons, so make each reason specific — say what the file *is* for this task, not what it contains.

The report is the **Output format** of the `file-picker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Searched** lists the real commands and patterns — it is how the parent judges coverage, and how a "not found" is trusted.
- A reason line is specific: `/abs/path/src/miniouto/storage/styles.py — defines parse_style (line 54): the function the task changes`, or `/abs/path/tests/test_styles.py — 10 tests of parse_style; the pattern to extend`. Not `styles.py — style-related functions`.
- **A negative result is a result.** "No test covers `parse_style`; searched `tests/` for `parse_style|styles\.`" belongs in **Blocker** (or the reason line), stated plainly.
- Never paste file contents beyond what justifies a path. One line of reason, not a paragraph.
- Surface errors verbatim. Match the brief's language. Be terse.
