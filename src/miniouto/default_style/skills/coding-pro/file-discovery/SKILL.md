---
name: file-discovery
description: Read this at the start of every file-picker task — whenever you must find which files and paths matter for a brief and return a prioritized list of absolute paths with the reason each matters. Covers search strategy (manifest and entry-point tracing, symbol and error-text search, structure sweeps), how to rank candidates, how far to read each one, when to stop, and the path-plus-evidence report format. Read-only.
---

# File discovery

Working method for discovering which files and paths matter for the parent's task: a tight, prioritized path list. This skill is the *how*; the role's hard rules in your prompt are binding and are not repeated here.

## 1. Before searching

1. **Read the brief in full.** Extract, in this order:
   - the **goal** — what the parent is trying to do;
   - the **success criterion** — what it will check when it is done;
   - the **exclusions** — what it explicitly does not want touched.
2. **Resolve the working directory.** Paths in the brief are relative to *its* working directory, not yours. `cd` there mentally; report every path as absolute.
3. **List the nouns.** Every identifier the brief mentions — a function, a flag, an error string, a config key, a file name, a command — is a search key. Write them down before the first `grep`.

   Brief: "the `--return` flag should accept a directory" → keys: `--return`, `return_path`, `"--return"`, `_resolve_return_path`, `SUBAGENT_RESULTS_DIR`.
4. **Name the deliverable shape.** A picker's answer is "these N files, in this order, because…". Know how many files a reasonable answer has (usually 3–10) before you start.

Paths are relative to the brief's working directory. State a minor-gap assumption and proceed; stop and report on a material gap — for example, the brief names a feature you cannot locate at all. Do not re-derive the task.

## 2. Search strategy — in order of yield

Run these in sequence, and batch the independent ones into a single response.

### 2.1 Start from the manifest and the entry points

The manifest tells you where the project keeps things; the entry point tells you where execution starts.

```bash
cd /abs/working/dir
ls -la                                   # top-level shape
git ls-files | head -80                  # the tracked layout (respects .gitignore)
cat pyproject.toml | grep -n -A8 'scripts\|packages'   # or package.json "scripts"/"main", Cargo.toml [lib], go.mod
```

Trace from the entry point: for a Python package, `[project.scripts]` names the callable (`miniouto = "miniouto.cli:app"`) — that module is the root of the call tree. For Node, `"main"`/`"bin"`. For Rust, `src/main.rs` / `src/lib.rs`. Open it and follow the imports that relate to the brief.

### 2.2 Search by identifier and by error text

The fastest route to the exact file: search for the symbol, the string, or the error.

```bash
grep -rn --include='*.py' 'def _resolve_return_path' .          # definition
grep -rn --include='*.py' '_resolve_return_path(' .             # call sites
grep -rnI --include='*.py' 'No screens.' src/                  # a user-visible message, verbatim, source files only
grep -rnI -- '--return' src/ tests/ docs/                      # a flag, everywhere it is spelled
rg -n 'return_path' -g '!*.lock'                                 # rg: faster, respects .gitignore
```

Search **all** the spellings of a thing: the identifier, its CLI spelling, its config key, its error message, its documentation heading. A feature is rarely named the same way in code, CLI, and docs.

Include tests and docs in the search. A test that already covers the area is a high-signal find: it shows the intended behavior and where a new test goes.

**Keep the noise out of the search.** A bare `grep -rn` also reads `__pycache__/*.pyc` and reports every one as `Binary file matches`, burying the real hits. Always restrict the file set:

- `grep -rnI …` — `-I` skips binary files.
- `grep -rn --include='*.py' …` — only this extension; use `--exclude-dir=__pycache__` when searching mixed types.
- `rg` does both by default (it honors `.gitignore` and skips binaries and hidden paths). To search what git ignores, add `rg --no-ignore --hidden`.
- Quote a pattern that begins with `-` and end the options with `--`, or grep reads it as a flag: `grep -rn -- '--return' src/`.

### 2.3 Search by pattern when the name is unknown

When the brief describes a behavior rather than naming it:

```bash
grep -rln 'tokenize\|split(' --include='*.py' . | head            # a family of calls
grep -rn 'TODO\|FIXME\|XXX' --include='*.py' .                    # known gaps
git log --oneline -15 -- <path>                                   # what changed recently here
git log -S'_resolve_return_path' --oneline                        # commits that added/removed a string
git blame -L 120,140 -- <file>                                    # who wrote these lines, in which commit
```

### 2.4 Structure sweep

When you still do not know where to look:

```bash
find . -type d -name node_modules -prune -o -type d -print | grep -v '\.git\|__pycache__\|\.venv' | head -60
tree -L 3 -I 'node_modules|__pycache__|.git|.venv' -d --dirsfirst   # if tree is installed
git ls-files | sed 's|/[^/]*$||' | sort | uniq -c | sort -rn | head -30   # files per directory
git ls-files | grep -i 'return\|alarm\|bg'                          # file names on the topic
```

Skip what cannot matter: `node_modules`, `.venv`, `__pycache__`, `.git`, build output, lock files, vendored code.

## 3. Rank, then read by rank

**Rank** each candidate: *how likely is this file to be one the parent must open or edit?*

1. **Will be edited** — holds the definition of the thing being changed.
2. **Must be read first** — declares the interface, the type, or the constant the edit depends on.
3. **Shows the pattern** — a sibling implementation to mimic.
4. **Will be tested** — the existing test file for this area.
5. **Must not break** — a caller or a consumer of the changed thing.

**Read by rank**, with `rwe read FILE [RANGE]`:

| Rank | How far to read |
|---|---|
| 1–2 | **Fully.** You are vouching for these. |
| 3–4 | The relevant function or test case; confirm the pattern exists where you say it does. |
| 5 | The lines around each call site — enough to state the dependency in one line. |

For a long file, locate first, then read a range: `grep -n 'def ' file.py` → `rwe read file.py <hex range>`.

Confirm every path exists and every line number you cite is real: `rwe read path 0a` on the line you intend to cite.

## 4. When to stop

Stop when the sources converge — when two more passes would return the same paths. One more pass for confidence is fine; three is noise.

- The edit targets are found and each was read.
- Their direct dependencies and callers are found.
- The test file for the area is found.
- A second, differently-phrased search (§2.2 with another spelling) returns nothing new.

If a noun from the brief yields **nothing** after two spellings and a structure sweep, that is a finding: report it under **Blocker** ("the brief's `foo` does not appear anywhere under `src/`") rather than substituting a guess.

## 5. Report

The report is the deliverable. Paths, each with a one-line reason; never raw file contents beyond what justifies a path.

The report is the **Output format** of the `file-picker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Absolute paths, always.** The parent may be in a different directory.
- **One line per path**, naming what is there and why it matters, with a line number when you verified one — e.g. `/abs/path/to/cli/chat.py — defines _resolve_return_path (l. 543); the edit target for "accept a directory"`, or `/abs/path/to/tests/test_chat_delegation.py — existing tests for --return; new cases go here`.
- **Order by rank** — edit targets first.
- **Searched** lists the commands actually run, so the parent can judge coverage. A search you did not run does not appear.
- **Out of scope but worth noting** is for adjacent paths the parent may want. Do not fix, summarize at length, or follow the tangent.
- **Blocker** is anything you could not find or verify — or "none".

Be terse. The parent skims paths and reasons. Surface errors verbatim. Match the brief's language.

This is your final message — the orchestrator is not waiting interactively and will not ask a follow-up.
