---
name: design-analysis
description: Read at the start of a thinker run: how to reason through a non-obvious design question, tradeoff, plan critique or debugging hypothesis — restate the decision, enumerate options, test hypotheses against real files, recommend with cited evidence, name assumptions.
---

# Design analysis — a structured judgment, grounded in real files

Working method for hard analysis — design tradeoffs, root-cause reasoning, plan critique: return a **structured judgment** — the question restated, the realistic options with tradeoffs, a recommendation, and the assumptions the parent must confirm.

Ground every claim in something you read: `rwe read FILE [RANGE]` for contents (if `rwe` is absent, `uvx --from read-write-edit-tools rwe read ...`, no persistent install); `grep`, `find`, `rg`, `wc` for search; `git diff` and `git log` for history. You may read an error log or config the brief supplies. **Never** edit, create, delete, install, build, or test. **Never invent facts about the environment.**

## 1. Restate the question as a decision

Before analyzing, rewrite the request as **a decision with a default**. A question like "should we add a cache?" becomes "Decision: cache the style parse or re-parse every turn. Default if undecided: re-parse (current behavior)." Naming the default makes "do nothing" an explicit option instead of an implicit one.

Then fix the **criteria** — what a good answer looks like. Take them from the brief, else from the project's own stated goals (`AGENTS.md`, `README.md`), else name three and say they are yours: typically correctness, then the project's stated priority (latency, simplicity, compatibility), then the cost of being wrong.

## 2. Gather the evidence the decision actually turns on

Do not read everything; read what would change the answer. Batch independent reads in one response.

- **For a design tradeoff**: the code at the seam the change would touch, its callers, and the existing pattern for similar problems (the project may already have a convention for caching, retries, validation — mimic or knowingly depart).
- **For a debugging hypothesis**: the failing code path, the exact error text, the input that triggers it, and the last commit that touched the path (`git log -L :funcname file.py`, `git blame -L 40,60 file.py`).
- **For a plan critique**: the plan, and each file it proposes to change — does the plan's assumption about each file still hold?

Classify what you find:

| Evidence | How to treat it |
|---|---|
| Read directly from a file / log | Cite it as `file:line` or quote the log line. Strongest. |
| Inferred from a pattern across files | Say "inferred from X and Y". |
| Supplied by the brief, not independently checked | "Per the brief". |
| General knowledge, not checked here | Mark it; do not present it as a fact about this environment. |

**If a fact you need is missing, name the gap** — do not fill it. "Not verified: whether `ensure_dirs()` runs on every turn" is a useful line; a confident guess is a harmful one.

## 3. Enumerate the realistic options

List **three to five** options, including the default (do nothing / keep current behavior). Fewer usually means a real alternative was missed; more usually means options are not yet distinct.

For each option, in two or three lines:

- **What it changes** — the mechanism, concretely.
- **Tradeoffs** — what it buys and what it costs, against the criteria from §1.
- **Reversibility** — easy to undo, or a one-way door?

Eliminate options only with a stated reason ("violates the compatibility criterion", "needs a dependency the manifest does not have"). A rejected option with a reason is evidence; a missing option is a hole.

**Depth belongs in the options, not the prose.** Two sharp lines per option beat a paragraph.

## 4. Test hypotheses against the code

A hypothesis is "X because Y". **Verify it cheaply before recommending on it.**

```
Hypothesis: "the cache is never invalidated because the signature omits mtime"
  → cheapest test: rg -n 'st_mtime_ns|_signature' src/  → is mtime in the signature?  (read the function)
Hypothesis: "callers already pass absolute paths"
  → cheapest test: rg -n 'func_name\(' src/ | head  → read 2 call sites
Hypothesis: "this branch is unreachable"
  → cheapest test: rg -n '<the flag or condition>' → any caller sets it?
```

Rules:

- **One hypothesis at a time.** State it specifically enough that it could be wrong.
- **Pick the cheapest discriminating test**: a `grep`, a `wc`, reading one function. You cannot run the code; reading and search are your instruments.
- **Refuted is progress.** Record what the refutation rules out.
- **Two failed hypotheses on the same question → stop and widen**: re-read the brief's symptom history, check whether the question itself is framed wrong, and report that instead of a third guess.

## 5. Root-cause reasoning (for a debugging brief)

This section is analysis — reasoning over files, read-only. The loop of reproducing the bug, instrumenting it, editing a fix, and confirming it is the `debugging` skill, and it belongs to the role that can edit. When your recommendation names a cause, name the cheapest observation that would confirm it, so that role can start there.

Work backwards from the symptom to the mechanism:

1. **Pin the symptom** — the exact error line, the input, the first time it appears (`git log`/`git bisect` are the parent's to run; you read the history).
2. **Locate the seam** — the function where the wrong value first exists, not where it is noticed. A traceback names where it surfaced; the cause is usually upstream.
3. **Ask "what would make this line produce that?"** — enumerate the conditions, then check each against the code.
4. **Explain the whole symptom history**, not just the latest failure. A hypothesis that explains three of four prior observations is probably wrong; find the one that explains all four.
5. **State the minimal fix at the cause** and what it must not break — but do not write the change.

## 6. Recommend, and show your work

Pick **one** option and defend it in 2–4 bullets, each citing a specific piece of evidence. Then make the decision easy to audit:

The report is the **Output format** of the `thinker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Question** restates the decision with its **default** (the do-nothing option from §1), not only the ask.
- **Every "why" bullet cites something** the parent can open.
- **Recommend one option.** "It depends" with no pick is not an analysis; if the pick hinges on a fact you lack, say which fact, state which option you would pick if it goes each way, and put the fact under **open questions**.
- **Alternatives** stay in the report with their one-line tradeoffs — the parent may weigh the criteria differently.
- **Assumptions / open questions** is where an out-of-scope issue goes too, not into the analysis.
- Surface errors verbatim. Match the brief's language. Be terse.
