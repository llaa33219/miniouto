---
name: verification
description: Read when a change is ready to be checked and before any "done" claim — covers finding the real verification commands, exercising the real surface (CLI, HTTP, library, TUI), reading a delegated validator's evidence, debugging by hypothesis when something fails, and the done checklist.
---

# Verification

A task is done when the verification command actually passes and the diff is minimal — not when you made one attempt. This skill is the procedure behind that rule. Verification is **delegated by default** to `validator` or `commander` (or run by the owning `editor` for a simple implementation); what this skill covers is how the surface is exercised, how the evidence is read, and what happens when it fails.

## 1. Find the real commands — never guess them

Verification commands are read from the project, not recalled:

```bash
ls                                  # which manifest exists?
cat pyproject.toml | sed -n '/\[tool/,/^$/p'   # pytest / ruff / mypy config
cat package.json | jq '.scripts'    # npm scripts
cat Makefile | grep -E '^[a-z-]+:'  # make targets
just --list                         # justfile recipes
```

Where to look, by ecosystem:

| Ecosystem | Build | Lint | Typecheck | Tests |
|---|---|---|---|---|
| Python (uv) | — | `uvx ruff check .` | `uv run mypy src/` | `uv run pytest -q` |
| Python (pip) | — | `ruff check .` | `mypy .` | `pytest -q` |
| Node / TS | `npm run build` | `npm run lint` | `npx tsc --noEmit` | `npm test` |
| Rust | `cargo build` | `cargo clippy` | (the compiler) | `cargo test` |
| Go | `go build ./...` | `go vet ./...` | (the compiler) | `go test ./...` |

Use only what the project actually has. A project with no typecheck step has no typecheck to run; say "no typecheck configured" rather than inventing one. Read the expected output from the scripts and docs where they state it.

**Run the narrow check first, then the wide one.** The one test file or the one module proves the change in seconds; the full suite proves nothing else broke. A full suite alone hides which test covers the change; a narrow run alone hides the breakage elsewhere.

## 2. Read a delegated validation

A `validator` or `commander` returns a report. A report is a claim until you have checked it:

1. **Every command line is present, exactly.** "`pytest` passed" is not a command. `uv run pytest tests/test_x.py -q -p no:randomly → exit 0` is.
2. **Every exit code is present.** No exit code, no verdict.
3. **The signal lines are quoted.** `9 passed in 1.76s`, `0 errors`, `BUILD SUCCESS`. Not "tests passed".
4. **Nothing was skipped silently.** `1 skipped` is reported; `deselected`, `xfail`, `--lf`, `-k` filters are named. A suite that was filtered down did not run in full.
5. **The validator edited nothing.** If the report mentions changing a file to make a check pass, the validation is void — re-dispatch after the edit is reverted.

When in doubt, run a parent smoke check yourself — the narrow command, once. It supplements the delegated validation; it does not replace it.

## 3. Exercise the real surface

Build, lint, and typecheck are necessary, not sufficient. They prove the code parses and satisfies its own types. They do not prove the change does what was asked. **The real surface is the thing the user touches.** A CLI change is verified by invoking the CLI; an HTTP endpoint by calling it; a library function by a small driver; a TUI by driving it.

| Change | Real-surface check |
|---|---|
| CLI flag or command | Run the real command in a scratch directory. Check stdout, the exit code, and the files it did or did not write. |
| HTTP endpoint | `curl -sS -i -X METHOD 'http://127.0.0.1:PORT/path' -H 'Content-Type: application/json' -d '{…}'` against a locally started server; check status, headers, body. |
| Library function | A ten-line driver script that imports it, calls it on a normal input, an empty input, and a malformed input, and prints the results. |
| TUI | Launch it in a real terminal (a `pty` or the `Computer` tool with a terminal emulator) and look at the first screen. |
| File format / parser | Feed it a real sample file and a truncated one. |
| Migration | Run it against a copy of a realistic schema, then run the downgrade if one exists. |
| Config / build change | A clean build from a fresh environment (`rm -rf`-free: use a new directory). |

Rules for a real-surface check:

- **Isolate it.** A scratch directory, a throwaway port, a temporary database. Never the user's real data or a production URL.
- **Clean up by explicit path.** Each thing you created is removed by its one named path.
- **Capture what the user would see** — the output, the status, the rendered screen — not just an internal assertion.

## 4. Debugging by hypothesis

When a check fails:

1. **Read the actual error.** Whole traceback, not the last line. The failing file:line and the assertion message are the evidence.
2. **Reproduce it narrowly.** Find the single test or the single input that fails. If only the full suite fails, the failure is an interaction — find which test pollutes which.
3. **Form one hypothesis.** "X is None because Y returns early when Z is empty." A hypothesis names a mechanism; "something is wrong with the timeout" is not one.
4. **Verify the hypothesis before changing code.** Add a print, run the one-liner that calls the suspect function, or assert the intermediate value. Confirm the mechanism is what you said.
5. **Fix minimally** — the one place the mechanism lives. No refactor while debugging.
6. **Re-run the narrow check, then the wide one.**

**Never change code "to see what happens".** An unverified change that happens to make a test pass has hidden the bug, not fixed it — and you cannot say why it works.

**Escalation:**

- **Two failed attempts on the same bug** → stop editing and dispatch a `thinker` with the full symptom history: the error text, what you tried, what each attempt changed in the output, your current hypothesis.
- **A flaky test** → run it in isolation three times and count. There is no repeat flag to lean on: `--count` / `-count` belong to the `pytest-repeat` plugin, which is not a dependency of this project or of most projects, and without it pytest exits 4 (`usage error`). Use a shell loop instead: `f=0; for i in 1 2 3; do uv run pytest tests/test_x.py::test_name -q -p no:randomly >/dev/null 2>&1 || f=$((f+1)); done; echo "failed=$f of 3"`. Report it as flaky with the pass/fail counts; never report a flaky pass as a pass.
- **An environment failure** (missing tool, port in use, permission) → fix the environment or report the blocker; do not patch the code around the environment.

This section states the rule; the **`debugging`** skill is the expanded loop for a failure whose cause is unknown — reproducing narrowly, verifying the hypothesis with an observation before any edit, isolating by `git bisect run` or by halves when the location is unknown, fixing one thing, and proving both the repro and the absence of regressions. Read it before editing a failure that is not yet understood. Two neighbors are not the same thing: **`experimentation`** proves an approach **before** it is applied; `debugging` finds why something that is already applied does not work.

## 5. Prove the tests test something

A test that would pass without the change is a failed test. Check it mechanically:

```bash
git diff | sha256sum > /tmp/before.txt            # fingerprint of your uncommitted change, taken first
git stash push -- src/path/to/change.py            # stash only the production change (editor only)
uv run pytest tests/test_new_feature.py -q         # → MUST fail
git stash pop
git diff | sha256sum | diff /tmp/before.txt -      # → no output: the change is exactly restored
uv run pytest tests/test_new_feature.py -q         # → MUST pass
```

**Who may run this.** A stash is a write to the working tree. It is the **owning `editor`'s** step — the role that wrote the change is the role that sets it aside and restores it. A read-only role (`validator`, `commander`) never stashes: its hard rules forbid a command that mutates state, and a stash made by someone who does not own the change leaves the tree in a state the editor did not put it in. A read-only run that was handed this check reports it as *not run (stash is a write — the editor's step)* and the editor supplies the two runs.

**How the editor does it — carefully.** Use `git stash push -- <the production files only>`, never a bare `git stash`, so the new tests stay in place. When the new test sits in a file that is already tracked — the common case, a function appended to an existing `tests/test_*.py` — a bare stash takes that file too: the run comes back green because it ran nothing new, and the check is silently void. That is the one mistake that turns a failed test into a false pass (a brand-new untracked test file survives a bare stash, which is why this hides: the procedure works on some trees and lies on others). Stash only paths you changed in this task; the tree may hold the user's or the parent's in-progress work, and a path you did not write is not yours to set aside.

**Confirm the restore.** Take the `git diff | sha256sum` fingerprint *before* stashing and compare after `git stash pop` — no output means your change is back exactly. Do not use `git status --short` for this: the test run itself drops `__pycache__/` directories, so a status diff reports a difference on a perfectly restored tree. If stashing is unsafe (a worktree with other people's changes), copy the original file aside by explicit path and restore it afterwards. Either way, the report says: *the new test fails without the change (observed), passes with it, and the change was restored (fingerprint compared)*.

## 6. Evidence — what counts

| This | Is |
|---|---|
| `uv run pytest tests/test_a.py -q` → `exit 0`, `12 passed in 0.9s` | Evidence |
| "The tests pass" | A claim |
| `src/x.py:42` with the line quoted | Evidence |
| "The function handles empty input" | A claim |
| The `curl` status line and body you captured | Evidence |
| "The endpoint works" | A claim |
| `rwe read` of the changed file showing the new lines | Evidence |
| A subagent's report you have not opened | Nothing |

Keep the evidence ledger as you go — `| Claim | Evidence | Status |` with status `verified` or `unverified`. A row with no evidence is a guess. If you cannot produce evidence, the row says **unverified** and the report says so. "Should pass" is not evidence.

## 7. Done checklist

All of the following, or the task is not done. Say which check failed, why, and what would unblock it.

- [ ] Target files were read before they were modified.
- [ ] The real build, lint, and (where configured) typecheck were run — exit 0, output captured.
- [ ] Tests exit 0. The new tests fail without the change (§5, observed).
- [ ] The real surface was exercised, not an adjacent proxy (§3).
- [ ] Every non-trivial task used the required real delegations; any direct exception is stated in the report.
- [ ] Subagent claims were confirmed by reading the changed files and the real command output.
- [ ] Falsification found nothing unresolved — the inverted behavior, the named edge cases, the brief re-read as a reviewer (L7).
- [ ] The diff is minimal — no reformatting, no drive-by refactor (inspect `git diff --stat` and `git diff`).
- [ ] The documentation is synced and `INDEX.md` is current; the plan is current.
- [ ] Every parallel layer went out as N separate `--bg` commands in one response.
- [ ] Any cited external content was actually fetched.
- [ ] The skill list was scanned and a matching skill followed (or "no skill matched" noted).
- [ ] Screens you spawned are killed; scratch artifacts you created are removed by explicit path.

## 8. Procedure

1. Find the real commands (§1). Narrow first, then wide.
2. Dispatch the validation (`validator` / `commander`), or run it as the owning `editor` for simple work.
3. Read the returned report against §2. Smoke-check yourself if anything is missing.
4. Exercise the real surface (§3).
5. On failure: debug by hypothesis (§4). Two failures → `thinker`. Fix, re-verify.
6. Prove the tests test something (§5).
7. Fill the ledger (§6). Walk the done checklist (§7).
8. Report: what passed, with the lines; what is unverified, by name.
