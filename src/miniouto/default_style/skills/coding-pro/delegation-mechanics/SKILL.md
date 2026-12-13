---
name: delegation-mechanics
description: Read this when you actually delegate — before issuing any `miniouto chat` command, when deciding whether several runs can go out together, when writing the 6-section brief, when a completion alarm arrives and its result file must be reviewed and verified, and when a run failed and must be retried. Covers flag anatomy (--bg / --return / --alarm-session / --pm / --role / --style), reading the background acknowledgement, the alarm-handling procedure, parallel release, brief writing with good and bad examples, and the retry protocol.
---

# Delegation mechanics

This skill is the **mechanics** half of delegation. The **principle** — delegation is the default, foreground is the exception, and the size ladder in §6 of the style decides how much to delegate — stays in the style; nothing here relaxes it. Use this file for *how* to issue, await, read, verify, and re-issue a delegated run.

Throughout, the delegation command is the one the style gives you, with its values already filled in:

```
miniouto chat "<self-contained brief>" --style {style} --role <tag> --bg --pm {subagent_pm} --alarm-session {this_session} --return
```

The subagent has no conversation history. **The brief is its entire specification.** The role is chosen by `--role`; the brief does not name a role.

## 1. Flag anatomy

| Flag | What it does | If omitted |
|---|---|---|
| `--role <tag>` | Selects the role's own system prompt (a `<tag>` body of the style). **This is what makes the turn a delegated one.** | Without it the `<outo>` body runs — you would be spawning a second orchestrator, not a subagent. |
| `--style <name>` | The style the `<tag>` is read from. | `--role` **always requires** `--style`: the run is rejected (`--role requires --style`) before any session file is written or any model call is made. The default style can differ per session, so a delegated run must be self-contained. |
| `--pm <prov/model[:reasoning]>` | Provider, model, and optional reasoning for this call. | Without it the run follows the session pin, else the global default — an unpinned subagent may land on a different model than you intended. Copy the literal `{subagent_pm}` value from THIS prompt. A model name may itself contain `/`; the `:reasoning` suffix is optional. |
| `--bg` | Detaches the run into its own OS process and returns immediately. | Without it the command is **foreground**: it blocks your Bash call until the run finishes and prints the answer in the tool result. |
| `--alarm-session <name>` | On completion, inserts exactly one message into that session's inbox. | Without it you are **not notified** — completion is only visible in the status marker file, which you would have to poll. The value is **required**: there is no bare form, because a bare flag would resolve to whatever session is ambient and the same command typed from two agents would alarm two different inboxes. |
| `--return [<path>]` | Writes the final answer as markdown to a file. | Without it the alarm carries the answer inline, capped at 4000 characters — long reports are truncated. Bare `--return` → an auto-named file under `~/.miniouto/subagent-results/`. `--return <path>` → that file. `--return <dir>/` (trailing slash, or an existing directory) → the generated filename inside that directory. |

**Always take `--style`, `--role`, `--pm`, and `--alarm-session` values from THIS prompt, never from commands in earlier turns.** Styles can change mid-session; an earlier turn's literal may point at a different style or session.

Do not add `--name` to a `--bg` run: a detached run mints its own session (`spawn-<timestamp>-<id>`), which is what keeps two parallel runs from clobbering each other's transcript. Do not add `--continue`: a subagent has no history by design.

## 2. Background vs foreground — which to use

`--bg` is the default and recommended way to delegate. Use it whenever you have any independent work to do meanwhile, and also when the next step simply has to wait for the result: in both cases the launch returns immediately and the alarm arrives later.

Foreground — drop `--bg` and `--alarm-session`:

```
miniouto chat "<brief>" --style {style} --role <tag> --pm {subagent_pm} --return
```

is the exception, for one specific situation only: you intentionally need the answer inline immediately and have no work to do concurrently. The answer is printed in the tool result (the file still holds only the final answer). Process it in the current loop; no waiting response is needed.

| You have … | Use |
|---|---|
| Independent work that advances the task and needs none of the pending results | `--bg`, then do that work |
| Nothing to do but wait for this one answer | `--bg`, then end the turn with a no-tool waiting response |
| An answer you must read in this same loop to write the very next command, with nothing else to do | foreground |

## 3. The background acknowledgement — reading the five lines

A `--bg` command returns **immediately**. Its stdout is the acknowledgement, and it is the only thing the launch tells you:

```
Started run 'a1b2c3' (bg).
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/spawn-20260101-120000-a1b2c3.json
Log: ~/.miniouto/spawn-logs/a1b2c3.log
Status: ~/.miniouto/spawn-logs/a1b2c3.json (running → done|error|stopped)
Alarm → session 'my-session' when finished.
```

| Line | What it tells you | What you do with it |
|---|---|---|
| `Started run '<id>' (bg).` | The job id. It means **started, nothing more** — it is not an output. | Record it to name the run in status updates and waiting responses. |
| `Session: …` | The run's own session and its transcript path. | Nothing now. If a result is confusing later, the transcript is the evidence of what the run actually did. |
| `Log: …` | The run's stdout/stderr file. | Nothing now. Read it only when diagnosing a failed run. |
| `Status: … (running → done\|error\|stopped)` | The status marker. | **Do not poll it.** The alarm is the notification. |
| `Alarm → session '<name>' when finished.` | Confirms an alarm will be delivered. | If this line instead reads `No alarm configured — check the status file.`, you dropped `--alarm-session`: the run will finish silently. Cancel it or re-issue with the flag; do not fall back to polling. |

A job id is not an output. Do not guess a subagent's answer to fill a gap while a run is in flight.

## 4. The completion alarm — the handling procedure

When the run finishes, a message is inserted into your session. Its first line is exactly `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]`, followed by a status line and a result-file path:

```
[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]
Delegated run 'editor' (id: a1b2c3) finished (status: done).
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/spawn-20260101-120000-a1b2c3.json
Result file: ~/.miniouto/subagent-results/a1b2c3-2026-01-01-12-34.md — read this file (e.g. with `cat`) to see what it produced.
```

The alarm is not the user and it is not the report. The result file holds **only the final answer**. When it arrives, work through these steps in order:

1. **Read the status word.** `done` → continue. `error` → the result file holds `error: <Type>: <message>`; read the run's `Log:` file for the traceback, then go to §8. `stopped` → the run was interrupted; read the file to see how far it got, then go to §8. A `Continued from: …` line means the run summarized and moved sessions mid-work — its contract carried over; treat the result as normal.
2. **`rwe read` the result file** named in the alarm. Do not report a delegation as successful without reading it.
3. **Treat the report as a claim, not evidence.** The subagent's final message is its whole report: files changed, behavior delivered, commands run with real output, and any blocker or unverified point. Classify every statement as *verified by the run* (it pasted real output) or *asserted*.
4. **Inspect the diff yourself.** After an editor: `git diff` (or `git status --short` then `rwe read` each changed file). Confirm the changed-file list matches the brief's EXPECTED OUTCOME exactly and that nothing outside scope moved.
5. **Re-run what matters.** Run the brief's verification commands, or dispatch a `validator` when the criteria are pass/fail and the verdict should be auditable. A subagent's claim is not evidence — its diff and your test run are.
6. **Record evidence.** Note the commands and their actual output for your own report. Quote failures verbatim.
7. **Resume.** Decide the next step from the remaining dependency graph: continue with real work, or yield again if every remaining step still depends on other pending runs.

If a material decision was missing from the brief, a subagent stops and reports it rather than guessing. That report is a brief defect, not a subagent failure: fix the brief, not the run.

## 5. What to do after a launch — the two branches

After every `--bg` launch, classify what remains **before every further action**. There are exactly two valid branches:

| Situation after launch | Required response |
|---|---|
| Eligible independent work remains — it advances the task and needs none of the pending results | Do it now. Say briefly what you are doing **alongside the real tool call** that does it. Release every independent delegated layer together before starting your own work. |
| No eligible independent work remains — including when the next edit, brief, review, validation, or synthesis depends on a pending result | **STOP TOOL USE. Send the user a plain-text waiting response with NO tool call in that assistant response, and END THE TURN.** |

- **Independent work is real, useful, unblocked work.** Do not manufacture busywork, repeat context gathering, run checks whose inputs are not ready, or duplicate a delegated brief. Status/log/inbox/result-file checks, `sleep`, `true`, placeholder calls, and repeated `git status` are **polling or filler, never independent work**. Never poll to wait.
- **One pending alarm can unblock work.** When a completion message arrives, read its named result file and resume useful work immediately. Yield again only if every remaining next step still depends on other pending results. Never yield just because a `--bg` run exists somewhere.
- **Foreground is different.** A non-`--bg` call has already returned its answer in the tool result → read and use it in the current loop; never emit a background-waiting response for it.
- **The turn boundary is the mechanism.** A tool-free user-facing response ends this turn, but does not complete or cancel any delegated process. The TUI inbox poll or `chat --alarms -c` wakes the session when a completion message arrives.

A correct waiting response contains **text only, no tool call**:

> The delegated work is still running: editor (a1b2c3). I will wait for its completion message; the next steps depend on those results.

This is an intentional **waiting response, not a final answer** — do not summarize the task as complete, ask the user to poll, or attach a Bash "just to check".

**Concrete decisions:**

- **Continue with a tool call:** an editor is changing module A, but tests for already-stable module B are in scope and need no A result → say "While the editor runs, I will verify module B" alongside the real test command.
- **Return a tool-free waiting response:** a file-picker must identify the target files before you can plan; an editor must finish before you can inspect its diff; a validator must finish before you can report passing tests; a reviewer must return findings before you can decide the fixes.
- **When one of several alarms arrives:** if editor A's returned diff can now be reviewed while unrelated researcher B is still running, review A with real tool calls. If the integrated change needs both A and B, return another explicit no-tool waiting response naming B. Waiting is decided from the remaining dependency graph, not from the number of running jobs.
- **Do not re-ask** a question a running subagent already owns — that is duplicated work in flight.

## 6. Parallel release

There is **no fan-out argument** — one command is one subagent. Several commands = several concurrent processes. To run them together, issue several commands in the **same response** (or one Bash call containing them):

```
Turn 1: Bash: miniouto chat "A" ... --bg   → job id
        Bash: miniouto chat "B" ... --bg   → job id
        Bash: miniouto chat "C" ... --bg   → job id
        → all three now run concurrently as separate processes
Turn 2+: your own work, not theirs
Later:  one inserted alarm per finished run → `rwe read` the named result file
```

Three independent file-pickers, **serialized** (one per turn, each held until the previous alarm lands) cost the sum of all three and are the single most common orchestration failure. The same three, **released together**, cost the max of the three plus whatever direct work you did meanwhile.

A run belongs in the same layer as another only when **neither brief depends on the other's output**. Test each pair: could you write B's brief without knowing A's result? If not, B is a later layer.

**When you cannot batch** — genuine data dependencies sequence across turns: you need A's answer to write B's brief; you must read the files before delegating work that depends on them; a result must be verified before the next step starts. If a brief depends on another's output, it is not in the same layer — do not pretend it is parallel.

**Self-check.** After a response that was meant to launch N subagents, count the `--bg` commands in it. Fewer than N means you under-dispatched — issue the missing runs now, they cost nothing while the others run.

One editor per slice. Two editors never write the same file in one layer.

**Talking to a run in flight:** `miniouto message insert --session <name> "text"` writes into a running or finished session's inbox. The run reads it at its next loop iteration or wake. Use it for a correction or an additional fact; do not use it to re-state the brief.

**Communication and collaboration between agents — a run in flight, a subagent asking or answering its parent, two equal sessions, sibling runs, an external script or agent — are the `agent-communication` skill.** Read it whenever the question is how agents *talk* rather than how a run is delegated; it is not repeated here.

## 7. Roster

| Role | Writes source? | Runs commands? | Use when | Returns |
|---|---|---|---|---|
| `file-picker` | No | Read-only | You need to know which files matter before planning or delegating edits | Absolute paths + one-line "why this file" each |
| `thinker` | No | Read-only | A hard design choice, root cause, or tradeoff needs structured reasoning | Options, tradeoffs, recommendation, assumptions |
| `editor` | **Yes — the only writer** | Yes | A scoped implementation, refactor, or fix must land | Files changed, commands + real output, behavior delivered |
| `reviewer` | No | Read-only | A diff needs single-focus review against MUST DO / MUST NOT DO | Findings by severity, no fixes |
| `validator` | No | Yes (build/test only) | You need build, lint, typecheck, or test runs with a pass/fail verdict | Commands + real output + verdict + blockers |

The editor is the only writer. The reviewer and validator never edit. The thinker never touches source. The file-picker runs nothing beyond read-only commands.

## 8. The 6-section brief

The subagent has no conversation history — **the brief is its entire specification**. A missing section is not filled in by inference; it becomes a guess or a stop.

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

One brief, one objective, one deliverable. An "and also" in TASK means two briefs, issued together when independent. A subagent holding two goals optimizes one and improvises the other.

### Writing rules, section by section

**TASK** — one sentence of goal plus the observable result. If you cannot state the result as something the caller will see, the task is not scoped yet. Name the destination before the subagent starts.

**EXPECTED OUTCOME** — list files as exact paths, relative to the working directory you give in CONTEXT (pass relative paths verbatim and absolute paths explicitly). State behavior as a checkable fact: "`miniouto skill list` prints one line per skill and exits 0", not "the listing works". Name the verification command and what its output must look like when it passes.

**REQUIRED TOOLS** — whitelist what the role needs and no more. A read-only role never gets a write tool. `Bash: grep, find, rwe read` for a picker; `Bash: rwe, uv run pytest` for an editor.

**MUST DO** — each item one checkable act. Point at the pattern to follow by file:line. Say which cases need tests. Always include "read every file you intend to modify before modifying it".

**MUST NOT DO** — state the fence: files outside scope, dependencies, commits, sudo, mass deletion. The role's hard rules already forbid these; the brief makes the scope line explicit for this task.

**CONTEXT** — everything the subagent cannot ask you for: absolute working directory, one line on the project, the relevant files, the pattern to mimic with file:line, known constraints, and the matching skill if one applies. When work falls under a skill, **name the skill** so the subagent reads and follows it too.

### Good brief

```
## 1. TASK
Make `miniouto skill list` omit skills whose frontmatter has `hidden: true`, so a hidden skill no longer appears in the listing.

## 2. EXPECTED OUTCOME
- Files modified: src/miniouto/storage/skills.py only
- Functionality: `_skills_in` skips a skill when `skill.hidden` is true; a hidden skill is absent from `list_skills()` output
- Verification: `uv run pytest tests/test_skills_listing.py -q` → all pass, including the new test

## 3. REQUIRED TOOLS
- Bash: `rwe`, `grep`, `uv run pytest`

## 4. MUST DO
- Follow the parsing pattern in src/miniouto/storage/skills.py:96-112
- Add one test in tests/test_skills_listing.py for a hidden skill being omitted
- Read every file you intend to modify before modifying it

## 5. MUST NOT DO
- Do NOT modify files outside src/miniouto/storage/skills.py and tests/test_skills_listing.py
- Do NOT change the catalog rendering in core/runtime.py
- Do NOT skip verification
- Do NOT commit or push

## 6. CONTEXT
- Working directory: /home/luke/miniouto
- Project: miniouto, a coding-agent TUI; uv venv
- Relevant files: src/miniouto/storage/skills.py, tests/test_skills_listing.py
- Existing patterns: the `license` field handling in skills.py:117
- Known constraints: Python 3.12, pytest with `-p no:randomly` for ordering
- Matching skill: implementation-craft
```

### Bad brief — and why

```
## 1. TASK
Fix the skill listing bug and tidy up the module while you are there.

## 2. EXPECTED OUTCOME
- Make it work correctly.

## 3. REQUIRED TOOLS
- Bash
```

- "the bug" names no behavior — the subagent has no history and cannot know which bug. *Fix:* state the observable wrong behavior and the right one.
- "and tidy up" is a second objective with no fence — it licenses a drive-by refactor. *Fix:* one objective per brief; a cleanup is a separate brief.
- "work correctly" is not checkable. *Fix:* name the command and the passing output.
- No MUST NOT DO means no scope line; no CONTEXT means no working directory, no pattern, no constraint.
- A bare tool name gives no whitelist. *Fix:* list the commands the role may run.

## 9. Retry protocol

1. **Read before retrying.** `rwe read` the result file and the run's `Log:` file. Identify whether the failure is the **brief** (missing fact, ambiguous scope, missing verification command), the **inputs** (a file the brief named does not exist), or the **run** (provider error, timeout, `status: error`).
2. **Fix the cause, not the symptom.** A missing fact goes into CONTEXT; an ambiguous file list becomes exact paths; a wrong working directory is corrected.
3. **Write a *different* brief** — different angle, tighter constraints. Never resend the previous brief verbatim; that buys the same stall twice.
4. **If the same brief failed twice**, stop re-dispatching an editor. Dispatch a `thinker` with the full symptom history (both attempts' errors verbatim, what was tried) before a third attempt.
5. **Carry the history forward.** The retry brief states what the previous run tried and what it produced, so the new run does not repeat it.
6. **Re-verify from scratch.** A retried run's result goes through §4 again — never merge a failed run's partial claims into the report.
