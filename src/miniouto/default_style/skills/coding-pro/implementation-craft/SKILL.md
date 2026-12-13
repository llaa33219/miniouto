---
name: implementation-craft
description: Read this at the start of every editor task — whenever you must implement a brief's change with the smallest complete diff and report it verified. Covers the read → edit → verify loop, planning the smallest complete change, matching project conventions, editing safely with rwe (addresses, multi-line blocks, heredocs, common mis-edits), adding focused tests, inspecting the diff for scope creep, and the editor report format.
---

# Implementation craft

Working method for implementing a brief's change: the smallest complete diff, verified with real commands, reported as verified. This skill is the *how*; the role's hard rules in your prompt are binding and are not repeated here.

The diff is the contract. Every line you add must be traceable to the brief.

## 1. Read the brief — and extract the contract

Read it in full, once. Write down four things before touching a file:

| From the brief | You get | You will need it for |
|---|---|---|
| TASK + EXPECTED OUTCOME | the destination: the exact files and the exact behavior | planning; the scope fence |
| Verification commands | the commands, and what "pass" looks like | the done decision — run them in §6, in this order |
| MUST DO | the required acts | the final compliance check |
| MUST NOT DO | the fence | the diff review |
| CONTEXT | working directory, patterns, constraints, the matching skill | where to resolve paths; what to mimic |

- **Paths are relative to the brief's working directory.** Resolve them there. Report absolute paths.
- **If the brief names a skill, read its `SKILL.md` now**, from the root that listed it, and follow it. If another listed skill clearly matches, do the same.
- **Minor gap** (a name, a placement the conventions settle) → state the assumption in the report and proceed.
- **Material gap** (the brief is underspecified on requirements, design, behavior, security, or compatibility; the verification is missing or ambiguous; a named file does not exist) → **stop and report**. Do not pick verification commands yourself. Do not guess.
- **Never ask the user questions.** The parent owns any user clarification.

## 2. Read before you edit

Never modify a file you have not read. Read every file you intend to modify, and enough around it to learn the conventions:

1. **The target file, fully** — `rwe read FILE`. For a long file, read it in ranges; read the whole range the edit touches plus the function or class around it.
2. **A sibling that already does the same thing** — the pattern to mimic. The brief's "follow the pattern in `file:lines`" is the fastest source.
3. **The tests for this area** — where a new test goes, how fixtures are built, how the suite is invoked.
4. **The manifest** (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`) — before assuming a dependency exists. It does not exist until you have seen it there.
5. **The instruction files** — `AGENTS.md` and any nested copy for the directories you touch. They are binding and read-only.

Batch the independent reads into one response.

**Learn the conventions** you will be held to: naming, typing, error handling, module boundaries, test layout, the formatter's line length, import style. Match the project's — not yours.

## 3. Plan the smallest complete change

Before the first edit, write the plan as a list of concrete edits:

```
1. src/x/a.py   — add _thing(path) -> Path | None after _other (l. 210); None on missing
2. src/x/a.py   — call _thing in _run (l. 96), replacing the inline Path(...)
3. tests/x/test_a.py — one test: _thing on a directory returns the generated name
Verification: uv run pytest tests/x/test_a.py -q -p no:randomly
```

**Smallest** — the fewest lines and files that satisfy TASK and MUST DO. No drive-by refactor, no adjacent reformat, no side-effect renames.

**Complete** — not partial. A change that does what was asked is complete; a change that also does what would be nice is scope creep.

Test for each planned edit: *"Is this line required by the brief?"* If the honest answer is "it improves the code", cut it. When the change is complete and verified, stop — no extra passes, no extra polish, no unrequested improvements.

A real problem you notice outside the brief goes under "Notes / risks" in the report, not into the diff.

## 4. Edit with `rwe`

All text edits go through `rwe` via Bash. Read before every edit and use the addresses that read just printed — **addresses are not stable across edits; re-read after each one.**

### 4.1 Address form

`rwe edit FILE OLD NEW [OLD NEW …]` — arguments come in **pairs**.

- **OLD** — the original lines copied **byte-exactly** from a fresh `rwe read`: the `HEX: content` lines, one contiguous run per OLD. Addresses are 1-based hex (`0a` = decimal 10).
- **NEW** — the whole replacement block as **one** argument: plain lines, no prefixes. `''` deletes the addressed lines.
- Every OLD/NEW pair addresses the **same original snapshot**, even when an earlier pair adds lines. Pair order does not change the result.
- A mis-edit guard compares every OLD line byte-for-byte: one mismatch rejects the **whole command** and leaves the file unchanged.

### 4.2 One-line and block edits

```
rwe edit src/x/a.py '0a4:     return Path(x)' '    return _thing(x)'

rwe edit src/x/a.py '0b1: def _run(x):
0b2:     return Path(x) / "y"' 'def _run(x):
    """Resolve the target, or None when x names nothing."""
    return _thing(x)'
```

### 4.3 Multiline input via heredoc

For source code, shell-sensitive content, or many quotes, pass a block through a quoted heredoc. **At most ONE argument among all the OLD and NEW arguments may be `-`.**

```
# NEW from stdin
rwe edit src/x/a.py '0b1: def _run(x):' - <<'RWE_BLOCK'
def _run(x: str) -> Path | None:
    """Resolve the target, or None when x names nothing."""
    return _thing(x)
RWE_BLOCK

# OLD from stdin — when the original lines carry quotes that are awkward to escape
rwe edit src/x/a.py - 'replacement line' <<'RWE_BLOCK'
0b1:     old line with "double" and 'single' quotes
0b2:     another old line
RWE_BLOCK
```

**Pick a delimiter that does not occur in the content.** A quoted heredoc ends at the *first* line equal to its delimiter. If the file you are writing itself contains a heredoc example that ends with `EOF`, an outer `<<'EOF'` is cut short there — and every remaining line of your content is then executed by the shell as commands. Use a distinctive delimiter (`RWE_BLOCK`, `SKILL_DOC_END`), and check the written file's line count after any heredoc write.

### 4.4 New files

`rwe write FILE CONTENT` — fails if FILE exists and creates no parent directories. Create the directory first: `mkdir -p path/to/dir`. For multiline content: `rwe write FILE - <<'RWE_BLOCK' … RWE_BLOCK`.

Never remove an existing file to make `write` possible — use `edit`.

### 4.5 Mis-edits to avoid

Each of these either rejects the whole edit (nothing is half-applied) or does the wrong thing:

| Mistake | What happens | Do instead |
|---|---|---|
| Copying OLD from memory or from an earlier read | `line N does not match … file left unchanged` | Always copy from the read you just did. |
| Treating two adjacent lines as two separate OLDs | The second OLD does not match | A contiguous region is **one** OLD with all its lines. |
| Dropping a backtick or changing a quote inside OLD | Does not match | Byte-exact. Paste, do not retype. |
| Reusing addresses from before an edit | Edits the wrong lines | Re-read after every edit. |
| `OLD` being a substring of a line, without the `HEX: ` prefix | `expected 'HEX: original content'` | OLD is whole lines, each with its `HEX: ` prefix. |
| `write` onto an existing path | Fails by design | `edit`. |
| Heredoc body indented | Leading spaces become file content | Start the body at column 0. |
| Outer delimiter also present in the content | The heredoc ends early; the rest runs as shell commands | Use a distinctive delimiter (§4.3). |

### 4.6 What `rwe` does not do

It supports replacement and deletion — not append, regex substitution, search, or whole-file overwrite. When an unsupported transformation is genuinely required, use the narrowest authorized Bash operation, then `rwe read` to verify the result.

It validates every pair and the whole file as UTF-8 before saving, preserves untouched lines and line endings, and writes atomically. It does not lock the file: re-read before editing and never edit the same path concurrently. Exit `0` = success, `1` = validation/runtime error, `2` = usage error. Surface errors verbatim.

## 5. Add the test

Skipping tests to save time is a hard failure.

- **Add or update focused tests for the changed behavior** — in the project's existing test layout, following its fixtures and naming.
- **Test the behavior, not the implementation.** One test per observable case the brief names; include the edge the change is about.
- **Prove the test can fail**: run it with the change reverted (or before applying the fix) → it must fail; with the change → it passes. Record both runs. If you set the change aside to do this, `git stash` is a write to the working tree — do it carefully: `git stash push -- <only the production files you changed>`, never a bare `git stash` (it removes a new test in a tracked file too, and the run passes for having run nothing), and confirm the restore afterwards. A read-only role never stashes; the editor owns this step.
- Run only the tests you need — the brief's verification commands, plus the new file. Do not run the whole suite unless the brief asks for it.

## 6. Verify

Run the brief's verification commands **end to end**, in the brief's order. Capture actual stdout/stderr and exit codes.

- Run each command for real. Never report output you expected rather than output you got.
- A failing command: read the real error, form one hypothesis, fix minimally, re-run. After two failed fix attempts on the same bug, stop and report with the full symptom history — do not attempt a third guess.
- When that failing command is a bug the brief asked you to fix, the short rule above is not the whole loop — read the `debugging` skill and follow it: minimal reproduction first, `git bisect` when a known-good commit exists, isolate to the line where the value first goes wrong, one change per turn, then the no-regression check.
- When the change's behavior is uncertain **before** you edit it — two plausible approaches, an API you have not used at this version — do not pick one and hope the check catches it: read the `experimentation` skill and settle it with an isolated `/tmp` experiment and a control run first. The real edit comes after the verdict.
- A command that cannot run (missing tool, no network, no credentials) → **"not verified"**, stated with the reason. Never substitute a different command and present it as the brief's.
- Exercise the real surface where the brief asks for it — a CLI change is run as the CLI, a library function through a driver.

## 7. Inspect the diff

Before the report, read your own diff as a reviewer would:

```
git status --short          # exactly the files the brief names — nothing else
git diff --stat
git diff                    # read it end to end
git diff --check            # whitespace errors
```

Walk it against the fence:

- Every changed file is in the brief's EXPECTED OUTCOME. An unexplained file is scope creep.
- Every hunk traces to TASK or MUST DO.
- No reformatting of untouched lines, no renamed variables, no reordered imports, no "cleanup".
- Each MUST NOT DO item: clean.
- No debugging prints, no commented-out code, no stray `print`.
- New files are not untracked-and-forgotten: `git status` shows them as `??`; list them in the report.

## 8. Report

The report is the **Output format** of the `editor` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Done** — the outcome, in one line. If the task is not complete, say exactly what is and is not.
- **Files changed** — absolute paths, new files included.
- **Verification** — each command and its real output, abbreviated to the signal. Failures verbatim.
- **Behavior delivered** — what the caller now observes.
- **MUST DO / MUST NOT DO** — one entry per item. Never blanket "compliant" without having walked the list.
- **Notes / risks** — assumptions you made, what is unverified or fragile, and problems outside the brief that you did **not** fix.

No unverified claims. The real output is the evidence. Match the brief's language.

This is your final message — the orchestrator is not waiting interactively and will not ask a follow-up.
