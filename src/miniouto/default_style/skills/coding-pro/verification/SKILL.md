---
name: verification
description: Read this before claiming any work is done, before choosing how to prove a change works, when a check fails and you need to debug it, and before accepting a subagent's "verified" claim. Covers real-surface verification (CLI, HTTP endpoint, library function, TUI), building a driver, hypothesis-driven debugging, the done checklist, and how to record evidence.
---

# Verification

"Should work" is not verification. A task is done when a **real command** proved it, and its **real output** is in the report. This skill is *how* to get that evidence: the style's §11 (Verification) points here, and the done checklist this skill ends with (§8) is the one to walk.

This skill proves a change that is already applied. It does not decide whether to apply one — when the behavior of a not-yet-made change is uncertain, that question belongs to the `experimentation` skill (hypothesis, isolated `/tmp` experiment, control run, apply / do-not-apply verdict). A passing experiment is not verification, and verification is not an experiment: run the experiment first, apply, then come back here.

## 1. The principle: exercise the real surface

Build, lint, and typecheck are necessary, **not sufficient**. They prove the code compiles and conforms; they do not prove the change does what the user will observe. For every change, identify the surface the caller touches and hit that surface directly.

| You changed | The real surface | How to exercise it |
|---|---|---|
| A CLI command, flag, or output | the command itself | Run the exact command the user would, with the exact flags. Compare its output, and its exit code. |
| An HTTP endpoint | the running endpoint | Start the server, `curl` the route with the method and body in question, read status and body. |
| A library function or class | a call into it | Write a small driver that imports it and calls it with a realistic input. |
| A TUI or interactive app | the rendered app | Drive it in a pty (§3.4), or with the Computer tool if it is graphical. |
| A script or tool | invoking it | `uv run python -m <module> …`, `./tool …`; run it from the working directory the user would. |
| A config, schema, or migration | the thing that reads it | Load it with the real loader; run the migration against a throwaway database. |
| A prompt, style, or template | the rendered output | Call the function that assembles it and read the result (§3.5). |
| A test or fixture | the test run | Run it; then prove it can fail (§5). |

An adjacent proxy — a unit test for a CLI parser when the bug is in the CLI's output, a linter for a runtime behavior — does not count as the real surface.

## 2. Before the first check

1. **Use the commands the brief or project names.** Take build/lint/test commands from the scripts, the manifest, the docs, or `--help`. Never guess them from the manifest. If the brief names verification commands, run those, in that order.
2. **If verification is missing or underspecified, stop and report.** Do not pick verification commands yourself and do not invent a threshold. A missing necessary command is a blocker.
3. **Know what "pass" looks like** before you run: an exit code, a line of output, a count. Write it down.
4. **Capture the baseline** when the change fixes a bug: run the check once on the unmodified code to see the failure you expect to disappear.

## 3. Real-surface recipes

### 3.1 CLI

```bash
# exact command the user runs; -a strips loop noise when the tool offers it
uv run miniouto skill list --style coding-pro
echo "exit=$?"

# a flag's behavior: compare before/after, and against the help text
uv run miniouto chat --help | grep -n -- '--return'
```

Quote the relevant lines of output and the exit code. For a command that writes files, list what it wrote (`git status --short`, `ls -la <path>`).

### 3.2 HTTP endpoint

```bash
uv run uvicorn app:app --port 8765 &   SERVER=$!
sleep 1.5
curl -sS -X POST http://127.0.0.1:8765/items -H 'content-type: application/json' -d '{"name":"x"}' -w '\n%{http_code}\n'
curl -sS http://127.0.0.1:8765/items/1 -w '\n%{http_code}\n'
kill $SERVER
```

Always print the status code (`-w '%{http_code}'`) and always stop the server you started. Use a high, uncommon port so you do not collide with one already running.

### 3.3 Library function — a driver

Write a throwaway driver, run it, then delete it. It should use a **realistic** input, including the edge the change is about:

```bash
cat > /tmp/driver_token.py <<'PY'
import sys
sys.path.insert(0, "/home/luke/miniouto/src")
from miniouto.core.runtime import expand_prompt_tokens
print(expand_prompt_tokens("hi {style} {cwd}", session="s", style="coding-pro"))
PY
uv run python /tmp/driver_token.py; echo "exit=$?"; rm /tmp/driver_token.py
```

Put drivers outside the repository (`/tmp`) so they never appear in the diff. When a driver must live in the repo temporarily, name it in the report and delete it before finishing.

### 3.4 TUI — headless pty

A TUI needs a terminal. Give it a pseudo-terminal and send it keystrokes, capturing what it renders:

```bash
uv run python - <<'PY'
import os, pty, select, time, subprocess, sys
cmd = [sys.executable, "-m", "miniouto", "--help"]      # the TUI's real entry point
pid, fd = pty.fork()
if pid == 0:
    os.execvp(cmd[0], cmd)
out = b""
end = time.time() + 6
while time.time() < end:
    r, _, _ = select.select([fd], [], [], 0.5)
    if r:
        try:
            chunk = os.read(fd, 65536)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
os.write(fd, b"\x03")                                   # Ctrl-C to exit
time.sleep(0.5)
os.kill(pid, 9)
text = out.decode("utf-8", "replace")
print(len(text), "bytes; contains 'session':", "session" in text)
i = text.find("session")                                     # show the match, not the tail
print(text[max(0, i - 200): i + 200] if i >= 0 else "NOT FOUND")
PY
```

The capture is full of ANSI escape sequences; assert on a distinctive string rather than reading it whole. If the TUI needs real graphics the pty cannot supply, use the Computer tool (`computer-gui`).

### 3.5 Prompt or template

```bash
uv run python - <<'PY'
from pathlib import Path
from miniouto.storage.styles import parse_style
outo, roles = parse_style(Path("src/miniouto/default_style/coding-pro.md").read_text(encoding="utf-8"))
print(len(outo), [r.name for r in roles])
PY
```

Assert on structure that matters — the role list, the presence of a token, a byte count — not on the whole text.

## 4. Debugging — by hypothesis

When a check fails:

The steps below are the short form. When the fix is yours to edit and the bug is not settled by them — a regression with a known-good commit, a value that goes wrong somewhere you have not located, instrumentation you will need to remove — read the `debugging` skill and follow its execution loop: minimal reproduction, `git bisect`, isolate to the line where the value first goes wrong, fix one thing, confirm no regression. Read-only root-cause reasoning that must return a judgment rather than a change is the `design-analysis` skill.

1. **Read the actual error.** The whole message, the traceback, the first frame in your code. Copy it verbatim. Do not paraphrase it and do not skim it.
2. **Reproduce it on demand.** Narrow to one command that shows the failure in a few seconds. A bug you cannot reproduce on demand is a bug you cannot prove fixed.
3. **Form one hypothesis** — a sentence: "X is None when Y, because Z." Say what observation would confirm or refute it.
4. **Verify the hypothesis before fixing.** Add a print or an assertion at the suspect point, or run the driver with a debugging flag, and look.
5. **Fix minimally** — the one change the confirmed hypothesis calls for. No refactor, no "while I am here".
6. **Re-run the reproduction.** Failing → fixed? Then run the full check set.
7. **Loop.** Still failing → new hypothesis, informed by what the last one ruled out.

Never change code "to see what happens" — that is not a hypothesis, it is a guess, and a guess that happens to pass leaves you not knowing why.

**After two failed fix attempts on the same bug, stop editing.** Dispatch a `thinker` with the full symptom history — the original error, both hypotheses, both fixes, both results — before a third attempt. A third guess by the same author repeats the same blind spot.

## 5. Prove the test can fail

A new test that passes before the fix proves nothing. For each test you add or change:

1. Apply the test without the fix → the test must **fail**. The cleanest way is to run the new test *before* the fix exists; to check afterwards, set the production change aside and put it back.
2. Restore the fix → the test passes.

If it passes in both states, it is not testing the behavior. Record both runs.

**If you set the change aside with `git stash` — it is a write to the working tree, so do it carefully.** The rule is the same in every role: a **read-only role never stashes** (it is the `validator`/`test-verification` rule: diagnose, do not touch the tree); whoever owns the change — you, or the `editor` — may, but only as `git stash push -- <the production files you changed>`, never a bare `git stash`. A bare stash also removes a new test that sits in an already-tracked file, and the run comes back green for having run nothing new — a false pass. Before stashing, fingerprint the change (`git diff | sha256sum > /tmp/before.txt`); after `git stash pop`, compare (`git diff | sha256sum | diff /tmp/before.txt -` → no output). A stash you cannot confirm restored is a broken tree, not a verified test.

## 6. After a delegated editor

A subagent's claim is not evidence — its diff and your test run are.

1. **Read the changed files.** `git status --short`, `git diff --stat`, then `git diff` and `rwe read` on each changed file. Confirm the changed-file list equals the brief's EXPECTED OUTCOME.
2. **Run the checks yourself**, or dispatch a `validator` when the criteria are pass/fail and the verdict should be auditable. Read the validator's real output.
3. **Read the plan.** Check the steps off only for what you just confirmed.
4. **Walk MUST NOT DO** against the diff: scope, dependencies, reformatting, drive-by edits.

## 7. Evidence — record it as you go

For every check, capture: the **exact command**, the **exit code**, and the **signal lines** of output.

```
uv run pytest tests/test_styles.py -q -p no:randomly → exit 0 — 10 passed in 0.12s
uv run ruff check src/miniouto/storage/skills.py  → exit 0 — All checks passed!
```

- Abbreviate output to the signal, but never alter it. Quote failures **verbatim**.
- Do not type output from memory; paste what the tool returned.
- Keep failed runs in the record too — "attempt 1 failed with X, fixed Y, attempt 2 passed" is stronger than a lone pass.
- A command you could not run is **"not verified"**, stated plainly, with the reason.

## 8. Done checklist

A task is done only when **all** of these hold. You may not call work complete on theoretical correctness.

- [ ] Every target file was read before it was modified.
- [ ] The diff is minimal — no reformatting, no drive-by refactor, no scope creep. (`git diff` read end to end.)
- [ ] The project's build, lint, and (where one exists) typecheck commands exit 0.
- [ ] The project's test command exits 0, with tests added or updated for changed behavior — and each new test was shown to fail without the fix.
- [ ] The **real surface** was exercised (§1), not only an adjacent proxy.
- [ ] The plan is updated, every step checked off, and either the task is verifiably complete (delete the plan) or work paused with accurate progress (keep it).
- [ ] Subagent claims are confirmed by reading changed files and running the relevant checks.
- [ ] Every parallel layer went out as N separate `--bg` commands in one response.
- [ ] Any external content cited was actually fetched, not recalled.
- [ ] The skill list was scanned, and a matching skill's SKILL.md was read and followed (or "no skill matched" is noted).

If any cannot be satisfied, the task is **not done**. State which check failed, why, and what would unblock it.
