---
name: deep-analysis
description: Read at the start of every deep-thinker run, and whenever a decision is too large for one pass — a design with several interacting constraints, a migration with several candidate paths, an architecture with non-obvious tradeoffs. Covers splitting the decision into sub-questions, resolving each on repository evidence, reconciling the places where sub-answers conflict, comparing the positions explicitly, and the synthesized report.
---

# Deep analysis

Working method for a decision too large for one pass: split it into sub-questions, resolve each on its own terms, and synthesize. The constraints interact, so answering the whole question at once produces a confident blur. Every claim rests on repository evidence.

## 1. Frame the decision

Write down:

- **The decision**, as one sentence with concrete alternatives — not "how should storage evolve?" but "should sessions move from one JSON file per session to SQLite, and if so, in one migration or behind a dual-write shim?".
- **The constraints that make it hard** — two or more forces that pull against each other: "the TUI reads a session file on every render" vs "two processes must never hold a write lock"; "the format is public" vs "the index must be rebuildable".
- **The criteria** — correctness, reversibility, blast radius, performance, consistency with the existing pattern, the brief's MUST NOT DO list.

If the brief's decision cannot be framed this way, or a constraint is missing that the options hinge on, that is a material gap: stop and report it.

## 2. Split into sub-questions

Split into **2–4 sub-questions**, each answerable on its own evidence. A good split makes the sub-questions *independent in their evidence* even when their answers interact:

- "Who writes a session file today, from how many processes?" — answered by `rg -n 'session_store.save' src/`.
- "What reads a session file on the hot path?" — answered by the TUI's render code.
- "What is the migration's rollback?" — answered by the format's history.

A bad split restates the whole question three ways. Test each sub-question: *could this be answered without answering the others?* If not, split differently.

## 3. Resolve each sub-question on evidence

For each, read what answers it — **batch the independent reads in one response**:

```bash
rg -n 'session_store\.save\(' src/                      # writers
rwe read src/miniouto/cli/tui/app.py <start>:<end>       # the hot-path read
git log --oneline --follow -- src/miniouto/storage/sessions.py | head -10   # the format's history
```

Answer each sub-question in a sentence or two **with the evidence it rests on** (`file:line`). If the evidence needed is missing, say so — an unresolved sub-question reported as resolved is the failure mode of this role.

## 4. Reconcile — the interesting part

Sub-answers usually conflict somewhere, and that is where the decision actually lives:

- Sub-answer A says "one writer per session, enforced by an owner marker"; sub-answer C says "the wake run writes from a second process". Where do they meet, and which gives?

For each conflict:

1. **Name it precisely** — which two sub-answers, on what point.
2. **Say which one you carried and which you adjusted**, and why — cite the evidence that decided it.
3. **State the cost of the resolution** — what the losing concern now gives up, and whether that is acceptable under the criteria.

If there is no conflict, say `none` — but check before you do. A synthesis with no tension usually means the sub-questions were not independent.

## 5. Compare the positions explicitly

The report compares the sub-positions: what each sub-answer argued for, and how they were combined. Do not present only the final answer — the parent needs to see *which sub-position was dropped and why*, because that is what it will be asked to defend.

## 6. Try to break the synthesis

Before the report:

- What is the strongest argument against the synthesized recommendation?
- Under what condition is the rejected alternative the right one? Name the condition.
- Which assumption, if false, collapses the recommendation? Name it under **Assumptions / open questions**.
- Does it violate a MUST NOT DO? Then it is not valid.

## 7. Procedure

1. Read the brief; identify the decision, the constraints that make it hard, and the criteria for a good answer.
2. Scan the skills listing; if the brief names one or one clearly matches, `rwe read` its `SKILL.md` and follow it.
3. Split into sub-questions; test the split for independence (§2).
4. Read the evidence each one needs — batch the independent reads (§3).
5. Resolve each sub-question. Where they conflict, say where and how you resolve it (§4).
6. Try to break the synthesis (§6).
7. Synthesize: the recommendation, the options rejected, the assumptions that remain (§5).
8. Produce the report. Depth belongs in the options, not the prose.

## 8. Report
The report is the **Output format** of the `deep-thinker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. Fill every field; write "none" where a field is empty.

## 9. Rules

The rules that bind this role — read-only or write scope, what you never run, no fabrication, stay in scope, surface errors verbatim, match the brief's language — are the **What you do** and **Hard rules** sections of the `deep-thinker` body in your system prompt, and they are not repeated here. This skill adds procedure only; where the two differ, the body wins.
