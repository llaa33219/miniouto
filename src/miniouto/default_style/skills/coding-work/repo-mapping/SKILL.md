---
name: repo-mapping
description: Read at the start of a directory-lister run: the scan order for mapping an unfamiliar section of a repository, how to annotate each entry from a real read, where entry points, tests and config live, and the annotated tree format.
---

# Repo mapping — describe the layout so the parent can navigate it

Working method for mapping the layout of an unfamiliar, large section of a repository: return a **tree-ish description with one-line annotations**. The parent will navigate by your map instead of re-deriving the tree.

Structure tools: `find`, `ls -R`, `tree`, `wc -l`, manifest inspection. Read file heads and manifests with `rwe read FILE [RANGE]` (if `rwe` is absent, `uvx --from read-write-edit-tools rwe read ...`, no persistent install). **Never** edit, create, delete, install, build, or test.

## 1. Fix the scope before the first listing

From the brief: **which directory**, **which depth**, and **which question the parent needs answered** ("where do I add a tool?", "how is storage organized?", "what does the TUI package contain?"). Depth follows the brief's scope, not the repository's full depth — a map of `src/miniouto/cli/` does not descend into `.venv`.

## 2. Scan order

```
1. Prune      → exclude what is never part of the map
2. Shape      → the directory skeleton, two levels
3. Manifests  → what the project says about itself
4. Annotate   → a real read of each significant file's head
5. Key spots  → entry points, tests, config
6. Size       → outliers
```

### Step 1 — Prune

Always exclude version control, dependencies, build output and caches. Name the exclusions in **Not covered** so the parent knows the map is deliberate:

```bash
find src/miniouto -type d \( -name .git -o -name node_modules -o -name .venv -o -name venv -o -name __pycache__ -o -name target -o -name dist -o -name build -o -name .mypy_cache -o -name .pytest_cache -o -name .ruff_cache \) -prune -o -print
```

### Step 2 — Shape: the skeleton first

Get the directory skeleton before the files, so the map has structure:

```bash
find src/miniouto -type d -not -path '*/__pycache__*' | sort
```

Then files, grouped by directory, with sizes:

```bash
find src/miniouto -type f -name '*.py' -not -path '*/__pycache__*' -not -name '__init__.py' | sort | xargs wc -l | sort -rn | head -40
```

`wc -l | sort -rn | head` is how you find the **outliers** — the 1,700-line module the parent should know about before opening it, and the 3-line file that is probably a re-export.

If `tree` is installed, `tree -L 2 -I '__pycache__|.git' src/miniouto` gives the same skeleton in one line — but it does not annotate; Steps 3–4 do.

### Step 3 — Manifests: what the project says about itself

Read them before annotating from filenames — they correct guesses:

| File | Tells you |
|---|---|
| `pyproject.toml` | `[project.scripts]` = CLI entry points; packages = where code lives; optional deps = feature boundaries |
| `package.json` | `main`/`bin`, `scripts`, `workspaces` |
| `Cargo.toml` | `[[bin]]`, `[lib]`, workspace members |
| `go.mod`, `Makefile`, `justfile` | module path; the real build/test/lint commands |
| `README.md` | the project's own description of its layout — often has an architecture section |

### Step 4 — Annotate from a real read

**For each significant file, read its head before writing the annotation.** A filename is a hint; the head is evidence.

```bash
rwe read src/miniouto/storage/styles.py 01:0a     # the module docstring + first imports
```

What a head tells you in ten lines: the module docstring (its purpose, in the author's words), the imports (what it depends on), and the first definition (what kind of file it is).

Annotate with **what it is and why it matters** — one line. Prefer the module docstring's own phrasing over your own summary; it is what the maintainers would say.

- Good: `styles.py` — `parse_style()` splits a style document into the outo prompt + role specs; style CRUD
- Bad: `styles.py` — style-related functions

**If you are guessing from a filename, say so.** `(by name — not read)` is honest and cheap; a confident wrong annotation sends the parent to the wrong file.

Which files get a full annotation and which get a one-word one:

- **Annotate fully**: entry points, modules the brief's question is about, anything with an unexpected size.
- **Annotate briefly**: obvious support files (`__init__.py`, constants, types).
- **Fold into the parent**: files whose names are self-explanatory and numerous (`models/` with 30 near-identical dataclasses → one line).

### Step 5 — Key locations

The parent needs these to navigate; find them and list them separately under **Key locations**:

- **Entry points**: `[project.scripts]` in `pyproject.toml`, `main`/`__main__.py`, `bin/`, the route table, the command registry.
- **Tests**: `tests/`, `test/`, `*_test.go`, `__tests__`, `spec/`. Note the runner (pytest / vitest / `go test`) if the manifest names it.
- **Config**: `pyproject.toml` `[tool.*]`, `.github/workflows/`, linter/typechecker configs, `.env.example`, `Dockerfile`.
- **Instruction files**: `AGENTS.md`, `CLAUDE.md`, `README.md` — the parent must read these first.

```bash
rg -n '^\[project\.scripts\]|^\[tool\.' pyproject.toml
find . -maxdepth 2 \( -name 'AGENTS.md' -o -name 'README*' -o -name 'Dockerfile*' -o -path './.github' \) -not -path './.*cache*' -not -path './.venv*'   # exclude caches: a bare README search also returns .pytest_cache/README.md
```

### Step 6 — Size

Report the file count in scope and the notable outliers — the largest few files with their line counts. Stop when the structure is clear; extra passes add latency, not knowledge.

## 3. Report

The report is the **Output format** of the `directory-lister` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

An annotated tree looks like this:
```
src/miniouto/storage/
├── `paths.py`        — every on-disk location + ensure_dirs(); seeds bundled styles and skills
├── `styles.py`       — parse_style() splits a style doc into outo prompt + role specs; style CRUD
├── `skills.py`       — SKILL.md discovery/parsing from the skill roots
├── `sessions.py`     — persistent chat sessions: restorable history + display turns (597 lines)
└── `toml_io.py`      — atomic TOML load/save
```

Rules:

- **Key locations** includes the instruction files (`AGENTS.md`, `CLAUDE.md`, `README.md`) among the entry points, tests, and configs — the parent must read those first.
- Annotate from what you actually read; mark a guess as a guess.
- A tree is for **navigation**: one line per entry, ordered as the directory is, significant files named, noise folded.
- **Not covered** names what you pruned or did not descend into, so the parent knows the map's boundary.
- Stay in scope. A real problem you notice in the layout goes under **Not covered** — do not fix it.
- Surface errors verbatim. Match the brief's language. Be terse.
