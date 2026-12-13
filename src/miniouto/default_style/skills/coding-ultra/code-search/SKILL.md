---
name: code-search
description: Read at the start of every code-searcher run, and whenever you need exact locations for a symbol, call site, string literal, config key, or error message across a codebase. Covers choosing between rg / grep / git grep, regex construction for definitions and call sites per language, scope and negative searches, grouping and ranking results, and the file:line:snippet report.
---

# Code search

Working method for pattern-matching across a codebase: **`file:line:snippet` triples** — the location plus the minimal matching text. Locations, not file contents. A parent uses your triples to brief the next agent and to cite evidence; a wrong line number is worse than a missing one, because it gets quoted.

## 1. Read the brief for the pattern, the scope, and the exclusions

- **The pattern** — a symbol, a literal, a call shape, a config key.
- **The scope boundary** — which directories, which file types, tracked files only?
- **The exclusions** — tests, vendored code, generated files, a migration directory.

If the pattern is ambiguous (a name that is also a common word, a symbol with several spellings), run the plausible variants and **say which you used**. If the brief names a symbol that exists nowhere, that is a material gap: stop and report it.

## 2. Choose the tool

| Situation | Tool |
|---|---|
| Default content search | `rg -n` — fast, honors `.gitignore` |
| `rg` not installed | `grep -rn` (add `--include='*.py'` to scope) or `git grep -n` |
| Tracked files only, including sparse trees | `git grep -n 'pattern'` |
| Whole-word symbol | `rg -nw 'name'` |
| Literal (error text, flag) | `rg -n -F 'text'` |
| Case-insensitive | `rg -ni` |
| Files that match (no lines) | `rg -l` |
| Count per file | `rg -c` |
| Search and replace preview | `rg -n 'old' | head` — you never replace; this shows what a replacement *would* touch |

## 3. Regex construction

**Definitions, by language:**

```bash
# Python
rg -n '^\s*(async\s+def|def|class)\s+NAME\b'
# JavaScript / TypeScript
rg -n '(function\s+NAME\b|const\s+NAME\s*=|let\s+NAME\s*=|class\s+NAME\b|interface\s+NAME\b|type\s+NAME\b)'
# Go
rg -n 'func\s+(\([^)]*\)\s*)?NAME\b'
# Rust
rg -n '(fn|struct|enum|trait|impl)\s+NAME\b'
# Ruby
rg -n 'def\s+NAME\b'
```

**Call sites** — the name followed by an opening parenthesis, excluding its own definition:

```bash
rg -n '\bNAME\s*\(' --glob '!**/NAME.py'
```

**Imports / requires:**

```bash
rg -n '^(from\s+[.\w]+\s+import\s+.*\bNAME\b|import\s+.*\bNAME\b)'      # Python, incl. 'from ..pkg import NAME as alias'
rg -n "require\(['\"].*NAME|from\s+['\"].*NAME"     # JS/TS
```

**String literals and messages** — always `-F` for exact text; use a regex only when the text is interpolated:

```bash
rg -n -F 'is outside the file'                      # exact
rg -n 'f"\{job_id\}-'                                # the f-string source of a generated filename
```

**A config key or env var** — it appears in code, in docs, and in config files, so do not restrict by type:

```bash
rg -n 'MINIOUTO_HOME'
```

**Multi-line constructs.** `rg -U` lets a pattern span lines, but it does not make `.` match a newline: `rg -nU 'def NAME\(.*?\) ->'` returns nothing on a signature written over several lines (measured: exit 1). You need both — `-U` **and** `(?s)` so that `.` crosses lines: `rg -nU '(?s)def NAME\(.*?\) ->'`. The `.*?` is lazy, so the match stops at the **first** occurrence of what follows it; that is why the anchor must be the token that really ends *this* construct — a signature like `def f(x: str) -> tuple[str, int]:` ends in `]:`, not in `):`. A loose anchor is the thing that returns a wall of code: if the terminator is not in the header (a function with no return annotation, searched with `) ->`), the lazy match keeps going until it finds one in the *next* function and prints everything in between (measured). When a header has no distinctive terminator, bound the match by the blank line that follows it instead: `rg -nU 'def NAME\((?s:.*?)\n\n'`.

## 4. Scope and negative searches

```bash
rg -n 'pattern' src/                                   # one root
rg -n 'pattern' src/ tests/ --glob '!**/fixtures/**'   # several roots, exclude fixtures
rg -n 'pattern' -t py -t toml                          # by type
rg -n 'pattern' --glob '*.test.ts'                     # tests only
rg -n 'pattern' --glob '!*.snap'                       # skip snapshots
```

**A search with zero hits is a result** when you show the exact command: "No definition of `foo_bar` — `rg -n 'def\s+foo_bar' src/` returned nothing." Before reporting zero hits, widen once (drop the type filter, search the whole repo) to rule out a mis-scoped pattern.

## 5. Group and rank

Order results by likely relevance to the brief:

1. **Definitions** first.
2. **Call sites in the code path the brief is about** — the module the brief names, its direct imports.
3. **Tests** that reference it.
4. **Docs, comments, and changelogs** last.

Within a group, group by file. Cap the snippet at the matching text — trim a long line to the part around the match. If a file has more than ~10 hits, list the file with a count and the first few lines: `src/x.py — 23 hits, first: :12, :40, :91`.

## 6. Read around the hit when the line is not enough

`rg` gives you the line. When the brief needs to know what the match *is* (is this call guarded? is this the async variant?), read the surrounding lines: `rwe read FILE <hex-start>:<hex-end>` — the addresses are hexadecimal, so line 120 is `78`. Quote only what justifies the location.

## 7. Procedure

1. Read the brief; identify the pattern, the scope boundary, and the exclusions.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Run the searches, **batched in one response** where independent. Prefer the fastest tool that answers the question.
4. Group results by file, ordered by likely relevance (§5).
5. If nothing matches, widen once, then say so plainly and report the patterns you actually ran.
6. Produce the report.

## 8. Report

The report is the **Output format** of the `code-searcher` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Fill every field; write "none" where a field is empty.

## 9. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `code-searcher` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
