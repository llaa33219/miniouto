---
name: delegation-mechanics
description: Read when you actually delegate: assembling the miniouto chat command and its flags, writing the 6-section brief, managing --bg runs and parallel releases, handling a returned result or alarm, and retrying a failed run.
---

# Delegation mechanics — running a delegation end to end

The orchestrator prompt states the rule: above T0 you delegate, and delegation means the Bash command issued this turn. This skill is the procedure behind that rule. Read it when you are about to issue a `miniouto chat … --role <tag>` command, when a completion alarm has just landed, or when a result came back wrong.

The command line and the roster in the orchestrator prompt stay the authority on **what to type**. This skill is **how to run it well**.

## 1. The command, flag by flag

```
miniouto chat "<self-contained brief>" --style {style} --role <tag> --bg --pm {subagent_pm} --alarm-session {this_session} --return
```

Every placeholder here is already substituted in your prompt — you see a fully literal command. Copy it as written; never reconstruct it from memory or from an earlier turn.

| Part | What it does | What happens if you drop it |
|---|---|---|
| `"<brief>"` | The subagent's entire specification. It has no conversation history. | No prompt → the command fails: a chat needs either a prompt or `--alarms`. |
| `--style {style}` | Which style document supplies the role's system prompt. | `--role` without `--style` is **rejected** (`--role requires --style`). The default style can differ per session, so the run must be self-contained. |
| `--role <tag>` | Selects the `<tag>` body of that style as the run's system prompt. **This is what makes the turn a delegated one.** | Without it the `<outo>` body runs — you spawn a second orchestrator, not a worker. |
| `--bg` | Detaches the run into its own process and returns immediately. | Without it the call **blocks** until the answer is finished and prints it inline. |
| `--pm {subagent_pm}` | Pins provider/model/reasoning for the delegated run (`PROVIDER/MODEL[:REASONING]`). | Without it the run follows its session's provider pin, falling back to the global default — a different, possibly weaker model than you intended. |
| `--alarm-session {this_session}` | Where the completion message is inserted. The value is **required** — there is no bare form. | Without it you get no completion message; you would have to poll the status file, which is forbidden. |
| `--return` | Writes the final answer as markdown to a file. Bare `--return` → an auto-named file under `~/.miniouto/subagent-results/`. `--return <path>` → that file. `--return <dir>/` → generated name inside that directory. | Without it the answer travels only inside the alarm text (truncated at 4000 chars) — there is no file to `rwe read`. |

**Two valid shapes only:**

- **Background (the default):** keep all of the above. You continue other work or explicitly yield.
- **Foreground (the exception):** drop `--bg` and `--alarm-session`, keep `--return`:
  `miniouto chat "<brief>" --style {style} --role <tag> --pm {subagent_pm} --return`.
  Use it only when you need the answer inline immediately and have nothing to do concurrently.

A bare `--return` and an explicit `--return <path>` are mutually exclusive by construction; never pass both.

## 2. Reading the `--bg` acknowledgement

A background launch prints exactly five lines. Each is a handle you may need later — read them, do not just glance:

```
Started run 'a1b2c3' (bg).                                    ← the job id: name it in status text and waiting responses
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/…  ← the run's own session file (its transcript)
Log: ~/.miniouto/spawn-logs/a1b2c3.log                        ← stdout/stderr of the process, for post-mortem only
Status: ~/.miniouto/spawn-logs/a1b2c3.json (running → done|error|stopped)  ← the status marker
Alarm → session 'my-session' when finished.                   ← OR: "No alarm configured — check the status file."
```

- **The job id is a handle, not an output.** Never report a job id as a result.
- The last line tells you whether you will be woken. If it says **"No alarm configured"**, you dropped `--alarm-session` — relaunch correctly rather than polling the status file.
- **Do not read the Log or Status files to wait.** They exist for diagnosing a run that has already failed, not for tracking a live one. The alarm is pushed to you.

## 3. The 6-section brief

The subagent has no conversation history — **the brief is its entire specification**. The role is chosen by `--role`; the brief does not name a role. One brief, one objective, one deliverable. An "and also" in TASK means two briefs, issued together when independent.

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

### How to write each section

**1. TASK — one sentence of outcome.** State the behavior that must be true when the run ends, not the activity. If you cannot write it as a single sentence, it is two briefs.

- Good: `Add a --dry-run flag to the import command that prints the rows it would write and exits 0 without touching the database.`
- Bad: `Look at the import command and improve it.` (no outcome; unbounded)
- Bad: `Add --dry-run and also fix the logging format.` (two objectives)

**2. EXPECTED OUTCOME — what the parent will check.** This is your acceptance test, written before the work. List the exact paths so you can diff them; describe behavior so precisely that "works correctly" would be a failure to communicate; name the verification command so the run does not invent its own.

- Good: `Files: src/import.py, tests/test_import.py. Behavior: with --dry-run, rows are formatted and printed, the DB write count stays 0. Verification: uv run pytest tests/test_import.py -q → all pass.`
- Bad: `Files: whatever is needed. Behavior: it works. Verification: run the tests.` (no boundary, no criterion)

**3. REQUIRED TOOLS — the least the role needs.** Name the tool and its purpose. A read-only role gets search and read tools only; an `editor` additionally gets the project's build and test commands.

- Good: `- Bash: rg 'def load_config' across src/; rwe read the matches.`
- Bad: `- Bash.` (no boundary — invites drift)

**4. MUST DO — the conventions that are easy to miss.** Point at a reference implementation by file:line so the run mimics a real pattern instead of guessing. Require tests for changed behavior by naming the cases.

- Good: `- Follow the argument-parsing pattern in src/export.py:40-58. - Add tests for: empty input, malformed row, dry-run leaves DB untouched.`
- Bad: `- Follow the project's conventions.` (which?)

**5. MUST NOT DO — the fence.** Scope by path. Restate the hard blocks that this slice is most at risk of crossing (dependencies, verification, commit, destructive commands).

- Good: `- Do NOT modify files outside src/import.py and tests/test_import.py. - Do NOT add a dependency.`
- Bad: `- Be careful.` (not enforceable)

**6. CONTEXT — what you know that it does not.** The working directory (absolute), the relevant files, the existing pattern to mimic, the environment constraints, and **the matching skill**. Each bundled role reads its own skill at the start of its run; name it here anyway (`Matching skill: implementation-craft`) so the instruction is in the brief too, and name any project or global skill that covers the task.

- Good: `- Working directory: /home/me/app. - Relevant files: src/import.py, src/db.py:12-40. - Known constraints: Python 3.12, uv venv. - Matching skill: implementation-craft.`
- Bad: `- See the repo.` (nothing transferred)

### Brief size

A brief is sized to the slice. A T1 slice gets five or six lines per section at most; a T3 slice gets the full template with real file:line references. Never pad a brief with rules the role's own prompt already carries — its hard rules, its output format, and its `rwe` route are already in its system prompt.

## 4. Releasing a parallel layer

One command is one subagent; **there is no fan-out argument**. Several concurrent runs are several commands, issued in the **same response** (several Bash tool calls, or one Bash call containing several lines).

### What can be released together

Two runs belong to the same layer only when **neither needs the other's output**. Ask, for each pair:

```
Does run B's brief contain anything that run A will produce?
├── yes  → B depends on A.  Different layers: launch A, wait for its alarm, then write B's brief.
└── no   → independent of A.
     └── Do A and B write to the same file?
          ├── yes  → NOT releasable together (two writers on one file). Split the slice or sequence them.
          └── no   → releasable together. Release in one response.
```

Examples of each case:

- **Releasable together:** three `file-picker`s each assigned a different angle (models, tests, config); a `code-searcher` and a `directory-lister` on different subtrees; one `editor` per independent module.
- **Sequenced by data:** an `editor` brief that must cite the reference pattern → needs the `file-picker` result first. A `reviewer` → needs the `editor`'s diff. A `validator` → needs the integrated change. Genuine data dependencies sequence across turns, and there are **three** distinct kinds — check for all of them, not just the first:
  1. **Output → brief.** You need A's answer to write B's brief (A's findings decide which files B edits).
  2. **Files → brief.** You must read the files yourself before delegating work that depends on them — a brief written against a file you have not opened is a guess at its contents.
  3. **Result → next step.** A result must be verified (§5) before the step that builds on it starts — do not launch the `reviewer` on a diff you have not yet read.

  If a brief depends on another's output, it is not in the same layer.
- **Blocked by a shared file:** two `editor`s that would both touch `routes.py` → one editor for both changes, or two sequential editors. Never two writers on one file.

### Cost model

Three independent file-pickers **serialized** (one per turn, each held until the previous alarm lands) cost the sum of all three. The same three **released together** cost the max of the three plus whatever direct work you did meanwhile:

```
Turn 1: Bash: miniouto chat "A" ... --bg   → job id
        Bash: miniouto chat "B" ... --bg   → job id
        Bash: miniouto chat "C" ... --bg   → job id
        → all three now run concurrently as separate processes
Turn 2+: your own work, not theirs
Later:  one inserted alarm per finished run → `rwe read` the named result file
```

### Self-check before you end the response

After a response meant to launch N subagents, count the `--bg` commands in it. Fewer than N means you under-dispatched — issue the missing runs now, they cost nothing while the others run.

### After launching: work or yield

The orchestrator prompt's decision table governs what you do next, and it has exactly two branches: eligible independent work remains → do it now alongside a real tool call; nothing eligible remains (the next step depends on a pending result) → a tool-free waiting response, then end the turn. What counts as **not** eligible: status/log/inbox/result-file checks, `sleep`, `true`, placeholder calls, repeated `git status`, re-running a search a running subagent already owns, or guessing a subagent's answer to fill a gap.

## 5. Handling a returned result

When a completion message arrives it starts with `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]`, then:

```
Delegated run 'editor' (id: a1b2c3) finished (status: done).     ← status is done | error | stopped
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/…
Result file: ~/.miniouto/subagent-results/a1b2c3-2026-01-01-12-30.md — read this file …
```

Process it in this order, with real tool calls:

1. **Read the status word.** `done` → continue. `error` or `stopped` → the run failed; go to the retry protocol. A failed run's result file may hold `error: <Type>: <message>` — surface it verbatim.
2. **`rwe read` the result file.** It holds only the final answer (plus, after a context hand-off, a short trailing note). Take the answer from the file, not from memory of the alarm text.
3. **Check the answer against the brief's EXPECTED OUTCOME.** Are the named files the ones it says it changed? Is the verification command the one you specified, with real output rather than a paraphrase? A report that omits a section of its own output format is a partial result.
4. **Inspect the real artifact, not the summary.** For an `editor`: `git diff` and `rwe read` the changed files. For a searcher or picker: spot-check two or three of the cited locations. For a reviewer: open the cited `file:line`. **A subagent's claim is never evidence; its diff or returned findings are.**
5. **Run the verification yourself** where the slice is load-bearing — the orchestrator owns the final check. A validator can be dispatched for the integrated change, but its verdict is also checked against real output.
6. **Decide the next move from the remaining dependency graph**, not from the number of running jobs:
   - the result unblocks work → do that work now;
   - every remaining step depends on another pending run → another tool-free waiting response naming that run;
   - the result is wrong or partial → retry protocol.

When one of several alarms arrives: if editor A's diff can be reviewed while researcher B is still running, review A now with real tool calls. If the integrated change needs both, return another explicit waiting response naming B.

**Foreground results** arrive inline in the tool result — read and use them in the current loop; never emit a background-waiting response for them.

## 6. Retry protocol

A result file can show a failed, partial, or confused result. Triage it before re-delegating:

| Symptom | What it usually means | Fix |
|---|---|---|
| `status: error`, `error: …` in the file | The run crashed — missing tool, bad path, provider failure. | Read the error. If the cause is environmental (a path that does not exist, a tool the role lacks), fix the brief or the environment and re-delegate once. |
| Wrong files touched | Scope fence in MUST NOT DO was vague, or CONTEXT pointed at the wrong directory. | Re-brief with exact paths in EXPECTED OUTCOME and an explicit path fence. |
| Verification missing or paraphrased | EXPECTED OUTCOME did not name the command, or did not say "real output". | Re-brief naming the exact command and the output to capture. |
| Answered a different question than asked | TASK was an activity, not an outcome, or carried two objectives. | Split into two briefs; rewrite TASK as one outcome sentence. |
| Stopped halfway, "could not…" | The run hit a real gap (a missing fact, a consequential ambiguity). This is often a correct stop, not a failure. | Supply the missing fact in CONTEXT, or resolve the ambiguity yourself. |
| Same brief, same wrong result, twice | The approach is wrong, not the effort. | Write a **different** brief — a different angle, tighter constraints — or take the slice yourself. |

Rules:

- **Re-delegate in a fresh context.** Never chain follow-ups onto a stuck conversation; each `miniouto chat` is a new run with no history.
- **Never resend the previous brief verbatim.** A second attempt is a new brief with a sharper description and a different approach.
- **Second failure of the same slice: take the slice yourself or switch strategy.** A third failure of the same approach is the three-strike signal — rethink the model, not the effort.
- Do not re-ask a question a running subagent already owns; do not guess a subagent's answer to fill a gap while waiting.

## 7. Quick reference

| Situation | Do |
|---|---|
| About to issue any delegation | Use the literal command from your prompt; write the 6-section brief; `--bg` + `--alarm-session` + `--return`. |
| Several independent slices | One `--bg` command each, all in the same response. Count them before ending the response. |
| Brief needs another run's output | Not the same layer. Launch the first; write the second after its alarm. |
| Alarm landed | Status → result file → check against EXPECTED OUTCOME → inspect the real artifact → verify → decide. |
| Result wrong | Diagnose with the triage table; re-brief differently, in a fresh context. |
| Need the answer right now, nothing else to do | Foreground: drop `--bg` and `--alarm-session`, keep `--return`. |
| Must *talk* rather than delegate — message a run in flight, ask or answer the parent, coordinate equal sessions, siblings, or an external script | Read the `agent-communication` skill: how `message insert` is delivered, who may talk to whom, and the traps. This file covers delegation only. |
