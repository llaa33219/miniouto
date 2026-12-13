---
name: verification
description: Read when you verify a change, run checks or tests, decide whether work is done, or debug a failure: the real-surface check per surface kind, the hypothesis-driven debugging loop, diagnosing a failed check, recording evidence, and the done checklist.
---

# Verification — proving the change works, and knowing when you are done

Read this when you are about to verify a change, judge a task done, or debug a failure. The orchestrator prompt's rule is short: **never report work as done when the verification did not actually pass**, and **a subagent's claim is never evidence — its diff and your own check run are**. This skill is the procedure behind it.

## 1. The four layers, in order

```
1. Build / lint / typecheck   → necessary, never sufficient
2. Tests                      → the focused ones first, then the suite the project runs
3. The real surface           → exercise what the user will actually touch
4. The done checklist (§6)    → the claim you are about to make, item by item
```

Skipping a layer is allowed only when the project has no such layer (no typechecker, no tests). Say that in the report rather than passing over it.

### Layer 1 — build, lint, typecheck

Run the project's **real** commands, read from its scripts — never guessed. Where to find them:

| Ecosystem | Look at | Typical |
|---|---|---|
| Python / uv | `pyproject.toml` `[tool.*]`, `Makefile`, `justfile`, CI config | `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest` |
| Node | `package.json` `scripts` | `npm run lint`, `npm run typecheck`, `npm test` |
| Rust | `Cargo.toml` | `cargo build`, `cargo clippy`, `cargo test` |
| Go | `Makefile` | `go build ./...`, `go vet ./...`, `go test ./...` |

If the brief names the commands, run exactly those. If it does not, discover them (CI config is the authority on what the project considers required) and **state which you ran**.

### Layer 2 — tests

- **Run the focused tests first** — the file(s) covering the change. Fast feedback; a failure here is about your change.
- **Then the suite the project runs.** A change can pass its own tests and break a neighbor's. If the full suite is slow, the brief may scope it — run that scope and say what you did not run.
- Disable randomization when you need a reproducible order (e.g. pytest's `-p no:randomly`), and re-run a test that fails once before believing it: flaky and broken look identical on first sight.

### Layer 3 — the real surface (the layer that gets skipped)

Build, lint and typecheck prove the code is well-formed. They do not prove it does the thing. **Exercise the surface the user will touch**, not an adjacent proxy:

| What changed | The real check | Not this |
|---|---|---|
| A CLI command | **Invoke the CLI** as a user would, with real arguments; check the output and the exit code | importing the module and calling an internal function |
| A library function | **Write a small driver** — a throwaway script or REPL call that calls the public API with realistic inputs, including the edge cases | reading the implementation and agreeing with it |
| An HTTP endpoint | **`curl` it** — the real method, path, headers, body; check status, body, and the failure case | calling the handler function directly |
| A TUI | **Drive it** — in a pty (headless), or with the Computer tool if it has no text interface | unit-testing the render function |
| A GUI | **The Computer tool**: act, then screenshot to confirm (see the `computer-gui` skill) | trusting the "Clicked …" return line |
| A config / build file | **Make the tool consume it**: run the build, the formatter, the loader | eyeballing the YAML |
| A migration | **Apply it against a scratch database**, then inspect the schema | reading the SQL |
| A script | **Run it** on a realistic input, in a scratch directory | `bash -n` alone |

Rules:

- **Test the failure path too.** Bad input, missing file, permission denied. A change that only works on the happy path is half verified.
- **Use a scratch location.** `/tmp/...`, a throwaway database, a temporary directory. Never exercise a destructive path against real data.
- **Capture the actual output** — the command, the exit code, the relevant lines. "Should pass" is not evidence.

### Driving a TUI headlessly

A TUI has no plain stdin/stdout interface, so test it through a pty. With the standard library:

```bash
python3 - <<'PY'
import os, pty, sys, time, select
cmd = sys.argv[1:]  # e.g. ["uv", "run", "miniouto", "--help"]
pid, fd = pty.fork()
if pid == 0:
    os.execvp(cmd[0], cmd)
time.sleep(2)
out = b""
while True:
    r, _, _ = select.select([fd], [], [], 0.5)
    if not r: break
    try: chunk = os.read(fd, 65536)
    except OSError: break
    if not chunk: break
    out += chunk
os.write(fd, b"\x03")            # Ctrl-C to exit
os.waitpid(pid, 0)
text = out.decode("utf-8", "replace")
import re
plain = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", text)   # strip ANSI color/cursor escapes
print(f"captured {len(text)} chars; mentions 'help': {'help' in plain.lower()}")
open("/tmp/tui_capture.txt", "w").write(plain)
PY
```

Then `rwe read /tmp/tui_capture.txt` and look for the screen the change was supposed to produce. (`expect`, `script`, or `tmux send-keys` + `capture-pane` do the same with less code when installed.)

## 2. After an editor delegation

The parent owns verification. In order, with real tool calls:

1. **`git diff`** — see every changed file and hunk yourself. Check the file list against the brief's EXPECTED OUTCOME: an unexpected file is scope drift even if the change is good.
2. **`rwe read` the changed files** — not just the diff. A hunk can be correct in isolation and wrong in context (a duplicate definition further down, an import that is now unused).
3. **Run the checks yourself** (layers 1–3). The editor's pasted output is a claim.
4. **`rwe read` the plan** — mark the step, log what was verified.
5. If the change is risky, dispatch a `reviewer` and/or a `validator`. Their verdicts are also checked against real output.

## 3. Debugging — by hypothesis, never by trial

**Never change code "to see what happens".** Every edit is the test of a stated hypothesis. When a change is a bug fix and you need the execution procedure — the minimal reproducer, isolation, `git bisect` in a scratch worktree, instrumentation commands, and the regression check — read the `debugging` skill; it runs this loop step by step.

```
1. READ the actual error        → full text, the first frame in your code, the last line
2. REPRODUCE it                 → the smallest command that triggers it, reliably
3. FORM ONE hypothesis          → "X because Y" — specific enough to be wrong
4. CHEAPEST TEST FIRST          → a print/log/assert at the suspect point, a one-line driver, a debugger breakpoint
5. CONFIRMED?                   → fix minimally, at the cause
   REFUTED?                     → the observation is new data. Back to 3, with a different hypothesis.
6. RE-VERIFY                    → the original repro passes; then layers 1–3
```

Rules:

- **Read the error before touching anything.** The traceback's last line names the exception; the first frame inside the project names where it surfaced. Most bugs are visible in those two lines.
- **Reproduce first.** A bug you cannot reproduce is a bug you cannot prove fixed.
- **One hypothesis at a time, one change at a time.** Two edits at once mean you learn nothing from the result.
- **Test the hypothesis cheaply** before changing logic: `grep` the call sites, print the value at the boundary, `python -c` the suspect function on the failing input. A debugger (`pdb`/`breakpoint()`, `--pdb`, `lldb`) when prints are not enough.
- **Bisect when lost.** `git bisect` for a regression; comment out half the path for a mystery. Narrowing is progress even before you understand the cause.
- **After two failed attempts on the same bug, stop editing** and dispatch a `thinker` with the full symptom history — what you tried, what you observed, what each observation ruled out — before the third.
- **Fix at the cause, minimally.** Do not wrap the symptom in a try/except unless the error is genuinely expected there; say so if you do.

### Diagnosing a failed check (validator or your own run)

| Symptom | First thing to check | Then |
|---|---|---|
| Test fails only in the full suite | Test isolation — shared state, a fixture that mutates a global, order dependence. Run it alone, then with its neighbors. | Re-run with the suite's random seed fixed. |
| Fails locally, passes in CI (or the reverse) | Environment — versions, env vars, timezone/locale, dependencies not in the lock file. | Compare `--version` of the toolchain; diff the environment the CI sets. |
| Flaky | Shared resource — a port, a temp file name, a clock, the network. | Run it N times in a shell loop (`for i in 1 2 3; do uv run pytest <nodeid> -q -p no:randomly >/dev/null 2>&1 \|\| f=$((f+1)); done` — `--count` needs the `pytest-repeat` plugin, which is usually not installed and then exits 4); find the shared thing and isolate it. |
| Timeout | An infinite loop or a blocking I/O call on a path that used to return quickly. | Add a timeout to the test, then find where it blocks. |
| Import / collection error | A syntax error, a missing dependency, a circular import, a renamed module. | Read the error line; `python -c "import pkg"` / `ruff check` on the file. |
| Passes but the behavior is wrong | The test asserts too little, or tests a proxy. | Go to layer 3 — exercise the real surface. |

**Never make a check pass by weakening it** — deleting a test, loosening an assertion, adding a skip — unless the check itself is wrong, and then say exactly why, in the report. That is a decision the parent or the user makes, not something to slip in.

## 4. Recording evidence

The final report states what changed, the verification evidence, and the residual risk. Evidence is **the command plus its real output, abbreviated to the signal** — enough that a reader could re-run it and compare.

- Quote the exit code and the summary line: `uv run pytest tests/test_styles.py -q → 118 passed, 1 skipped in 2.26s`.
- For a failure, quote the **first** error and the frame in your code — not fifty lines of context. Surface it verbatim; do not paraphrase.
- For a real-surface check, the input and the observed output: `curl -s localhost:8000/health → {"status":"ok"}` (http=200).
- **Never write the same evidence twice.** Never paste output you did not read.
- Anything you could not verify is listed under residual risk as **"not verified"** — plainly. A named gap is honest; an implied absence of gaps is a false claim.

## 5. When verification cannot run

If a required command is missing, an environment is unavailable, or the brief's verification is underspecified: **stop and report** — which check, why it could not run, what would unblock it. Do not pick a different, easier check and present it as the one that was asked for. Do not report partial success as success.

## 6. The done checklist

**Done means all of this.** Walk it item by item before writing "done"; an item that does not hold is named in the report.

- [ ] **Target files were read before they were modified.**
- [ ] **The diff is minimal** — no reformatting, no drive-by refactor, no unrelated "clean up". (`git diff --stat` and a read of every hunk.)
- [ ] **Build, lint, and (where one exists) typecheck exit 0.**
- [ ] **Tests exit 0**, with tests added or updated for the changed behavior.
- [ ] **The real surface was exercised** (§1 layer 3), including the failure path where one exists.
- [ ] **The plan is current** — deleted when complete, or kept with accurate progress when paused.
- [ ] **Subagent claims are confirmed** by reading the changed files and running the checks yourself.
- [ ] **Every rung above T0 issued at least one real `miniouto chat … --role <tag>` command**; any direct run records its concrete T0 exception.
- [ ] **Every parallel layer went out as N separate `--bg` commands in one response.**
- [ ] **Any cited external content was actually fetched** (see the `web-research` skill) — and read.
- [ ] **The skill list was scanned** and a matching skill followed (or "no skill matched" noted).

If any item cannot hold, the task is not done. Say which check failed, why, and what would unblock it.

## Quick reference

| Situation | Do |
|---|---|
| Which commands? | The brief's, else the project's scripts / CI config — never guessed. Say which you ran. |
| Tests pass, is it done? | Not until layer 3: exercise the real surface the user touches. |
| An error | Read the full text → reproduce → one hypothesis → cheapest test → minimal fix → re-verify. |
| Two failed fix attempts | Stop. Dispatch a `thinker` with the symptom history. |
| A subagent says it passed | `git diff`, `rwe read`, run it yourself. |
| A check is in the way | Do not weaken it. Report it. |
| Could not verify something | Say "not verified" and name it under residual risk. |
| Still deciding *whether* to make the change — comparing approaches, probing an unfamiliar API | That is exploration, not verification: read the `experimentation` skill. This skill proves a change already made; that one tests options before any project file is edited. |
