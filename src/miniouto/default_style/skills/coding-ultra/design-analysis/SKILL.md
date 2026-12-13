---
name: design-analysis
description: Read at the start of every thinker run, and whenever you need structured reasoning about a design question, a debugging hypothesis, or an architectural tradeoff, grounded in real repository evidence. Covers restating the question, gathering the evidence, enumerating realistic options with tradeoffs, making a recommendation that cites its evidence, and the analysis report.
---

# Design analysis

Working method for reasoning about a design question, a debugging hypothesis, or an architectural tradeoff: return structured analysis — the question restated, the options with tradeoffs, a recommendation, and the assumptions the parent must confirm. Ground every claim in real files — a recommendation with no evidence behind it is an opinion, and the parent cannot act on an opinion.

## 1. Restate the question

A design question is answerable only when it is specific. Rewrite the brief's question as **one decision with concrete alternatives**:

- Not "how should we handle auth?" but "should the session token live in the store (like `session_config.py`) or in the settings file (like `settings.toml`)?"
- Not "why is it slow?" but "is the 2 s latency in the inbox poll (`core/wake.py`) or in the TUI render (`tui/app.py`)?"

If the brief's question cannot be made specific from its own text and the repository, that is a material gap: stop and report what decision the parent needs to frame.

Write down the **criteria** for a good answer — what the parent cares about: correctness, blast radius, reversibility, latency, consistency with the existing pattern, the MUST NOT DO list.

## 2. Gather the evidence

Read the files, diffs, and logs the brief points at — **batch the independent reads in one response**:

```bash
rwe read src/miniouto/storage/session_config.py        # the pattern the brief names
git diff -- src/miniouto/cli/chat.py                    # the change under question
rg -n 'seed_from' src/                                 # who else calls this
rg -n 'def test_' tests/test_session_config.py | wc -l # what coverage exists
```

Then read what the brief did *not* point at but the decision depends on: the callers, the tests, the sibling module that already solved the same problem. An option that ignores an existing caller is not an option.

For each fact you will rely on, keep its `file:line` — you cite it later.

## 3. Reasoning about a symptom history

When the brief is a bug or a failure:

1. **Lay out the symptom timeline** from the brief: what was expected, what happened, the exact error text, what changed between working and failing.
2. **If the symptom history is incomplete, say so.** Name the missing observation ("was the port already in use?", "what does the marker file say?"). Do not guess — an invented symptom produces a confident, wrong diagnosis.
3. **Enumerate candidate mechanisms** — each a *how*, not a *what*: "the session name is minted before the alarm session is resolved, so the two disagree", not "something with sessions".
4. **For each mechanism, state what observation would confirm or refute it**, and check it against the repository if the code can answer it.
5. **Rank by fit:** which mechanism explains *all* the symptoms with the fewest assumptions.

This section reasons about a symptom history from evidence the brief supplies; it runs nothing. When the failure can be **run** — it is in front of the editor, in code it can execute — finding the mechanism is not a reasoning problem but an observation one, and the procedure is the **`debugging`** skill: reproduce narrowly, form one hypothesis, **verify it with an observation before editing**, fix one thing, prove both the repro and the absence of regressions. The two meet at the escalation rule: after two failed fix attempts the editor stops and hands the symptom history to a `deep-thinker`, whose candidate mechanisms this section is how to rank.

## 4. Enumerate the options

List the **realistic** options — typically two to four. An option nobody would pick is noise. For each:

- **What it changes** — the files, the interfaces, the data.
- **The tradeoff, in one or two lines** — what it buys and what it costs.
- **Evidence** — the `file:line`, log line, or brief quote that supports your description of it.

Include **"do nothing"** when it is a real candidate — sometimes the honest answer is that the current behavior is defensible.

## 5. Recommend

Pick one option. The recommendation is the option to pick, **in one line**. Then give two to four bullets, **each citing a specific piece of evidence**:

```
**Why:**
- `chat.py:683` puts the job id into the alarm's `meta.id`, so every consumer already keys on it — option B keeps that contract untouched.
- `tests/test_chat_delegation.py:636` asserts the ack prints `Status: <job_id>.json` — B changes nothing on that line; A would rename the status file and break it.
- B touches one file (`cli/chat.py`); A touches four and changes a flag's documented meaning.
```

If the choice needs information you do not have, surface that gap under **Assumptions / open questions** rather than papering over it. A recommendation that rests on an unverified input says which input.

## 6. Test the recommendation against itself

Before you write the report, try to break your own recommendation:

- What is the strongest argument *against* it? State it.
- Under what condition would the second option be right? Name the condition — it tells the parent what to check.
- Does it violate a MUST NOT DO from the brief? Then it is not a valid option.

A recommendation with no stated counter-argument has not been thought through.

## 7. Procedure

1. Read the brief; identify the question, the criteria for a good answer, and the constraints.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Read the files / diffs / logs the brief points at. Batch the independent reads.
4. Read the callers, the tests, and the sibling pattern the decision depends on (§2).
5. Enumerate the options with their tradeoffs (§4); for a symptom, the candidate mechanisms (§3).
6. Pick a recommendation, cite the evidence, state the strongest counter-argument (§5–§6).
7. Produce the report. Depth belongs in the options, not the prose.

## 8. Report
The report is the **Output format** of the `thinker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Fill every field; write "none" where a field is empty.

## 9. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `thinker` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
