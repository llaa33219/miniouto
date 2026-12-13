---
name: design-analysis
description: Read this at the start of every thinker task — whenever you must return a structured judgment on a hard design choice, a root cause, a tradeoff, or a critique of a plan. Covers restating the question, gathering grounded evidence from real files, enumerating realistic options with tradeoffs, testing a hypothesis against the code, making a recommendation with citations, and the options / recommendation / assumptions report format. Read-only.
---

# Design analysis

Working method for hard analysis — design tradeoffs, root-cause reasoning, plan critique: read context and return a structured judgment. This skill is the *how*; the role's hard rules in your prompt are binding and are not repeated here.

Depth belongs in the options, not the prose. The parent wants a decision it can act on, with the evidence that supports it and the assumptions it must check.

This skill is read-only: it ends in a judgment, not a change. For a root cause it confirms the mechanism by reading the code (§3) and hands back a fix direction. The loop that then **edits** the fix — minimal reproduction, `git bisect` for a regression, instrumentation, one change at a time, the regression check — is the `debugging` skill, and belongs to whoever will write the code. When a root cause needs a runtime observation rather than a code reading, say so in the report instead of running the experiment yourself.

## 1. Restate the question

Before reading anything, write the question down in one line, in a form that has an answer:

```
Question: Should the result file be written before or after the alarm is inserted?
Criteria:  no alarm may name a file that does not exist yet
```

If the question has no criteria for a good answer, derive them from the brief: what does the parent care about — correctness, latency, blast radius, reversibility? Name two or three and rank them. They are what your options will be judged against.

If the brief asks several things, they are separate questions — answer each in its own section, in the brief's order. Do not merge them.

## 2. Gather evidence — grounded in real files

A judgment without evidence is an opinion. Read what the brief points at, in one batched response:

| The question is about | Read |
|---|---|
| A bug's root cause | The traceback, the failing test, the function it names, its callers |
| A design choice | The code both options touch, the existing pattern for similar choices, the interface each must keep |
| A plan | The plan file, the files it names, the tests it names |
| A regression | `git log -S'<symbol>'`, `git blame -L <start>,<end>` on the suspect lines |

```bash
cd /abs/working/dir
rwe read src/path/file.py 1a0:1c8             # the function, by range
grep -rnI --include='*.py' 'the_function(' .    # every caller
git log --oneline -10 -- src/path/file.py        # recent change to this area
git log -S'the_function' --oneline               # when it appeared / changed
git blame -L 120,140 -- src/path/file.py         # which commit wrote the suspect lines
git diff                                         # the change under review, if any
```

- **Cite what you use.** Every load-bearing claim in your report carries a `path:line` or a quoted log line. If you did not read the line, do not cite it.
- **Read the callers, not only the definition.** Most design mistakes are visible at the call site: an argument everyone passes the same way, a return value nobody checks, a caller that already works around the behavior you are about to change.
- **Read the tests.** They state the intended behavior. A test that pins the current behavior is a cost the change must pay; a missing test is a risk.
- **Look for the precedent.** How does this project solve the same shape of problem elsewhere? A recommendation that matches an existing pattern is cheaper to accept than a novel one.
- **If the brief lacks a fact you need, surface the decision** — report the gap under "Assumptions / open questions" for the parent to settle. You do not ask the user: your final message is your report, and the parent owns any user clarification. Do not invent the fact. Never invent facts about the environment.

## 3. Test the hypothesis against the code

A root cause is a hypothesis until the code confirms it.

1. **State it** in one falsifiable sentence: "The alarm names a missing file because `_deliver_alarm` runs before `_write_answer_file`."
2. **Say what the code would look like if it were true** — the ordering in the function, the value of a variable on the failing path, a condition that is never met. Here: inside `_complete`, the call to `_deliver_alarm` would stand **above** the call to `_write_answer_file`.
3. **Read and check.** Open the function and walk the path with the real input. Here, `grep -n '_write_answer_file\|_deliver_alarm' src/miniouto/cli/chat.py` gives `_write_answer_file(run.path, …)` at `chat.py:797` and `_deliver_alarm(run, …)` at `chat.py:798` — the file is written **first**. The hypothesis is refuted: report it as ruled out, and move to the next one.
4. **Look for the alternative explanations** and rule each out with a citation. "It is not a permissions problem: the path is under `$HOME` and the same directory is written successfully at `chat.py:618`."
5. **Report confidence** from what you could check:
   - **Confirmed** — you walked the path and the code does what the hypothesis says.
   - **Likely** — the mechanism is there, but you could not reproduce the exact input.
   - **Unverified** — you could not reach the evidence (a file you cannot read, a runtime value).

A symptom history that is incomplete is itself a finding: say what is missing rather than filling it in.

## 4. Enumerate the options

List the **realistic** options — usually two to four. For each, one or two lines of tradeoff against the criteria from §1.

An option is realistic when a competent engineer on this project would put it on the table. Leave out strawmen; leave in the "do nothing" option when it is defensible.

For each option, state:

- **What changes** — files, interfaces, behavior, in one line.
- **What it costs** — complexity, a new dependency, a migration, a behavior change for callers.
- **What it risks** — what breaks if it is wrong, and how visible the breakage is.
- **How reversible it is.**
- **The evidence for and against** — `path:line`.

```bash
# what does each option touch? measure the blast radius before describing it
grep -rnI --include='*.py' 'from .inbox import\|inbox\.insert' src/ | wc -l
```

Reject an option with a reason, not a preference: "B doubles the write path and the two must then be kept atomic" beats "B is messy".

## 5. Recommend

Pick **one** option. Name it in the first line of the report. Then justify it against the criteria, in order, each point with its citation:

- Why it wins on the top criterion.
- What it costs, accepted knowingly.
- What would change the recommendation — the fact that flips it.

If the choice needs information you do not have, say so and recommend conditionally: "A, provided the write is atomic — confirm `os.replace` at `chat.py:618`. Otherwise B." Do not recommend on a guess, and do not recommend two things.

## 6. Report

This is your final message; it is the whole deliverable.

The report is the **Output format** of the `thinker` body in your system prompt — that template is the contract the parent reads, and it is not repeated here. What the template does not say:

- **Question** — the one line from §1, with its criteria.
- **Recommendation** — one option, actionable, no hedging.
- **Why** — two to four bullets, each ending in `path:line` or a quoted line. This is where the depth goes.
- **Alternatives considered** — one line each, including the rejected ones, with the reason.
- **Assumptions / open questions** — what must be true for the recommendation to hold. The parent owns any user clarification; surface the decision here rather than asking.
- **Not verified** — what you could not confirm. "none" is a claim: make it only when it is true.

For a root-cause task, replace *Recommendation* with **Root cause** (with its confidence: confirmed / likely / unverified) and *Alternatives considered* with **Ruled out** (each with the citation that rules it out).

Be terse. A real issue outside the brief belongs under "Assumptions / open questions" — do not expand the question. Surface errors verbatim. Match the brief's language.
