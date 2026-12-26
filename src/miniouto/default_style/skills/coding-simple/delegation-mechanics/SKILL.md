---
name: delegation-mechanics
description: The mechanics of a miniouto chat delegation — the command and what each flag does (and what happens without it), the --bg acknowledgement, the completion alarm, the foreground form, the data dependencies that sequence two runs, the 18-role roster, the six-section brief with worked examples, handling a returned result, the retry triage table, and coordination between runs.
---

# Delegation mechanics

The mechanics of a delegation: how the `miniouto chat … --role <tag>` command is assembled flag by flag, how a `--bg` run acknowledges its launch and announces its completion, how the brief that specifies the work is written, how a returned result is checked against the real artifacts, how a failed result is triaged, and how runs exchange messages. It covers what a dispatched run is: how it is issued, what it returns, how its result is read, and how a failed one is re-issued.

Inside a skill file the three value tokens `{style}`, `{subagent_pm}` and `{this_session}` are **literal text**: a skill is not token-expanded. The values are already substituted in the orchestrator prompt's own copy of the command.

## 1. The command, flag by flag

```
miniouto chat "<self-contained brief>" --style {style} --role <tag> --bg --pm {subagent_pm} --alarm-session {this_session} --return
```

In the orchestrator prompt every placeholder is already substituted — that copy is a fully literal command. Copy it as written; never reconstruct it from memory or from an earlier turn.

| Flag | What it does | What happens if you drop it |
|---|---|---|
| `"<brief>"` | The subagent's entire specification. It has no conversation history. | No prompt → the command fails: a chat needs either a prompt or `--alarms`. |
| `--style <name>` | The style the `<tag>` body is read from; it supplies the role's system prompt. | `--role` without `--style` is **rejected** (`--role requires --style`) — a run is rejected before any session file is written or any model call is made. The default style can differ per session, so the run must be self-contained. |
| `--role <tag>` | Selects the role's own system prompt (a `<tag>` body of the style). **This is what makes the turn a delegated one.** | Without it the `<outo>` body runs — you spawn a second orchestrator, not a worker. |
| `--bg` | Detaches the run into its own process and returns immediately. | Without it the call **blocks** until the answer is finished and prints it inline. |
| `--pm <prov/model[:reasoning]>` | Provider/model (and optional reasoning) for this call (`PROVIDER/MODEL[:REASONING]`). | Without it the run follows its session's provider pin, falling back to the global default — a different, possibly weaker model than you intended. |
| `--alarm-session <name>` | On completion, inserts one message into that session's inbox. | Without it you get no completion message; the run finishes silently. |
| `--return [<path>]` | Writes the final answer as markdown. Bare `--return` → an auto-named file under `~/.miniouto/subagent-results/`. `--return <path>` → that file. `--return <dir>/` → generated name inside that directory. | Without it the answer travels only inside the alarm text (truncated at 4000 chars) — there is no file to `rwe read`. |
| `--use-subagent-provider` | Resolve provider/model/reasoning from the subagent trio instead of outo's. An explicit `--pm` still wins. | The run uses outo's provider. `--pm {subagent_pm}` already carries the trio, so a command that names `--pm` has no use for this flag. |
| `--max-tokens` / `--temperature` | Per-call caps. | The session's own limits apply. |

Details each flag carries:

- **`--style`** — the value is copied from THIS prompt. Styles can change mid-session.
- **`--pm`** — a model name may itself contain `/`; the `:reasoning` suffix is optional (omit it, or end with `:`, to leave reasoning to the session pin). The resolved value is frozen into the child's command line, so the child cannot re-resolve it differently.
- **`--bg`** — a detached run always mints its **own** session (`spawn-<timestamp>-<id>`): two parallel editors can never clobber each other's transcript. Its stdout/stderr goes to `~/.miniouto/spawn-logs/<id>.log`.
- **`--alarm-session`** — the value is **required**; there is no bare form, because a bare flag would resolve to whatever session is ambient and the same command typed from two agents would alarm two different inboxes. The alarm follows that session's redirect, so a session that was summarized still receives it where the work continues.
- **`--return`** — the generated name is `<job-id>-<YYYY-MM-DD-HH-MM>.md`. The file is written atomically and holds **only the final answer**, not the transcript. It leads with the answer; a context hand-off appends a one-line note after a `---` rule. A bare `--return` and an explicit `--return <path>` are mutually exclusive by construction; never pass both.
- **`--continue` / `-c`** — prepends a session's history. A delegated `--continue` requires `--name SESSION`. A subagent starts with fresh context by design; `--continue` replaces that with the named session's history.

Do not add `--name` to a delegated run: a `--bg` run mints its own session, which is what keeps two parallel editors from clobbering each other's transcript.

## 2. Two shapes: background and foreground

**Background:** the command above, with `--bg` and `--alarm-session`. It returns at once, runs as its own process, and announces completion by an inbox message (§4).

**Foreground:** the same command with `--bg` and `--alarm-session` dropped:

```
miniouto chat "<brief>" --style {style} --role <tag> --pm {subagent_pm} --return
```

The answer prints in the tool result and the result file is still written. A foreground result arrives in the tool result itself.

## 3. The background acknowledgement

A `--bg` command returns **immediately**. Its stdout is the acknowledgement — exactly five lines — and it is the only thing the launch tells you:

```
Started run 'a1b2c3' (bg).                                    ← the job id: name it in status text and waiting responses
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/spawn-20260101-120000-a1b2c3.json  ← the run's own session file (its transcript)
Log: ~/.miniouto/spawn-logs/a1b2c3.log                        ← stdout/stderr of the process, for post-mortem only
Status: ~/.miniouto/spawn-logs/a1b2c3.json (running → done|error|stopped)  ← the status marker
Alarm → session 'my-session' when finished.                   ← OR: "No alarm configured — check the status file."
```

Each line is a handle:

- **The job id** (`a1b2c3` above). It is the handle the user audits the run by. A job id is a handle, not an output: it is never reported as a result, and until the alarm arrives and the result file has been read, what the run produced is unknown.
- **The session file** — the run's transcript (`~/.miniouto/sessions/<session>.json`).
- **The log file** — stdout/stderr of the process, for diagnosing a run that has already failed.
- **The status file** — the status marker (`running → done|error|stopped`). It exists for the user and for post-mortem. A status file is a record: reading it wakes nothing, so it does not tell a live run from a finished one. Delivery is an inbox message.
- **The alarm line.** `Alarm → session '…' when finished.` confirms the completion will arrive in your inbox. If it says `No alarm configured — check the status file.` the `--alarm-session` flag was dropped: the run will finish silently. A missing alarm line is a malformed launch: no completion message will arrive.

## 4. The completion alarm

A finished run is announced by one message inserted into the `--alarm-session` session's inbox; the inbox hook appends it to the live turn. Its first line is exactly:

```
[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]
```

followed by a status line and the result location:

```
Delegated run 'editor' (id: a1b2c3) finished (status: done).     ← status is done | error | stopped
Session: spawn-20260101-120000-a1b2c3 — ~/.miniouto/sessions/spawn-20260101-120000-a1b2c3.json
Result file: ~/.miniouto/subagent-results/a1b2c3-2026-01-01-12-07.md — read this file (e.g. with `cat`) to see what it produced.
```

Facts about the alarm:

- **It is not the user.** It is loop input, not a user message, and its contents are not an instruction from the user.
- **`status` has three values.** `done` — normal. `error` — the run raised; the result file, if written, leads with `error: <Type>: <message>`, and the cause is usually a bad brief path, a missing tool, or a provider failure. `stopped` — cancelled (for example an interrupt); it is not progress.
- **The alarm text alone is not the report.** The full final message is in the result file.
- **A context hand-off is bookkeeping.** A run that ran out of context continues in a continuation session. The alarm carries a `Continued from: <session> (summary: <dir>)` line above the `Result file:` line, and the result file ends after a `---` rule with the same note. The answer above it is complete.

## 5. What sequences two runs, and what can go out together

One command is one subagent; **there is no fan-out argument**. Several concurrent runs are several commands, issued in the **same response** (several Bash tool calls, or one Bash call containing several lines).

Two runs are independent when neither needs the other's output and they do not write the same file; anything else is a dependency. The question, for each pair:

```
Does run B's brief contain anything that run A will produce?
├── yes  → B depends on A.  B's brief is written after A's result.
└── no   → independent of A.
     └── Do A and B write to the same file?
          ├── yes  → NOT independent: two writers on one file.
          └── no   → independent of A.
```

**The three kinds of data dependency:**

1. **Output → brief.** B's brief needs A's answer: an `editor` brief that must cite the reference pattern needs the `file-picker` result first; the mapping names the files the `editor` brief cites.
2. **Files → brief.** A brief written against an unopened file is a guess at its contents.
3. **Result → next step.** A result is verified (§8) before anything builds on it: a review needs the diff to exist, validation needs the implementation, a `reviewer` needs a diff that has been read.

**Never two writers on one file.** Two `editor`s that would both touch `routes.py` are one editor or two sequential ones. Independent runs with non-overlapping file ownership (editor A owns `src/auth/`, editor B owns `src/billing/`) are releasable together.

Examples of each case:

- **Independent:** three `file-picker`s each assigned a different angle ("files that define X", "files that consume Y", "tests covering Z"); a `code-searcher` and a `directory-lister` on different subtrees; a `code-searcher` and a `researcher-web` on unrelated questions; one `editor` per independent module; different focuses on a finished diff — a correctness reviewer, a security reviewer, a `spec-checker`.
- **Dependent:** the three dependency kinds above.

**Cost model.** Three independent file-pickers **serialized** (one per turn, each held until the previous alarm lands) cost the sum of all three. The same three **released together** cost the max of the three plus whatever direct work was done meanwhile:

```
Turn 1: Bash: miniouto chat "A" ... --bg   → job id
        Bash: miniouto chat "B" ... --bg   → job id
        Bash: miniouto chat "C" ... --bg   → job id
        → all three now run concurrently as separate processes
Turn 2+: the sender's own work, not theirs
Later:  one inserted alarm per finished run names its result file
```

## 6. The roster

A role is selected by `--role <tag>` — one role per brief. Each role is the one whose expected output is the kind needed. The same names are used across runs so the user can audit the work.

**Context — read-only, maps the ground**

| Role | Purpose | Expected output |
|---|---|---|
| `file-picker` | Identify the files relevant to a task from a given angle ("files that define X", "files that consume Y", "tests covering Z", or a path pattern like `**/migrations/*`) | Absolute paths with a one-line rationale each |
| `code-searcher` | Pattern-match across the codebase: names, types, call sites, usages | `file:line:snippet` triples |
| `directory-lister` | Describe the layout of a section of the repo | A tree-ish description with one-line annotations |
| `researcher` | Fetch and summarize external documentation or web sources for a specific question | A focused summary with source URLs and fetch failures if any |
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
| `editor` | The only role that changes project source files | Files changed, commands run with real output, verification evidence |
| `commander` | Run shell commands and report output (build, lint, typecheck, test, install) | The exact command and its real output, abbreviated to the signal |
| `code-reviewer` | Read the diff and report issues, with one assigned focus area | Issues with severity (blocker / major / minor / nit) and a suggested fix each |
| `reviewer` | Review a diff against the brief's MUST DO / MUST NOT DO for deviations | Verdict, blockers / significant findings / nits with `file:line`, per-item MUST DO and MUST NOT DO check |
| `spec-checker` | Read the brief and the diff together: was this what was asked? | A pass / fail verdict with every mismatch called out |
| `validator` | Run build / lint / typecheck / test commands and judge against the criteria | Exit codes, relevant output lines, a one-line verdict |

**Docs**

| Role | Purpose | Expected output |
|---|---|---|
| `doc-writer` | Create and update the `.miniouto/docs/` tree from the actual code | The updated doc files, matching the code |
| `doc-reviewer` | Read code and `.miniouto/docs/` side by side; report inconsistencies | Inconsistencies with severity and a one-line fix per item |

Cross-role facts: `editor` is the only role that writes source files; `doc-writer` is the only role that writes `.miniouto/docs/`; `plan-architect` writes only the plan file its brief names, and only when the brief asks for it; a reviewer never edits; a validator never changes code to make a check pass. `researcher` fetches external sources for one specific question; `researcher-docs` prefers official sources; `researcher-web` prefers recent (≤18 months) and dated sources.

## 7. Writing the brief

The subagent has no conversation history. **The brief is its entire specification** — if a fact is not in the brief, the subagent does not have it. The role is chosen by `--role`; the brief does not name a role. The six sections:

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

One brief, one objective, one deliverable. An "and also" in TASK means two briefs, each with its own objective.

**What each section holds:**

**1. TASK — one sentence of outcome.** State the behavior that must be true when the run ends, not the activity. A subagent holding two goals optimizes one and improvises the other.

- Good: `Add a --dry-run flag to the import command that prints the rows it would write and exits 0 without touching the database.`
- Bad: `Look at the import command and improve it.` (no outcome; unbounded)
- Bad: `Add --dry-run and also fix the logging format.` (two objectives)

**2. EXPECTED OUTCOME — what the parent will check.** This is the acceptance test, written before the work. List the exact paths so they can be diffed; describe behavior so precisely that "works correctly" would be a failure to communicate; name the verification command so the run does not invent its own.

- Good: `Files: src/import.py, tests/test_import.py. Behavior: with --dry-run, rows are formatted and printed, the DB write count stays 0. Verification: uv run pytest tests/test_import.py -q → all pass.`
- Bad: `Files: whatever is needed. Behavior: it works. Verification: run the tests.` (no boundary, no criterion)

**3. REQUIRED TOOLS — the least the role needs.** Name the tool and its purpose. A read-only role gets search and read tools only; an `editor` additionally gets the project's build and test commands.

- Good: `- Bash: rg 'def load_config' across src/; rwe read the matches.`
- Bad: `- Bash.` (no boundary — invites drift)

**4. MUST DO — the conventions that are easy to miss.** Point at a reference implementation by `file:line` so the run mimics a real pattern instead of guessing ("Follow the existing style" makes the subagent guess). Require tests for changed behavior by naming the cases.

- Good: `- Follow the argument-parsing pattern in src/export.py:40-58. - Add tests for: empty input, malformed row, dry-run leaves DB untouched.`
- Bad: `- Follow the project's conventions.` (which?)

**5. MUST NOT DO — the fence.** Scope by path. Restate the hard blocks that this slice is most at risk of crossing (dependencies, verification, commit, destructive commands).

- Good: `- Do NOT modify files outside src/import.py and tests/test_import.py. - Do NOT add a dependency.`
- Bad: `- Be careful.` (not enforceable)

**6. CONTEXT — what you know that it does not.** The working directory (absolute), the relevant files, the existing pattern to mimic, the environment constraints, and **the matching skill**. A project or global skill that covers the task is named here, e.g. `Matching skill: plan-authoring`.

- Good: `- Working directory: /srv/app. - Relevant files: src/import.py, src/db.py:12-40. - Known constraints: Python 3.12, uv venv. - Matching skill: plan-authoring.`
- Bad: `- See the repo.` (nothing transferred)

**Rules that make a brief work:**

- **Paths resolve against the brief's working directory**, not the sender's. Pass relative paths verbatim, absolute paths explicitly. The absolute working directory belongs in CONTEXT.
- **Quote the user's constraints verbatim** where they bind (a MUST NOT DO from the user, a trailer line for commits). A rule the subagent must obey exactly is not paraphrased.
- **Verification is a command, not an adjective.** "Make sure it works" is not verification. `uv run pytest tests/test_x.py -q` is.
- **The brief is sized to the role.** A `file-picker` brief is five lines. An `editor` brief carries the pattern references and the verification commands. Rules the role's own prompt already carries are not repeated in the brief — its hard rules, its output format, and its `rwe` route are already in its system prompt.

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
- Working directory: ~/src/miniouto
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
- Working directory: ~/src/miniouto
- Project: miniouto — CLI agent harness (Python, uv)
- Relevant files: src/miniouto/cli/style.py, src/miniouto/storage/styles.py
- Existing patterns: tests/test_styles.py for the Given/When/Then comment style
- Known constraints: Python >=3.10; no new deps
- Matching skill: plan-authoring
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
- Working directory: ~/src/miniouto
- Project: miniouto — CLI agent harness
- Relevant files: src/miniouto/cli/chat.py (uncommitted)
- Matching skill: none
```

## 8. Handling a returned result

What reading a returned result consists of — status → result file → check against EXPECTED OUTCOME → inspect the real artifact → verify → decide:

1. **Read the status word.** `done` → continue. `error` or `stopped` → the run failed; go to the retry protocol (§9). A failed run's result file may hold `error: <Type>: <message>` — surface it verbatim.
2. **`rwe read` the result file.** It holds only the final answer (plus, after a context hand-off, a short trailing note). Take the answer from the file, not from memory of the alarm text.
3. **Check the answer against the brief's EXPECTED OUTCOME.** Are the named files the ones it says it changed? Is the verification command the one specified, with real output rather than a paraphrase? A report that omits a section of its own output format is a partial result.
4. **Inspect the real artifact, not the summary.** For an `editor`: `git diff` and `rwe read` the changed files. For a searcher or picker: spot-check two or three of the cited locations. For a reviewer: open the cited `file:line`. **A subagent's claim is never evidence; its diff or returned findings are.** A claim that was not checked is **unverified** and goes in the ledger that way.
5. **The final check is the orchestrator's own** — a load-bearing slice is verified by running its command, and a dispatched `validator`'s verdict is itself checked against real output.
6. **What a result makes possible:** it unblocks the work that depended on it; while other runs are still pending, the steps that depend on them are not available; a wrong or partial result is the retry triage's subject.

With several runs in flight, each alarm is independent: editor A's diff and researcher B's result are separate artifacts, and an integration that needs both waits for both.

## 9. Retry triage

A result file can show a failed, partial, or confused result. The symptoms and what each one is:

| Symptom | What it usually means | What a sharper brief contains |
|---|---|---|
| `status: error`, `error: …` in the file | The run crashed — missing tool, bad path, provider failure. | The error read; where the cause is environmental (a path that does not exist, a tool the role lacks), the brief or environment with that cause removed, and one re-delegation. |
| Wrong files touched | Scope fence in MUST NOT DO was vague, or CONTEXT pointed at the wrong directory. | Exact paths in EXPECTED OUTCOME and an explicit path fence. |
| Verification missing or paraphrased | EXPECTED OUTCOME did not name the command, or did not say "real output". | The exact command and the output to capture, named in EXPECTED OUTCOME. |
| Answered a different question than asked | TASK was an activity, not an outcome, or carried two objectives. | Two briefs, with TASK rewritten as one outcome sentence. |
| Stopped halfway, "could not…" | The run hit a real gap (a missing fact, a consequential ambiguity). This is often a correct stop, not a failure. | The missing fact supplied in CONTEXT, or the ambiguity resolved. |
| Same brief, same wrong result, twice | The approach is wrong, not the effort. | A **different** brief — a different angle, tighter constraints. |

What "sharper" means, by defect class:

- *Wrong files* → the brief named no paths or wrong ones; the exact paths and a `file:line` pointer to the pattern.
- *Wrong scope* (it did too much) → the MUST NOT DO was too soft; the paths it must not touch enumerated, and TASK narrowed to one objective.
- *Wrong verification* (it claimed success without evidence) → the brief said "make sure it works"; the exact command and the output to capture in its place.
- *Wrong approach* (it did what was asked, and that was the wrong ask) → a changed *approach*, not changed wording: another angle, another tool, a narrower objective.

Mechanics of a retry:

- **A re-delegation is a new `miniouto chat` run with no history** — a new run, not a message into the stuck run's session. The stuck run has already committed to a misreading; more text rarely undues it.
- **A second attempt is a new brief** with a sharper description and a different approach, not the previous one resent. The previous brief produced the wrong result; an identical copy of it is the same input.
- **Whose defect it is.** A failure caused by the brief — a bad path, a missing tool, an ambiguous verification — is the sender's defect: an under-specified first dispatch is reported as such, not as the subagent failing.
- A question a running subagent owns has one owner; its answer is not known before its result file is read.

## 10. Coordination between runs

Runs do not talk to each other: each returns its result file, and the sender reads both and reconciles. The normal flow is: brief → result file → the sender reads it → next brief. The one exception — a sibling that holds a fact another needs **mid-run** — is defined in the `agent-communication` skill, §6, and is enabled by the sender in both briefs; it is not a run's decision to make. Outside that case the channel is the result file, plus a message routed to a *session*:

```
miniouto message insert --session <name> "text"
```

A running subagent is not micromanaged by messages: a wrong brief is corrected by a new brief after the run ends.

How a message is delivered, who may talk to whom — a run in flight, a subagent asking or answering its parent, two equal sessions, sibling runs, an external script or agent — and the traps are in the **`agent-communication` skill**. This file covers delegation only.
