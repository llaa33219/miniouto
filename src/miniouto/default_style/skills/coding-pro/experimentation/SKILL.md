---
name: experimentation
description: Read this before applying a change whose behavior is not yet certain — when choosing between implementation approaches, validating an unfamiliar API, deciding whether a fix works, or evaluating a library in this codebase before committing to it. Covers hypothesis formation, controlled experiment design (variables, control group, reproducibility), isolated scratch environments (/tmp, no project pollution), execution with observation logs, verdict and apply decision. The post-apply proof is `verification`, not this skill.
---

# Experimentation

Working method for answering "does this approach work here?" **before** applying it: form a hypothesis, design a controlled experiment in an isolated environment, run it with observations recorded, judge the outcome, and only then decide whether to apply.

This skill is the **pre-apply exploration loop**. It pairs with, and is not a replacement for, `verification`: `verification` proves an applied change works on the real surface; `experimentation` decides *whether* to make that change. When the experiment's verdict is "apply", the next step is `implementation-craft` (for an editor) or the style's confirm gate (§7) — the experiment itself authorizes nothing.

## 1. When to experiment — and when not to

| Situation | Route | Why |
|---|---|---|
| An API's real behavior in this environment is uncertain | **Experiment** | Reading docs alone leaves version-specific edge cases unknown |
| Choosing between two implementation approaches | **Experiment** | Tradeoffs are measurable; arguments are not |
| A library or tool must be evaluated before adoption | **Experiment** | Marketing and benchmarks rarely survive contact with this codebase |
| A web finding must be confirmed locally | **Experiment** | A cited claim still has to hold on this interpreter and OS |
| A bug's root cause is unconfirmed | **`debugging`** | That skill owns the reproduce → hypothesize → isolate loop |
| A suspected performance issue needs a before/after comparison | **`performance-analysis`** | That skill owns the measure → improve → re-measure loop |
| The question is settled by the project's own code, tests, or docs | **No experiment** — read | The answer is already on disk |
| The change is mechanical and its behavior is fully specified | **No experiment** — apply | A probe for an obvious change is work the task does not need |
| An already-applied change must be proven on the real surface | **`verification`** | That skill owns the post-apply proof |

In short: `verification` runs after the edit; `experimentation` decides what you are about to edit — or stops you from editing at all.

## 2. Form the hypothesis

Write the hypothesis down in one falsifiable sentence **before** writing any code.

```
Hypothesis: Replacing the hand-rolled retry loop with a retry library will keep the existing
           retry semantics (3 attempts, exponential backoff) and pass tests/test_retry.py.
Falsifier:  Any existing retry test fails, or the new path needs a public API the library lacks.
Decision:   Holds → adopt the library; refuted → keep the hand-rolled loop.
```

1. **Name what would falsify it.** An experiment whose outcome cannot fail proves nothing.
2. **State the decision it feeds.** "If true → adopt approach A; if false → keep B." No decision, no experiment.
3. **Keep it single.** One experiment tests one variable. "Try the new library and also bump Python" is two experiments and answers neither.

## 3. Design the experiment — control the variables

A result you cannot reproduce is an anecdote. Before running, write down:

| Element | What to fix | Why |
|---|---|---|
| **Independent variable** | The one thing that differs between runs | Anything else that changes is confounding |
| **Control group** | The current behavior, measured the same way | Without a baseline, "faster" or "works" is meaningless |
| **Dependent measure** | The observable you record: exit code, output text, timing, memory | Decided before the run, not chosen after |
| **Held constant** | Interpreter version, dependency versions, env vars, input data, working directory | Reproducibility |
| **Repetitions** | Enough runs for a stable reading (timing needs several; correctness usually needs one) | Noise |

**If the experiment touches Python, check what is actually installed** — do not assume a dependency exists because the manifest lists it:

```bash
uv run python -c 'import importlib.metadata as m; print(m.version("httpx"))'   # the version that will really run
uv run python -c 'import sys; print(sys.version)'
```

## 4. Build the isolated environment

The experiment must leave **zero trace** in the project unless the decision is "apply". Two isolation levels:

### 4.1 Scratch file, project environment

For a probe of an installed dependency or of the project's own API: write the driver **outside the repository** and run it with the project's interpreter.

```bash
mkdir -p /tmp/exp-<name> && cd /tmp/exp-<name>
uv run --project /abs/path/to/project python probe.py            # uses the project's venv without cd-ing into it
uv run --project /abs/path/to/project --with httpx python probe.py   # a package the project does not have, ephemeral
```

### 4.2 Second checkout when the experiment edits source

When the probe must modify project source to see the effect, do **not** edit the real tree. Work on a copy:

```bash
git worktree add --detach /tmp/exp-<name>-wt HEAD      # a second checkout of the current commit, sharing the object store
# …edit and run inside /tmp/exp-<name>-wt, then remove it by its explicit path:
git worktree remove /tmp/exp-<name>-wt
```

## 5. Run and record observations

Run the experiment and record what actually happened, not what was expected.

```bash
cd /tmp/exp-<name>
uv run --project /abs/path/to/project python probe.py > run1.log 2>&1; echo "exit=$?" | tee -a run1.log
```

- **Record the verdict-relevant signal**, per run: exact command, exit code, timing, output diff versus the control run. Do not record everything; record what decides the hypothesis.
- **Run the control first.** The control is the same probe against the current code, executed under identical conditions.
- Error output is evidence too — paste it verbatim into the log; a paraphrased error is a lost observation.
- **Capture before the scratch directory is gone.** Capture the signal lines into the plan file or the report before deleting the scratch dir.

## 6. Judge the outcome

Compare experiment run against control run on the dependent measure chosen in §3.

1. **Compare like with like.** Same interpreter, same input, same machine state (no build running alongside).
2. **Check the surprise rule.** If the outcome contradicts the hypothesis, do not rationalize it — it is a finding, and often the most valuable one.
3. **Re-run when the reading is noisy.** When two runs of the same setup disagree, the experiment is unreliable — increase repetitions or tighten the control; do not pick the run that agrees with the hypothesis.
4. **Allow "do not apply".** The decision can be a refusal. A refuted hypothesis that saves a day of wasted implementation is a success.

## 7. Decide: apply or not

The experiment ends in exactly one of three verdicts. State it plainly.

| Verdict | When | Next step |
|---|---|---|
| **Apply** | Hypothesis held: the dependent measure moved as predicted, with no regression on the control | `implementation-craft` for the real edit, then `verification` |
| **Do not apply** | Hypothesis refuted, or the cost exceeded the falsifier | Record the finding; report it; close the branch |
| **Inconclusive** | Noise exceeded the effect, or a confound appeared | Tighten the design (more reps, stricter isolation) and run once more; if still inconclusive, report as not decided |

Before applying anything the gate covers (a dependency bump, a behavior change), pass through the style's confirm gate (§7). The experiment is evidence for the proposal, not a permit.

## 8. Common traps

- **Skipping the control.** Without a baseline there is no "better", only "different".
- **Confounding two changes.** Bumping a dependency and rewriting the call site in the same run tells you nothing about either.
- **Leaving artifacts in the project tree.** Every file under `./.miniouto/scratch/` is something the user must clean up later; every file in `/tmp` is nothing.
- **Leaking probe code into the product.** A `print` added to measure is a bug if it survives. Remove instrumentation before reporting; or keep it out of the project entirely by probing from `/tmp`.
- **Treating a passing experiment as a done task.** The experiment is evidence for a decision. The change is done only when `verification` proves the applied change on the real surface.
- **Asking the user to decide.** The experiment exists to produce a decision with evidence; report the verdict and the recommended next move, and let the confirm gate handle authorization.
