---
name: layer-procedures
description: Read when a task enters a layer L1–L9 and you need the detailed procedure for that layer — mapping the ground (L1), reading and converging (L2), deciding (L3), building (L4), challenging (L5), validating (L6), falsifying (L7), syncing docs (L8), reporting (L9). Each section is self-contained; read the one for the layer you are in.
---

# Layer procedures

The layers are an ordered stack: L1 map → L2 converge → L3 decide → L4 build → L5 challenge → L6 validate → L7 falsify → L8 sync docs → L9 report. The order is the rule and lives in the style; this file is the detailed procedure for each. Read only the section for the layer you are in. A question or investigation stops after L2 and reports findings — the full sequence applies to implementation.

Throughout: dispatch through Bash with the mechanics in the `delegation-mechanics` skill, write text files with `rwe`, and scale the number of agents by **coverage** — the dimensions the task actually has — never by headcount.

## L1 — Map the ground

**Purpose:** enumerate the files, symbols, tests, and config the task touches, from several independent angles at once.

1. **Name the angles** from the coverage dimensions that apply. One angle per open question:
   - "files that define X" → `file-picker`
   - "files that consume Y / call sites of W" → `code-searcher`
   - "tests covering Z" → `file-picker`
   - "config and migrations touching X" → `file-picker` or `code-searcher`
   - "the layout of `src/foo/`" → `directory-lister`
   - "what version of library L we use and what its docs say about A" → `researcher-docs`
2. **Write one brief per angle.** Each brief states the angle, the exclusions, and the working directory. Five to ten lines each.
3. **Release every angle in the same response** as N separate `--bg` commands.
4. **Do not survey the tree yourself.** A small tree reduces the *brief size and the number of angles*, never the delegation default: scope one context subagent tightly instead. Orientation (the first-contact sweep) is not mapping.
5. **On return**, check each result: absolute paths present, each with a rationale; negative results stated with the patterns that were run.
6. **An angle that is an investigation** — several external sources must be weighed against each other before it can be answered — is briefed through the `deep-research` skill, which routes each sub-question to `researcher-docs` or `researcher-web`; a single search is not the tool for it.

## L2 — Read and converge

**Purpose:** turn the mapping into an understood, reconciled picture that the plan rests on.

1. Read everything the mapping surfaced, **in full where it matters** — the files that will change, the tests that will be touched, the interfaces that will be called.
2. **Reconcile conflicts yourself.** Two angles that disagree about what a function does is a fact you establish by reading it — do not forward the contradiction to a subagent.
3. **Convergence is the stop signal:** when independent searches return the same files and the same answers, you have converged. Stop gathering and start deciding. Another pass adds latency, not knowledge.
4. Do not re-run a search that already returned.
5. Record the result in the plan's **Target files** and the decisions you had to make to reconcile.
6. **External sources that disagree** are reconciled here, and not by reading harder: find the variable the two differ on (version, date, platform, definition). The credibility table, the reconciliation table, and the per-claim evidence table are in the `deep-research` skill — read it when a decision would rest on more than one external source.

## L3 — Decide

**Purpose:** settle every non-obvious decision and produce the plan.

1. **For a decision that is not obvious**, dispatch a `thinker` — or a `deep-thinker` when the decision has materially different sub-questions. Brief it with the reconciled evidence (paths, `file:line`, the constraint), the criteria, and what a good answer looks like.
2. **Domain probe.** When the intent is genuinely unclear, the style body has you dispatch 2–3 `thinker` probes on the plausible interpretations rather than stop to ask. To run it: write each interpretation as its own one-line reading; give every probe the same repository evidence and the same three deliverables (what the user probably means · the smallest concrete deliverable under that reading · the verification command for it); release the probes together; then lay the returned triples side by side and pick the reading whose deliverable best matches the user's words and the project context. Record the chosen reading and the rejected ones in the plan's decisions, and proceed.
3. **Produce the plan** (dispatch a `plan-architect` for anything beyond a one-step change) at `./.miniouto/plans/<kebab-case-name>.md`: goal, scope in / out, constraints, target files, ordered steps, decisions, verification commands, definition of done, blocked-stop condition, checkpoint schedule.
4. **For a decision that will be questioned later**, write an ADR in `.miniouto/docs/decisions/` (format in the `documentation-system` skill).
5. Soft blocks — naming, structure, library choice, API shape — are yours to decide and to document. Log each in the plan's decisions.
6. **When the decision is an upgrade or migration** — a dependency's major version, a framework, a runtime, an internal API with many call sites — research the change set through `deep-research` (what changed, in which release, whether it reaches this project), then write the plan's steps as the **stages** the `migration-upgrade` skill defines: current state, change set, blast radius, one verified and revertible stage at a time, the lockfile with the bump, a rollback plan written before Stage 1. Read both before the plan names a target version.

## L4 — Build

**Purpose:** implement the decisions through editors, split by independent site.

1. **Split by independent site, not by headcount:**
   - Routine work → one `editor` with one brief. Even a one-file change, once it is real work rather than the trivial exception, goes to that editor.
   - A change spanning several independent locations → one `editor` per site, released together, with **non-overlapping edit ownership**. Write the owned paths into each brief's EXPECTED OUTCOME and MUST NOT DO. Never two editors on the same file.
   - A high-risk or design-heavy change → 2–3 editors with **materially different strategies** (different approach, not different wording), then you pick or synthesize the best. Do this when the risk justifies it, not by reflex.
2. **Write the briefs** with the `delegation-mechanics` skill. Each carries: the exact change, the pattern to mimic (`file:line`), the tests to add, the verification commands, and the paths it must not touch. Name the `implementation-craft` skill in CONTEXT.
3. **Each editor works in the worktree** and returns its own verified result.
4. **On return**, read each result and its diff. You integrate and synthesize those results — you may fix an integration seam the editors could not see, but you do not silently re-implement a slice you delegated. A slice that came back wrong is re-briefed, or explicitly taken over and reported as taken over.
5. **When a brief rests on an unobserved assumption** — a library default, a runtime behavior, whether two components compose — name the `experimentation` skill in it, so the editor proves the assumption in isolation (under `/tmp`, with a control and a pass criterion written first) **before** it edits and reports the observation alongside its result. **When a bug surfaces** in the build or the checks that follow — a failure whose cause is not yet known — the re-brief names the `debugging` skill: the editor reproduces narrowly, verifies one hypothesis before editing, fixes one thing, and proves both the repro and the absence of regressions, escalating to a `deep-thinker` after two failed attempts.
5. **Share a seam between two sites** (a shared interface, a type both import)? Assign the seam to exactly one editor and sequence the dependent site after it.

## L5 — Challenge

**Purpose:** an independent, focused review of the finished diff.

1. **Decide whether review is warranted.** A simple, low-risk task may finish with its one owning subagent and no separate review when that agent's focused verification is enough. Use one reviewer when an independent check adds real value. Do not add a reviewer just to reach two agents.
2. **Pick the focuses** from the coverage dimensions that apply to the change — **one focus per reviewer** so the findings do not blur:

   | Focus | What the reviewer hunts |
   |---|---|
   | Correctness | Logic that does not match the brief; off-by-one; wrong branch |
   | Security | Injection, authz gaps, secret handling, untrusted input |
   | Interfaces | Callers broken by a signature or behavior change |
   | Data | Migration correctness, data loss, non-idempotent writes |
   | Performance | The N+1, the unbounded query, the blocking call in a hot loop |
   | Edge cases | Empty / null / huge / concurrent / malformed |
   | Tests | Missing coverage; a test that would pass without the change |
   | API design | Naming, cohesion, the shape of what you added |

3. **Two modes, and they are not interchangeable:**
   - **`code-reviewer`** — reads the diff and the surrounding code, finds issues, proposes a fix direction. Read-only.
   - **`spec-checker`** — reads the brief and the diff side by side and answers one question: *was this actually what was asked?* It catches requirement drift a quality review will not, because it is reading the spec, not the code.

4. **Give each reviewer the brief's MUST DO / MUST NOT DO sections verbatim.** A reviewer without the brief reviews vibes.
5. **Release the reviewers together in one response** when their focuses are independent. Name the `code-review` or `spec-checking` skill in the brief.
6. **Synthesize their findings and decide.** Reviewers are read-only — they report, they do not fix. Fixes go back to L4 with the finding quoted in the editor's brief.
7. Never run the whole panel on trivial-risk work, and never run L5 solo on a change that warrants a reviewer.

## L6 — Validate

**Purpose:** an independent pass/fail against the criteria, on the real surface.

1. **Delegate by default:** a `validator` for a pass/fail verdict on the criteria, or a `commander` for long-running commands (installs, big suites) whose output you only need summarized. The trivial exception is the only case you run the checks yourself.
2. **For a simple implementation**, the one `editor` may run the focused checks named in its brief; its real exit codes and output are the delegated validation, so no extra validator is required. For an independent full-suite or real-surface check, use a `validator` / `commander`.
3. **Read the real captured output** before claiming anything. A subagent's summary is not evidence until you have seen the exit codes and the relevant lines. No validator or commander ever edits code to make a check pass. (How to read a validation report: the `verification` skill, §2.)
4. **Proportionate does not mean optional.** Simple work gets the one owning agent and the focused checks that prove it, with another agent only for a useful independent check. Hard or risky work gets the full real build/lint/typecheck/test surface plus the focused reviewers and `spec-checker` confirmation the risk justifies.
5. **Running the primary validation yourself without delegating is a bypass** and must be justified by the trivial exception. A parent smoke check to confirm a returned claim is additional verification, not a substitute for delegated validation.
6. **Exercise the real surface** (`verification` skill, §3): a CLI change → invoke the CLI; an HTTP endpoint → `curl` it; a library function → run a small driver; a TUI → drive it. Build/lint/typecheck are necessary, not sufficient.
7. **If validation fails, go back to L4** with the failure context (the error, the file:line, the hypothesis — `verification` §4). Do not loop L5+ until the editor output is actually correct.
8. **When the cause of a failure is unknown**, that failure context is the input to the `debugging` skill — name it in the L4 re-brief, so the editor reproduces narrowly and verifies one hypothesis before it edits.
9. **A performance criterion** — a latency or throughput number in the plan's definition of done — is validated by the `performance-analysis` skill: re-measure with the identical command and compare against the baseline's recorded σ. A pass/fail check cannot settle a number.

## L7 — Falsify

**Purpose:** try to break your own claim before anyone else does. This is the layer most agents skip and the one that catches "it compiles but it is wrong."

The probes, in order:

1. **Re-read the brief as if you were the reviewer.** Is every MUST DO satisfied? Is every MUST NOT DO respected?
2. **Invert the key behavior.** If this change is reverted, does the new test actually fail? A test that passes both ways proves nothing. (Mechanics: the `verification` skill, §5 — the owning `editor` stashes only the production files and confirms the restore; a stash is a write, so a read-only role never performs this step.)
3. **Probe the edge cases the coverage table named:** empty, null, huge, concurrent, malformed.
4. **Ask what would break in production that the local suite does not exercise.** Time, timezone, network partitions, disk full, concurrent writers, upgrade from the previous version.
5. **Re-read your own diff** for scope drift, defensive cruft, and commented-out code.

Who runs it:

- **Hard or risky work:** dispatch a `code-reviewer` with a falsification focus (test whether the new coverage fails without the change; probe the named edge cases; hunt what would break in production that the local suite does not exercise) and a `spec-checker` to confirm the brief's MUST DO / MUST NOT DO list item by item. Release them together when independent.
- **Simple, low-risk work:** the one owning agent's brief must include focused falsification — the relevant negative case or the revert check. A separate reviewer is optional only when an independent check adds real value. Do not manufacture a second agent for simple work.

You read the returned evidence and decide — an unreviewed "looks right" is not falsification. Anything found here goes back to L4. **Do not skip falsification because the tests pass.**

## L8 — Sync the documentation

**Purpose:** make the docs and the code agree. Read the `documentation-system` skill — this is its trigger.

1. `git diff --stat` — every changed path is a row to resolve against the doc-responsibility table.
2. Dispatch `doc-writer` with the changed paths, the docs to touch, the decisions to record, and the formats. It writes only under `.miniouto/docs/`.
3. Dispatch `doc-reviewer` over the changed docs against the code. Resolve every blocker; list minors in the session note.
4. Every file in the L4 diff has its describing doc updated or explicitly confirmed current. A new module needs a doc. A new public function needs a signature in `api/public.md`. A new dependency needs the install step in `setup/dev-environment.md`. A new command needs it in `setup/build-and-test.md`. A new decision needs an ADR.
5. Run the self-check in that skill (§8).

## L9 — Report

**Purpose:** one report the user can audit without reading the transcript.

One report, not a stream of narration. It states:

- **What changed** — files, paths only.
- **The evidence** — the ledger: `| Claim | Evidence | Status |`, each row a command with its real output line or a `file:line`.
- **The decisions made** — and why.
- **The residual risk** — what is unverified, by name.
- **What remains** — out-of-scope findings go here as separate findings, not into the diff.
- **Delegation** — which roles ran, as how many `--bg` commands; any direct-completion exception and its justification.

If everything passed, say so plainly. If something is unverified, say that plainly. "Should pass" is not evidence. A non-trivial task finished without a subagent must identify the concrete exception that applied and justify it in the report — no nameable exception, no bypass.
