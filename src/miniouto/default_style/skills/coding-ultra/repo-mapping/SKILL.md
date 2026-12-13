---
name: repo-mapping
description: Read at the start of every directory-lister run, and whenever you need a map of a section of a repository — its directories, the significant files, the entry points, where tests and config live — so a parent can navigate it without re-deriving the tree. Covers listing commands, depth control, annotating a file from its head rather than its name, and the tree-with-annotations report.
---

# Repository mapping

Working method for mapping the layout of a section of a repository: a tree-ish description with one-line annotations per directory and per significant file. The parent navigates by your map; an annotation guessed from a filename sends it to the wrong place.

## 1. Read the brief for the scope

- **Which directory** — the root of the section.
- **Which depth** — how far down to descend. Depth follows the brief's scope, not the repo's full depth. A brief that asks for "the layout of `src/`" wants two or three levels, not every file.
- **Which question** the parent needs answered — where do the CLI commands live, where is the test suite, what is the module boundary.

If the brief names a directory that does not exist, that is a material gap: stop and report it.

## 2. Listing commands

```bash
ls -la src/                          # one level, with sizes and permissions
find src -maxdepth 2 -type d | sort   # directories only, two levels
find src -maxdepth 3 -type f -name '*.py' | sort | head -80   # files by type
tree -L 2 src/                       # when `tree` is installed (often it is not)
find src -type f | wc -l             # how big is this, really
find . -maxdepth 2 -name 'pyproject.toml' -o -maxdepth 2 -name 'package.json' -o -maxdepth 2 -name 'Cargo.toml' -o -maxdepth 2 -name 'go.mod'   # the manifest(s)
git ls-files src | head -80          # tracked files only — ignores build output
```

**Bound the output.** `find` with no `-maxdepth` on a large tree returns thousands of lines and the tool result is truncated at 30 KB. Start with `-maxdepth 2`, then go deeper only where the brief asks. `head -80` a long list and say in the report that it was truncated.

**Respect ignores.** `git ls-files` and `rg --files` skip what `.gitignore` excludes; `find` does not. Prefer `rg --files <dir>` when you want what a developer would see.

## 3. What to annotate

For each directory: **what lives here and why a reader would come here.**

For each significant file, one line on what it is. A file is significant when it is an entry point, a manifest, a config, a large module, or the only file of its kind. Fifty data files are one line: `tests/fixtures/ — 52 JSON fixtures`.

**Read the head of the file rather than guessing from its name:**

```bash
rwe read src/miniouto/cli/chat.py 01:20     # the module docstring and the imports say what it is
rwe read pyproject.toml 01:0f                  # a manifest: the name, the version, the dependencies
```

A filename like `utils.py` or `main.go` tells you almost nothing. Its docstring, its imports, and its first function tell you nearly everything. If you are annotating from the filename alone, say so: `(not opened)`.

## 4. Point out the key locations

The parent needs these, every time:

- **Entry points** — `console_scripts` in `pyproject.toml`, `main` in `package.json`, `fn main`, the `cmd/` directory.
- **Tests** — where they live and how they are named (`tests/test_*.py`, `*_test.go`, `__tests__/`).
- **Config** — the manifest(s), lint/type config, CI definitions (`.github/workflows/`), env examples.
- **Build output** — `dist/`, `target/`, `build/` — so the parent knows what not to read.

## 5. Size and outliers

Report the file count and the notable size outliers: `wc -l` the biggest few. A 3,000-line module is where the complexity is, and the parent should know before briefing an editor.

```bash
find src -name '*.py' -type f -exec wc -l {} + | sort -rn | head -8
```

## 6. Procedure

1. Read the brief; identify the scope — which directory, which depth, which question.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Map the structure. **Batch independent listings in one response.**
4. Annotate: for each entry, one line on what it is and why it matters. Read the head of the file rather than guessing from its name (§3).
5. Stop when the structure is clear — extra passes add latency, not knowledge.
6. Produce the report.

## 7. Report
The report is the **Output format** of the `directory-lister` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

State what you did **not** cover under "Not covered" — a depth limit, a directory skipped — so the parent knows the map's edge.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `directory-lister` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
