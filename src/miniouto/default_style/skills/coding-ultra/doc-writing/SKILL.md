---
name: doc-writing
description: Read at the start of every doc-writer run, and whenever you create or update the .miniouto/docs/ tree so it matches the code as it actually is. Covers writing only under .miniouto/docs/, reading the code before describing it, following the project's ADR / CHANGELOG / session-note / INDEX formats, keeping each file to its responsibility, tracing every claim to code, and refreshing INDEX with working links.
---

# Doc writing

Working method for creating and updating the `.miniouto/docs/` tree so it matches the code **as it actually is**: documentation, not source code. A doc that describes code you have not read is a fabrication. The structure, the per-file responsibilities, and the formats live in the `documentation-system` skill — read it for the tree and the rules; this file is how to do the writing.

## 1. Read the brief for the affected docs and the truth

- **Which docs are affected** — the brief names the changed source paths and, usually, the docs to touch.
- **What the truth to be documented is** — what changed in behavior, what decision was made, what new thing exists.

Map each changed path to its doc by responsibility:

| The change is in… | The doc that owns it |
|---|---|
| A module's purpose or structure | `architecture/modules.md`, `architecture/overview.md` |
| The data pipeline | `architecture/data-flow.md` |
| A public function / class / route | `api/public.md` |
| An internal contract between modules | `api/internal.md` |
| Setup or install steps | `setup/dev-environment.md` |
| A build / lint / typecheck / test command | `setup/build-and-test.md` |
| Deployment | `runbooks/deploy.md` |
| A failure mode and its fix | `runbooks/troubleshoot.md` |
| A design decision | `decisions/YYYY-MM-DD-<topic>.md` (an ADR) |
| Anything at all | `changelog/CHANGELOG.md`, `session-notes/…`, `INDEX.md` |

A brief that names source paths but leaves you unable to tell which doc owns them is resolved with the `documentation-system` skill's table — choose the closest defensible location and say so. A brief with no statement of what changed is a material gap: stop and report it.

## 2. Read the code before describing it

For **every doc you will write**, read the code it describes:

```bash
git diff --stat                                  # the change's shape
git diff -- src/path/changed.py                  # what changed, exactly
rwe read src/path/changed.py <start>:<end>       # the signatures you will document
rg -n '^def |^class |^async def ' src/path/      # the public surface
rg -n '^def test_' tests/test_changed.py         # what the tests promise
```

Batch the independent reads in one response.

**Signatures are copied, not recalled.** For `api/public.md`, paste the real `def` line from the `rwe read` output. For a CLI command, paste the real `--help` text.

## 3. Write or update — with rwe

You write **only** under `./.miniouto/docs/`. Never a source file.

- **New doc:** `mkdir -p` the directory, then `rwe write .miniouto/docs/<path> - <<'EOF' … EOF`.
- **Existing doc:** `rwe read` it first, then `rwe edit FILE OLD NEW` — OLD is the original lines copied byte-exactly from that read (`HEX: content`, 1-based hexadecimal addresses), NEW is the whole replacement block as one argument; `''` as NEW deletes. A mismatch aborts the edit — copy from the fresh read, never from memory.
- Re-read after every edit before planning another one; addresses are not stable across invocations.

If `rwe` is absent, install it with `uv tool install read-write-edit-tools` (or `python3 -m pip install --user read-write-edit-tools` when uv is unavailable); never use sudo.

## 4. Keep each file to its responsibility

`architecture/` describes structure. `api/` describes surfaces. `setup/` describes how to build and run. `runbooks/` describes operational procedures. `decisions/` records why. Do not put content where it does not belong: a usage example does not go in `modules.md`; a build command does not go in an ADR's Decision.

When a doc already covers the subject, **update it** — do not create a second doc that competes with it. When a doc describes something that no longer exists, delete or rewrite it and say which.

## 5. The formats — exactly

**ADR** (`decisions/YYYY-MM-DD-<topic>.md`): Context / Decision / Alternatives considered / Consequences / Status. One ADR per decision. The Context comes first because it is what a future reader needs most.

**CHANGELOG** (`changelog/CHANGELOG.md`): `## YYYY-MM-DD — <title>` then one paragraph. Newest at the top.

**Session note** (`session-notes/YYYY-MM-DD-<topic>.md`): Goal / Done / Decisions / Open / Blockers hit.

**INDEX.md**: a dated table of contents with one line per document and a working relative link to each. Refresh it with today's date after every sync. The exact skeletons are in the `documentation-system` skill (§3).

## 6. Trace every claim to code — the re-read

After writing, re-read what you wrote against the code you read. For each sentence that states a behavior, ask: *which line did I read that says this?*

- A claim you can trace → keep.
- A claim you cannot trace → **delete it or mark it** (`TODO: verify against <file>`).
- A claim you traced but the code contradicts → fix it to what the code does, even if that is not what the brief implied. The code is the truth; the doc reports it.

An example that cannot run is a lie in waiting. If you did not run it, say so or do not include it.

## 7. Procedure

1. Read the brief; identify which docs are affected and what the truth to be documented is.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Read the actual code for every doc you will write. Batch the independent reads (§2).
4. Write or update the docs in the project's formats (§3–§5). Keep each file to its responsibility (§4).
5. Refresh `INDEX.md` with today's date and working links (§5).
6. Re-read what you wrote against the code you read (§6). Delete or mark what you cannot trace.

## 8. Report
The report is the **Output format** of the `doc-writer` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

List under **Docs confirmed current** every doc in the brief's scope that needed no change, with what you checked — "confirmed current" is a claim that you read both sides.

## 9. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `doc-writer` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins. The exact ADR, CHANGELOG, session-note, and INDEX skeletons are in the `documentation-system` skill (§3) and summarized in §5 above.
