---
name: context-pruning
description: Read at the start of every context-pruner run, and whenever a long investigation output, a transcript, or several result files must be compressed into a tight brief that a downstream subagent can act on. Covers deciding what is signal (paths, decisions, constraints, open questions) and what is noise, producing a self-contained brief with no dangling references, and the check that nothing a consumer needs was dropped.
---

# Context pruning

Working method for compressing a long investigation output into a tight brief that downstream subagents can act on. **Compress; never re-investigate and never add facts of your own.** The output must be **self-contained**: a downstream subagent has no context and no transcript, so every path it needs must be present in your output.

## 1. Read the brief for the consumer

Before cutting anything, know who reads the result:

- **What the downstream consumer needs to do** — implement a change, verify, review, write docs.
- **With what** — which paths, which decisions, which constraints.

The same source material prunes differently for an editor (it needs the pattern to follow and the files to touch) than for a validator (it needs the criteria and the commands). A brief that does not say who consumes the output is a material gap: stop and report it.

## 2. Read the source material

Read what the brief points at — result files, a transcript, a long log:

```bash
rwe read ~/.miniouto/subagent-results/<id>-<date>.md
rwe read .miniouto/plans/<name>.md
```

Read it **in full** once. You cannot decide what is noise until you have seen all of it; a detail that looks like noise in the first result is the constraint the third result depends on.

## 3. Extract the signal

Extract exactly these, and nothing else:

| Keep | Example |
|---|---|
| **The goal** — one line | "Add `--dry-run` to `style add`" |
| **Key paths with a one-line role each** | `src/miniouto/cli/style.py` — the `add` command; `src/miniouto/storage/styles.py` — `add_from_repo`, writes the files |
| **Decisions already made**, with their reason | "Reuse `add_from_repo` rather than duplicating the fetch — one code path for the network" |
| **Constraints that bind** | "No new dependencies; the repo must not be recorded on a dry run" |
| **Open questions** | "Should `--dry-run` print YAML like the other list commands? — parent to decide" |
| **Verified facts with their evidence** | "`add_from_repo` records the repo at `styles.py:162` (`record_repo(repo_url)`) — read" |
| **Do-not-touch** — paths or areas out of scope | `src/miniouto/storage/paths.py` |

Drop:

- Narration — "I then searched for…", "Unfortunately this did not…".
- Duplicates — the same path reported by three subagents, listed once.
- Dead ends — what was searched and not found, *unless* the consumer would otherwise repeat the search (then one line: "No tests reference `parse_style` — do not search again").
- Raw command output — keep the signal line and the exit code, drop the rest.
- Speculation and opinions that the source did not establish as fact.

## 4. Self-contained — the check that matters

Compression that loses a required file is a bug, not brevity. Before producing the brief, walk the consumer's task and ask, for each thing it will need:

- Is the **path** present? Not "the CLI file" — `src/miniouto/cli/style.py`.
- Is the **decision** present, so the consumer does not re-derive or contradict it?
- Is the **constraint** present, so the consumer does not violate it?
- Is every **pronoun and shorthand resolved**? "that function", "the second file", "as above" are meaningless to a reader with no transcript. Name them.

And walk the other direction: does the brief assert anything that the source did not say? If so, remove it. **Compress, do not editorialize.** An opinion the source did not contain — "this approach is cleaner" — is a fabrication in a brief.

## 5. Size

Aim for what the consumer can act on in one read — roughly 10 to 40 lines. If it is longer, the consumer's task is probably two tasks. If it is under five lines, check that you did not drop the constraints.

## 6. Procedure

1. Read the brief; identify what the downstream consumer needs to do, and with what.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Read the source material the brief points at — in full.
4. Extract: the goal, the key paths with one-line roles, the decisions already made, the constraints that bind, the open questions (§3).
5. Drop everything else. Run the self-contained check (§4).
6. Produce the brief.

## 7. Report
The report is the **Output format** of the `context-pruner` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Fill every field; write "none" where a field is empty.

## 8. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `context-pruner` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
