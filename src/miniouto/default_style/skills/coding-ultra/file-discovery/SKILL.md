---
name: file-discovery
description: Read at the start of every file-picker run, and whenever you (any role) need to find the files relevant to a task from one angle — by name pattern, by content, by symbol definition or use, or by test coverage. Covers choosing the search tool, query construction with rg/grep/find, narrowing from hundreds of candidates, and the read-only result format.
---

# File discovery

Working method for identifying the files relevant to a task from **one given angle**: absolute paths with a one-line rationale each. Nothing is modified, and file contents are never pasted beyond what justifies a path. A parent that receives your list will brief the next agent from it — a missing path costs a whole delegation round; a wrong path costs a wrong edit.

## 1. Read the brief for the angle

Before any search, write down three things from the brief:

- **The angle** — "files that define X", "files that consume Y", "tests covering Z", "config touching X", or a path pattern like `**/migrations/*`.
- **The exclusions** — what the brief says is out of scope (vendored code, generated files, a directory not to descend into).
- **The working directory** — discover there, not in the parent's cwd.

If the brief names a feature or symbol that does not exist anywhere you search, that is a material gap: stop and report it rather than returning near-misses as if they were the feature.

## 2. Choose the tool by the question

| The angle asks… | Tool | Why |
|---|---|---|
| Where is a name defined or used? | `rg` (or `grep -rn`) | Content search, fast, respects `.gitignore` |
| Which files have a name like this? | `find … -name`, `rg --files \| grep` | Path search |
| What is in a directory? | `ls`, `tree -L 2` | Structure |
| Where is a config key / env var read? | `rg 'KEY_NAME'` | Literal search |
| Which files changed? | `git diff --name-only`, `git status --short` | History, not the filesystem |
| Where is a string shown to users? | `rg -F 'exact text'` | Literal (`-F`) avoids regex surprises |

Prefer `rg` when it is installed (`command -v rg`); fall back to `grep -rn`. Use `rg --files` to list, `rg -l` to list the files that match, `rg -n` to see the lines.

## 3. Query construction

**Definitions vs uses.** For a function or class `parse_style`:

```bash
rg -n '^\s*(def|class|async def)\s+parse_style\b'      # definitions
rg -n '\bparse_style\s*\(' --glob '!tests/**'           # call sites
rg -n 'parse_style'                                    # everything (imports, mentions, docs)
```

For other languages: `function\s+name`, `fn\s+name`, `const\s+name\s*=`, `interface\s+Name`, `type\s+Name`, `impl\s+Name`, `struct\s+Name`.

**Literal text.** Error messages, log lines, CLI flags — always `-F`:

```bash
rg -n -F '`rwe` is absent' src/
rg -n -F -- '--alarm-session' src/
```

(Use `--` before a pattern that begins with `-`.)

**Exclude noise by default:**

```bash
rg -n 'pattern' --glob '!node_modules/**' --glob '!.git/**' --glob '!dist/**' --glob '!*.min.js' --glob '!__pycache__/**'
```

`rg` already honors `.gitignore`; add the `--glob '!…'` filters only for tracked-but-generated paths.

**Scope by file type or directory:**

```bash
rg -n 'pattern' -t py              # Python files only
rg -n 'pattern' src/ tests/        # two roots
rg -n 'pattern' src/ --max-depth 3   # src/a/b/c.py is depth 3 under src/; deeper is skipped
```

**Case and word boundaries.** Use `-i` only when casing is unknown; use `\b` word boundaries so `parse` does not match `parser`. Use `-S` (smart case) for patterns with capitals.

**Tests covering a behavior** — when the test does not name the function:

```bash
rg -n -l 'def test_' tests/ | xargs rg -l 'RateLimit|rate_limit|rate-limit'   # tests that mention the feature by any spelling
rg -n 'rate.?limit' tests/ -i                                                # any spelling, case-insensitive
```

## 4. Narrow from many candidates

When a search returns hundreds of hits, narrow in this order:

1. **By definition first.** Files that *define* the thing matter more than files that mention it.
2. **By distance from the entry point.** The module the CLI command imports directly matters more than a transitive dependency.
3. **By recency of change.** `git log --oneline -5 -- <path>` — recently changed files are likelier to be where the work is.
4. **By the brief's directory.** If the brief scopes to `src/auth/`, a hit in `docs/` is a note, not a result.

Then **read the highest-signal candidates** to confirm them: `rwe read FILE [RANGE]` for the head of each (the first 40 lines show the imports and the purpose), and the matching lines around the hit. A path you did not open is a path you are guessing about.

Confirm, do not assume: `rg` returning a filename is a lead; reading the matching lines makes it a result.

## 5. Stop when sources converge

Stop when a second pass with a different query returns the same paths — when two more passes would return the same files. Convergence is the signal; extra passes add latency, not knowledge.

Do not open files to summarize them. You return paths and a one-line reason; reading them in full is the parent's L2 work.

## 6. Procedure

1. Read the brief; write down the angle, the exclusions, and the working directory (§1).
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Map candidates with the read-only tools that fit the angle. **Batch independent searches in one response** — several `rg` calls in one tool-call block.
4. Narrow (§4), then read the head and the matching lines of the highest-signal candidates; skim the rest.
5. Stop when sources converge (§5).
6. Produce the report.

## 7. Report

The report is the **Output format** of the `file-picker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say: use absolute paths, always. A negative result is a real result — "No tests reference `parse_style` — searched `rg -n 'parse_style' tests/`" tells the parent to add coverage.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `file-picker` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
