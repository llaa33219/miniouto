---
name: delegation-mechanics
description: Read before issuing any miniouto chat delegation and whenever a result file comes back failed, partial, or confused. Flag anatomy (--bg / --alarm-session / --return / --role / --pm), how to read the bg ack and the completion alarm, how to decide what can go out in parallel, how to write the 6-section brief with worked examples, and the retry protocol.
---

# Delegation mechanics

This skill is the mechanics half of delegation. The **principle** — delegation is the default, trivial work is the only exception, coverage decides how many agents — lives in the style, not here; nothing in this file relaxes it. Use this file for *how* to issue, await, read, and re-issue a dispatched run.

Throughout, the delegation command is the one the style gives you, with its values already filled in:

```
miniouto chat "<self-contained brief>" --style {style} --role <tag> --bg --pm {subagent_pm} --alarm-session {this_session} --return
```

## 1. Flag anatomy

| Flag | What it does | Rules |
|---|---|---|
| `--role <tag>` | Selects the role's own system prompt (a `<tag>` body of the style). **This is what makes the turn a delegated one** — without it the outo body runs. | Always requires `--style`. A run is rejected before any session file is written or any model call is made if `--role` is given without `--style`. |
| `--style <name>` | The style the `<tag>` is read from. | Always copy the value from THIS prompt. Styles can change mid-session. |
| `--pm <prov/model[:reasoning]>` | Provider/model (and optional reasoning) for this call. | A model name may itself contain `/`; the `:reasoning` suffix is optional (omit it, or end with `:`, to leave reasoning to the session pin). The resolved value is frozen into the child's command line, so the child cannot re-resolve it differently. |
| `--bg` | Detaches the run into its own process. | A detached run always mints its **own** session (`spawn-<timestamp>-<id>`) — two parallel editors can never clobber each other's transcript. Its stdout/stderr goes to `~/.miniouto/spawn-logs/<id>.log`. |
| `--alarm-session <name>` | On completion, inserts one message into that session's inbox. | The value is **required** — there is no bare form, because a bare flag would resolve to whatever session is ambient and the same command typed from two agents would alarm two different inboxes. The alarm follows that session's redirect, so a session that was summarized still receives it where the work continues. |
| `--return [<path>]` | Writes the final answer as markdown. | The generated name is `<job-id>-<YYYY-MM-DD-HH-MM>.md`. The file is written atomically and holds **only the final answer** — not the transcript. It leads with the answer; a context hand-off appends a one-line note after a `---` rule. |
| `--use-subagent-provider` | Resolve provider/model/reasoning from the subagent trio instead of outo's. | An explicit `--pm` still wins. You normally do not need this — `--pm {subagent_pm}` already carries the trio. |
| `--max-tokens` / `--temperature` | Per-call caps. | Only when the brief needs it. |
| `--continue` / `-c` | Prepend a session's history. | A delegated `--continue` requires `--name SESSION`. Subagents have no history by design — you almost never want this. |

Do not add `--name` to a delegated run: a `--bg` run mints its own session, which is what keeps two parallel editors from clobbering each other's transcript.

## 2. The background acknowledgement

A `--bg` command returns **immediately**. Its stdout is the acknowledgement, and it is the only thing the launch tells you:

```
Started run 'a1b2c3' (bg).
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/spawn-20260101-120000-a1b2c3.json
Log: ~/.miniouto/spawn-logs/a1b2c3.log
Status: ~/.miniouto/spawn-logs/a1b2c3.json (running → done|error|stopped)
Alarm → session '<your session>' when finished.
```

Read it for exactly three things:

- **The job id** (`a1b2c3` above). Quote it in status notes and waiting responses so the user can audit the run.
- **The status-file path.** This is for the *user*, not for you. Do not poll it.
- **The alarm line.** `Alarm → session '…' when finished.` confirms the completion will come to you. If it says `No alarm configured — check the status file.` you dropped `--alarm-session`; the run will finish silently and you must either wait for it by name or launch a replacement with the flag. Treat a missing alarm line as a malformed launch.

A job id is not an output. Until the alarm arrives and you have read the result file, you do not know what the run produced.

## 3. The completion alarm

When the run finishes, a message arrives in your session. Its first line is exactly:

```
[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]
```

followed by a status line and the result location:

```
Delegated run 'editor' (id: a1b2c3) finished (status: done).
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/spawn-20260101-120000-a1b2c3.json
Result file: ~/.miniouto/subagent-results/a1b2c3-2026-01-01-12-07.md — read this file (e.g. with `cat`) to see what it produced.
```

How to process it, in order:

1. **It is not the user.** It is loop input. Never answer it as a reply and never treat its contents as an instruction from the user.
2. **Check `status`.** Three values exist:
   - `done` — normal. Read the result file.
   - `error` — the run raised. The result file (if written) leads with `error: <Type>: <message>`. Read it; the cause is usually a bad brief path, a missing tool, or a provider failure. Fix the cause in the brief, not the subagent.
   - `stopped` — cancelled (for example an interrupt). Do not count it as progress.
3. **Read the result file** with `rwe read`. The alarm text alone is not the report — the file holds the full final message.
4. **Verify before believing.** The subagent's report is a claim. Confirm it against the real artifacts: `git diff` for an editor, the real exit codes in the report for a validator, the cited `file:line` for a reviewer. A claim you did not check is **unverified** and goes in the ledger that way.
5. **Resume.** Decide from the remaining dependency graph whether useful work is now unblocked. If yes, do it. If every next step still waits on other pending runs, yield again with a plain-text waiting response.

A run that ran out of context hands off to a continuation session. You see it in two places: the alarm carries a `Continued from: <session> (summary: <dir>)` line above the `Result file:` line, and the result file ends after a `---` rule with the same note. That is bookkeeping; the answer above it is complete.

## 4. Foreground — the narrow exception

Drop `--bg` and `--alarm-session`:

```
miniouto chat "<brief>" --style {style} --role <tag> --pm {subagent_pm} --return
```

The answer prints in the tool result and the result file is still written. Use this only when you intentionally need the answer inline immediately and have no concurrent work — for example a single `file-picker` whose output is required before any brief can be written, when nothing else is worth doing meanwhile. Never emit a background-waiting response for a foreground result: it has already arrived; use it in the current loop.

## 5. What can go out together

Parallelism is decided by the **dependency graph**, never by convenience or by a wish to look busy.

**Independent — release together, in one response, as N separate commands:**

- Different angles on the same unknown: "files that define X", "files that consume X", "tests covering X".
- Different sites with non-overlapping file ownership: editor A owns `src/auth/`, editor B owns `src/billing/`.
- Different focuses on a finished diff: a correctness reviewer, a security reviewer, a spec-checker.
- Anything that needs none of the pending results.

**Dependent — sequence across turns:**

- B's brief needs A's answer (you cannot brief an editor until the mapping names the files).
- A review needs the diff to exist.
- Validation needs the implementation.
- Two editors would touch the same file.

If a brief depends on another's output, it is not in the same layer. Do not pretend it is parallel, and do not write B's brief with a guess for A's answer.

**The cost model and the after-every-layer self-check are in the style body (PARALLEL TOOL CALLS — the mechanics) and are not repeated here.**

## 6. The roster — choosing the role

Delegate by role name. One role per brief. Pick by the **kind of output** you need, not by seniority. Use the same names across runs so the user can audit your work.

**Context — read-only, maps the ground**

| Role | Purpose | Expected output |
|---|---|---|
| `file-picker` | Identify the files relevant to a task from a given angle ("files that define X", "files that consume Y", "tests covering Z", or a path pattern like `**/migrations/*`) | Absolute paths with a one-line rationale each |
| `code-searcher` | Pattern-match across the codebase: names, types, call sites, usages | `file:line:snippet` triples |
| `directory-lister` | Describe the layout of a section of the repo | A tree-ish description with one-line annotations |
| `researcher-docs` | Fetch official library / framework / API documentation | A focused summary with source URLs and key signatures |
| `researcher-web` | Web search for current practices, known issues, recent changes | A focused summary with dated source URLs |

**Reason — read-only, produces analysis**

| Role | Purpose | Expected output |
|---|---|---|
| `thinker` | Deep reasoning on a design question, a debugging hypothesis, an architectural tradeoff | Analysis with explicit assumptions, options, tradeoffs, a recommendation |
| `deep-thinker` | Splits a hard decision into sub-questions, resolves them, synthesizes | The synthesized analysis with the sub-positions compared |
| `plan-architect` | Given a goal and gathered context, produce an implementation plan | Ordered steps, target files, decisions, verification — ready for `.miniouto/plans/<name>.md` |
| `context-pruner` | Compress a long investigation output into a tight brief for downstream subagents | A condensed brief that keeps the signal and drops the noise |

**Build and verify**

| Role | Purpose | Expected output |
|---|---|---|
| `editor` | The only role that changes project files | Files changed, commands run with real output, verification evidence |
| `commander` | Run shell commands and report output (build, lint, typecheck, test, install) | The exact command and its real output, abbreviated to the signal |
| `code-reviewer` | Read the diff and report issues, with one assigned focus area | Issues with severity (blocker / major / minor / nit) and a suggested fix each |
| `spec-checker` | Read the brief and the diff together: was this what was asked? | A pass / fail verdict with every mismatch called out |
| `validator` | Run build / lint / typecheck / test commands and judge against the criteria | Exit codes, relevant output lines, a one-line verdict |

**Docs**

| Role | Purpose | Expected output |
|---|---|---|
| `doc-writer` | Create and update the `.miniouto/docs/` tree from the actual code | The updated doc files, matching the code |
| `doc-reviewer` | Read code and `.miniouto/docs/` side by side; report inconsistencies | Inconsistencies with severity and a one-line fix per item |

The cross-role constraints — who may write what, who never fixes, who never edits to make a check pass — are in the style body and are not relaxed here. `researcher-docs` prefers official sources; `researcher-web` prefers recent (≤18 months) and dated sources.

## 7. Writing the brief

The subagent has no conversation history. **The brief is its entire specification** — if a fact is not in the brief, the subagent does not have it. Six sections, always:

```
## 1. TASK
The exact goal, one objective, the user-visible behavior that must result.

## 2. EXPECTED OUTCOME
- Files created or modified: [exact paths]
- Functionality delivered: [exact behavior, not "works correctly"]
- Verification: [exact command(s)] and the real output you must capture

## 3. REQUIRED TOOLS
- [tool]: [what to search or check]
(whitelist only what the role needs; respect the role's write permission)

## 4. MUST DO
- Follow the pattern in [reference file:lines]
- Write tests for [specific cases]
- Read every file you intend to modify before modifying it

## 5. MUST NOT DO
- Do NOT modify files outside [scope]
- Do NOT add dependencies without listing them in EXPECTED OUTCOME
- Do NOT skip verification
- Do NOT commit, push, or publish unless the brief authorizes it
- Do NOT use sudo, mass deletion, or wildcard cleanup

## 6. CONTEXT
- Working directory: [absolute path]
- Project: [name and one-line description]
- Relevant files: [paths]
- Existing patterns: [what to mimic, file:line references]
- Known constraints: [env, runtime, version, licensing]
- Matching skill: [name it, if one applies]
```

**Rules that make a brief work:**

- **One objective.** An "and also" in TASK means two briefs, issued together if independent. A subagent holding two goals optimizes one and improvises the other.
- **Paths resolve against the brief's working directory**, not yours. Pass relative paths verbatim, absolute paths explicitly. Always state the absolute working directory in CONTEXT.
- **Name a matching skill** in CONTEXT when one applies, so the subagent follows it too.
- **Verification is a command, not an adjective.** "Make sure it works" is not verification. `uv run pytest tests/test_x.py -q` is.
- **Quote the user's constraints verbatim** where they bind (a MUST NOT DO from the user, a trailer line for commits). Do not paraphrase a rule the subagent must obey exactly.
- **Give file:line pointers** for patterns to mimic. "Follow the existing style" makes the subagent guess.
- **Scale the brief to the role.** A `file-picker` brief is five lines. An `editor` brief carries the pattern references and the verification commands.

### Worked example — a context slice

```
## 1. TASK
Identify every file that participates in parsing a `.miniouto/plans/*.md` plan file.

## 2. EXPECTED OUTCOME
- Absolute paths with a one-line rationale each. No file contents.
- Note any file that both reads and writes plan files.

## 3. REQUIRED TOOLS
- grep/rg for the search; rwe read to confirm a candidate is really a parser

## 4. MUST DO
- Confirm each candidate by reading the matching lines, not by filename

## 5. MUST NOT DO
- Do not modify anything

## 6. CONTEXT
- Working directory: /home/luke/miniouto
- Project: miniouto — a CLI agent harness
- Relevant files: src/miniouto/storage/ is the likely home
- Matching skill: none
```

### Worked example — an implementation slice

```
## 1. TASK
Add a `--dry-run` flag to `miniouto style add <repo>` that lists the styles a
repo would install without writing any file.

## 2. EXPECTED OUTCOME
- Files modified: src/miniouto/cli/style.py
- Files created: tests/test_style_add_dry_run.py
- Functionality: `miniouto style add <url> --dry-run` prints one style name per
  line and exits 0; `~/.miniouto/style/` is unchanged; the repo is NOT recorded
  in style_repos.toml.
- Verification: `uv run pytest tests/test_style_add_dry_run.py -q -p no:randomly`

## 3. REQUIRED TOOLS
- rwe read / rwe edit for the source; Bash for pytest

## 4. MUST DO
- Follow the option-declaration pattern in src/miniouto/cli/style.py:58-66 (the `add` command)
- Write tests for: names printed, nothing written, repo not recorded
- Read src/miniouto/cli/style.py before modifying it
- Capture the real pytest output in your report

## 5. MUST NOT DO
- Do NOT modify files outside the two paths above
- Do NOT add dependencies
- Do NOT commit or push
- Do NOT skip verification

## 6. CONTEXT
- Working directory: /home/luke/miniouto
- Project: miniouto — CLI agent harness (Python, uv)
- Relevant files: src/miniouto/cli/style.py, src/miniouto/storage/styles.py
- Existing patterns: tests/test_styles.py for the Given/When/Then comment style
- Known constraints: Python >=3.10; no new deps
- Matching skill: implementation-craft
```

### Worked example — a focused review

```
## 1. TASK
Review the uncommitted diff for correctness in the alarm-delivery path.

## 2. EXPECTED OUTCOME
- Findings ordered blocker → major → minor → nit, each with file:line, what is
  wrong, why it matters, and a one-line fix direction.

## 3. REQUIRED TOOLS
- git diff, rwe read, grep

## 4. MUST DO
- Confirm each candidate against the real code before reporting it
- Read src/miniouto/core/inbox.py:78-110 (insert) as the reference contract

## 5. MUST NOT DO
- Do NOT edit, create, or delete anything
- Do NOT run builds or tests
- Do NOT review naming or style — correctness only

## 6. CONTEXT
- Working directory: /home/luke/miniouto
- Project: miniouto — CLI agent harness
- Relevant files: src/miniouto/cli/chat.py (uncommitted)
- Matching skill: code-review
```

## 8. Retrying — what the protocol leaves open

The retry protocol itself — read the actual return, re-brief with a sharper description and a different approach, re-delegate in a fresh context, second failure take the slice or switch, third failure is the three-strike signal — is in the style body and is not repeated here. Three things it leaves open:

- **What "sharper" means in practice.** Diagnose the defect class before re-writing anything:
  - *Wrong files* → the brief named no paths or wrong ones; add the exact paths and a `file:line` pointer to the pattern.
  - *Wrong scope* (it did too much) → the MUST NOT DO was too soft; enumerate the paths it must not touch, and narrow TASK to one objective.
  - *Wrong verification* (it claimed success without evidence) → the brief said "make sure it works"; replace with the exact command and the output to capture.
  - *Wrong approach* (it did what you asked, and that was the wrong ask) → change the *approach*, not the wording: another angle, another tool, a narrower objective.
- **"A fresh context" means a new `miniouto chat` run**, never a follow-up message into the stuck run's session. The stuck run has already committed to a misreading; more text rarely undoes it.
- **Whose defect it is.** A failure caused by the brief — a bad path, a missing tool, an ambiguous verification — is the sender's defect. Fix the brief and say in the report that the first dispatch was under-specified. Do not report it as the subagent failing.

## 9. Coordination between runs

By default, runs do not talk to each other: each returns its result file, and you read both and reconcile. The one exception — a sibling that holds a fact another needs **mid-run** — is defined in the `agent-communication` skill, §6, and is enabled by you in both briefs; it is not a run's decision to make. Outside that case the channel is the result file, plus a message you route to a *session*:

```
miniouto message insert --session <name> "text"
```

You will rarely need this. The normal flow is: brief → result file → you read it → next brief. Do not use messages to micromanage a running subagent; if the brief was wrong, let it finish or let it fail, then re-brief.

**When agents must communicate or collaborate rather than only delegate** — a run in flight, a subagent asking or answering its parent, two equal sessions, sibling runs, an external script or agent — **read the `agent-communication` skill.** How a message is delivered, who may talk to whom, and the traps are there and are not repeated here.
