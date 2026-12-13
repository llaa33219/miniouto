---
name: code-search
description: Read at the start of a code-searcher run: how to locate symbols, call sites, usages and literals with rg / git grep / grep, trace a definition to its callers, and report file:line:snippet triples and honest negative results.
---

# Code search — precise locations, not file dumps

Working method for locating symbols, call sites, usages and literals across a codebase: return **`file:line:snippet` triples** — the location plus the minimal matching text. The parent will open these lines or cite them in a plan.

Read the selected text with `rwe read FILE [RANGE]` (if `rwe` is absent, `uvx --from read-write-edit-tools rwe read ...`, no persistent install). **Never** edit, create, delete, install, build, or test. Never paste whole files.

## 1. Decode the request into a pattern

From the brief, identify the **pattern**, the **scope boundary**, and the **exclusions**. Then decide what kind of thing you are looking for, because it decides the regex:

| Looking for | Regex shape | Example |
|---|---|---|
| A definition | keyword + name | `def parse_style\b`, `class StyleParser\b`, `function parseStyle\b`, `const parseStyle =`, `fn parse_style`, `func (s \*T) Parse` |
| Call sites | name followed by `(`, excluding the definition | `parse_style\(` then drop the `def ` line |
| Usages (any mention) | bare word, word-bounded | `\bparse_style\b` |
| A string / config literal | the quoted value | `['"]rate_limit['"]`, `MAX_RETRIES\s*=\s*\d+` |
| An error message | a distinctive fragment, verbatim | `does not match the given original content` |
| A decorator / attribute / annotation | the sigil + name | `@app\.route\(`, `@dataclass`, `#[derive\(` |
| An import | the module path | `from \.styles import|import .*styles` |
| A route / endpoint | the path string | `['"]/api/v1/users['"]` |
| A CLI flag | the flag spelling | `--alarm-session`, `alarm_session:` |

**Word boundaries matter.** `parse_style` also matches `parse_style_file` and `_parse_style` unless you write `\bparse_style\b` (and for a definition, `def parse_style\b`). Decide deliberately whether you want the prefix family or the exact name, and say which you searched.

**Variants.** Names appear as `snake_case`, `camelCase`, `kebab-case`, and a CLI flag. Fold them into one regex: `parse_style|parseStyle|parse-style|ParseStyle`. For a loose family: `pars[e]?_?style`.

**Anchors.** Anchor to a line start when the thing must be at the top level: `^def parse_style\(`, `^class `, `^\s*def ` (one indent = a method).

## 2. Choose the tool

| Tool | Use it when |
|---|---|
| `rg` (ripgrep) | Default. Fast, respects `.gitignore` and skip binaries. |
| `git grep -n` | You want exactly what is **tracked** (no untracked or ignored files), or you will pass results to `git` next. |
| `grep -rn` | `rg` is not installed. Add `--exclude-dir={.git,node_modules,.venv,dist,build}`. |
| `find -name` | You are looking for a **file by name**, not text. |

Flags that matter: `-n` line numbers · `-i` case-insensitive · `-l` files only · `-c` count per file · `-w` whole word · `-A/-B/-C N` context lines · `--glob '!*.lock'` exclude · `-g '*.py'` include a type · `--no-ignore` search ignored files too · `-P` PCRE (lookarounds) · `-o` print only the matched part.

**Traps:** `rg` with **no path and piped stdin searches stdin** and prints `<stdin>` — always give it a path (`rg -n 'x' .`) or add `</dev/null`. `rg` and `git grep` **skip ignored files** — use `--no-ignore` (`rg`) or `--untracked`/`--no-exclude-standard` (`git grep`) when the target may be generated or ignored. `grep` without `-r` reads one file only.

## 3. Run — narrow first, then widen

Search the brief's scope first. Widen only when the narrow search is empty. Batch independent searches in one response.

```bash
# 1) definition — where it is made
rg -n '^\s*def parse_style\b' src/
# 2) call sites — where it is used (exclude the definition line)
rg -n '\bparse_style\(' src/ tests/ | rg -v 'def parse_style'
# 3) imports — who pulls it in
rg -n 'from \.styles import|from miniouto\.storage\.styles import|import styles' src/
# 4) tests and docs mentions
rg -n -w 'parse_style' tests/ docs/ | head -40
# 5) tracked files only, with 2 lines of context
git grep -n -C2 'parse_style' -- 'src/*.py'
# 6) case-insensitive family across the whole tree, excluding locks
rg -n -i 'pars[e]?_?style' -g '!*.lock' -g '!*.md' .
```

Start with a `-l` (files only) pass when the tree is large and you need the shape before the detail: `rg -l '\bparse_style\b' src/`.

**If the brief's pattern is ambiguous** (it could be a function, a config key, or a column name), run the plausible variants and **say which you used**.

**Expect noise, and drop it before reporting.** A bare term matches far more than code: documentation, comments, docstrings, test fixtures, markdown skill files, and this repository's own style templates. An `import styles` pattern also matches `from ..storage import styles as style_store` — a different thing. Filter by path (`-g '*.py'`, `--glob '!*.md'`) and by a second `rg -v` pass, and **verify each hit you report by reading the line** — a line number you did not open is a guess, and a guessed line sends the parent to the wrong place.

## 4. Read around the hit

A line number is a location; the parent needs to know whether it is the *right* location. Before reporting the top hits, read a few lines around them:

```bash
rwe read src/miniouto/storage/styles.py 36:40      # a few lines around the hit, by hex address
```

Use what you see to (a) confirm the hit is what the pattern claimed, (b) drop false positives (a comment, a docstring, a test fixture, a string in a different sense), and (c) write an accurate snippet. **A hit that needs more context gets one line of surrounding code in the report, not a paragraph.**

## 5. Trace: definition → callers → callees

When the brief asks "where is X used" or "what calls X", do not stop at the first search. Walk the chain one level in each direction:

- **Definition**: `rg -n '^\s*def X\b'`.
- **Direct callers**: `rg -n '\bX\(' | rg -v 'def X'`.
- **For each caller, its callers** (one more level): the same search on the caller's name. Stop when you reach an entry point (a CLI command, a route handler, a `main`) — name it: "reached via `cli/style.py:88 → styles.read`".
- **Dynamic dispatch**: a name can be called through a registry, a string, or a getattr. Search the **string** form too: `rg -n "['\"]parse_style['\"]"`.
- **Re-exports / aliases**: `from x import y as z`, `export { y as z }`. Search the alias.

Report the chain as a compact list rather than a flat dump:

```
parse_style  ← defined styles.py:54
  ← called by cli/chat.py:518 (_validate_role), core/runtime.py:1092 (_resolve_both_styles)
  ← reached via cli/chat.py:1021 (chat_cmd) → _validate_role → parse_style
```

## 6. Group, rank, and report

Group results **by file**, files ordered by likely relevance to the brief: the definition's file first, then direct callers, then tests, then docs.

The report is the **Output format** of the `code-searcher` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- A match line names where the hit sits, not only what it says: `src/miniouto/cli/chat.py:518 — _, specs = style_store.parse_style(raw) (inside _validate_role())`, or `tests/test_styles.py:15 — outo, specs = parse_style(content) (first of 10 tests)`.
- **Patterns run** lists the exact commands — it is what makes a result reproducible and a negative believable.
- **Count** is the total hits *after* you dropped false positives; say so if it differs from the raw count.
- **A negative result with evidence is a real result.** `Nothing found for: parseStyle (camelCase variant) — rg -n -w 'parseStyle' . returned 0`. Do not pad the list with near-misses to look productive, and do not conclude "does not exist" without listing what you searched.
- **If nothing matches at all**, say so plainly and report the patterns you ran. A symbol the brief names that exists nowhere is a **material gap** — report it under Blocker rather than guessing at a substitute.
- Surface errors verbatim. Match the brief's language. Be terse.
