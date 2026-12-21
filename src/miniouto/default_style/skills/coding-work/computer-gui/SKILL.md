---
name: computer-gui
description: Read this BEFORE your first `Computer` action of a run — launching, screenshotting, clicking or typing on a virtual screen, or opening a browser — and again whenever you are considering a GUI for a job a command might already do (fetch a page, read or convert a file, drive git, call an API): decide CLI-first here first. Covers whether a GUI is required at all, the spawn → launch → screenshot → act loop, coordinates, browser profile isolation, a provider without vision, and cleanup.
---

# Computer — driving a GUI, and only when a GUI is required

Read this before your **first** `Computer` action of a run. `Computer` drives real GUI applications inside virtual headless displays. It is the **last** resort for automation, not the first: it is slower, more fragile, and harder to verify than a command, and its result exists only as pixels.

The rules in the orchestrator prompt (prefer the CLI; one screen = one app; never touch the user's browser profile; kill only what you spawned; needs a vision-capable provider) stay binding. This skill is the procedure.

## 1. Decide: is a GUI genuinely required?

Work down this tree and stop at the first "yes":

```
Is there a command that does the SAME job?
├── yes → use it. curl, grep, python, git, jq, ffmpeg, pdftotext, convert, a CLI flag, an HTTP API.
└── no
   └── Does the site/app offer an API or a non-dynamic source? (docs markdown, /llms.txt, sitemap, a JSON endpoint)
       ├── yes → use it. (See the web-research skill.)
       └── no
           └── Is the thing you need only on screen — a native dialog, a canvas, a drag gesture, a login-free interactive flow,
               a page that is JavaScript-only AND has no other source?
               ├── yes → the Computer tool is justified.
               └── no   → you have not looked hard enough for a CLI; look again.
```

A GUI is never justified for something `bash` can do faster and more reliably. Typical mistakes: opening a browser to read a page that `curl` fetches; opening a file manager to rename something `mv` handles; driving an IDE to run a test that `pytest` runs.

## 2. Check that you can actually use it

Two preconditions, both required:

1. **The tool must be registered.** It is registered only on Linux x86_64 with glibc ≥ 2.28, and can be switched off with `MINIOUTO_COMPUTER=0`. If the `Computer` tool is not in your tool list, it is unavailable — use the CLI path or say plainly that the task needs a GUI and the tool is unavailable. Never silently pretend.
2. **Your provider must be vision-capable.** `screenshot` hands you pixels, and pixels are the only thing that makes a GUI drivable.

**Test (2) with one call before you build a workflow on it.** Take a single `screenshot` and look at what comes back:

- **Pixels you can see** → your provider is vision-capable. Continue.
- **A text notice instead of an image** — it begins `Screenshot TAKEN and SAVED — but the model cannot receive it` — your provider cannot carry image tool results. The capture *is* on disk (the `Image saved to:` / `Saved to:` line names it) and the user's terminal shows it; only you cannot see it. This is a property of the CURRENT provider (the openai chat-completions format cannot carry images; anthropic, openai-response and google can) — if the provider has been switched since, try `screenshot` once more.

The test is **"can I see the pixels?"**, not "did the call return something" — the notice is a full, non-empty result:

- **Stop driving the GUI.** Clicks and typing would still be *sent* — the control actions are not blocked — but you would be acting blind, with no way to see what landed. That is not verification, so it is not allowed. Switch to the command-line path, or say plainly: "this task needs a GUI and my provider cannot see one."
- **`screen` is not a substitute.** It renders the display as Unicode art — meant for a terminal or a human to read, with no clickable coordinates and no readable UI text. **Never try to drive a GUI from it.** It is useful for exactly one thing: telling a human "the app is showing an error dialog".

A delegated run has the Computer tool too, and the same two preconditions apply to it.

## 3. Screens: one screen = one app

A **screen** is a virtual display running a single app. Screens are spawned lazily (default 1280×720), shared across your calls, and identified by a label you choose.

| Action | What it does | Returns |
|---|---|---|
| `spawn` | Creates a new screen. `text` = label (optional), `coordinate` = `[width, height]` (optional). | `Screen 'label' up (WxH). … Pass screen="label" on every action that should target it.` |
| `list` | Lists every screen with its size, app pid and env. | One line per screen, or `No screens. Use action=spawn to create one.` |
| `screen_info` | One screen's size, app pid, and the env vars for attaching more apps from Bash. | `Screen X: WxH, headless=…, app_pid=…` + a `WAYLAND_DISPLAY=… XDG_RUNTIME_DIR=… <command> &` line |
| `resize` | `coordinate` = `[width, height]`. | `Screen X is now WxH.` (the size actually applied) |
| `kill` | Tears down a screen **and its app**. | `Screen X killed.` |

Rules:

- **For a second app, spawn a second screen** and pass `screen="<id>"` on every action that targets it. One app per screen.
- **Pass `screen=` explicitly once more than one screen exists.** With no `screen` argument: zero screens → one is auto-spawned; exactly one → it is used; several → the call fails with `Multiple screens are up; pass screen="<id>"`.
- **A label must be unique.** Spawning a label that already exists fails — kill it first or pick another name.
- **A dead screen is pruned on next use.** The error says it died and was removed; `spawn` it again, then re-issue the action. Do not keep retrying against the dead id.
- **Actions are serialized.** Every action runs under one lock, so parallel `Computer` calls do not run in parallel. Issue them one at a time, in order.

## 4. The loop

```
launch app  →  wait 1–2 s  →  screenshot  →  decide  →  act (click / type / key / scroll / drag)  →  screenshot  →  …
```

**Always take a screenshot before clicking anything**, and take another after anything that changes the screen. Click coordinates come from the **latest** screenshot, never from an earlier one and never from memory of where something "usually is".

| Action | Parameters | Notes |
|---|---|---|
| `launch` | `text` = command line, e.g. `"firefox --no-remote --profile /tmp/task-profile"` | Returns the pid; the app's stdout/stderr goes to `<runtime_dir>/app.log`. **GUI apps take a moment to map their window — wait 1–2 s, then screenshot.** |
| `screenshot` | (`chars`, `color`, `glyph` affect only the saved art) | Returns the pixels. A `.png` and an `.art` sibling are saved best-effort under `~/.miniouto/computer-screens/`. |
| `left_click` / `right_click` / `middle_click` | `coordinate=[x, y]`; omit to click at the current pointer | |
| `double_click` | `coordinate=[x, y]` | |
| `mouse_move` | `coordinate=[x, y]` | |
| `left_click_drag` | `coordinate=[x1, y1]`, `end_coordinate=[x2, y2]` | Both are required. |
| `scroll` | `scroll_direction` = `up`/`down`/`left`/`right`, `scroll_amount` = wheel detents (default 3), optional `coordinate` | **Scroll goes to whatever is under the pointer**, so pass `coordinate` to scroll a specific pane. |
| `type` | `text` | Types literally, US layout. `"\n"` = Enter. |
| `key` | `text` = xdotool-style combo: `"enter"`, `"tab"`, `"f5"`, `"ctrl+s"`, `"alt+f4"` | To type a literal `+`, use `type`, not `key`. |
| `wait` | `duration` in seconds (default 1, **max 30**) | |
| `close_app` | — | Closes the app on the screen without killing the screen. |

### Coordinates

- Units are **screen pixels**; `(0, 0)` is the **top-left** corner.
- The tool contract says positions are **clamped to the screen**: an out-of-range point is not rejected, it lands somewhere you did not aim for (an edge). So a wrong coordinate fails quietly instead of loudly. This is why you read the coordinate off the latest screenshot rather than estimating it.
- Verify the screen's size with `screen_info` (or the `spawn` / `resize` result) before computing positions from a proportion.

### Reading a screenshot

Say what you see before acting on it: the window that has focus, the control you are about to hit and its approximate center, and anything that says the previous action did not land (a still-open menu, an unchanged field, an error banner). If the screen did not change after an action, **do not repeat the action harder** — look for why (no focus, a modal in the way, the app still loading).

### Text entry

Click the field first (to focus it), then `type`. A field that did not receive focus swallows the text or sends it to a shortcut. After typing, screenshot to confirm the field holds what you sent before submitting.

## 5. Browsers: your own profile, your own screen, cleaned up afterwards

**An automated browser must never touch the user's own browser session.** Pointing one at the user's real profile corrupts their session, cookies, and history.

1. **Create a throwaway profile directory for the task**: `mkdir -p /tmp/<task>-profile`. Firefox refuses to start on a profile path that does not exist and never creates it itself (measured on Firefox 161); an empty directory is enough.
2. **Spawn a labelled screen**: `spawn` with `text="<task>"`.
3. **Launch the browser against that profile**, on that screen:
   - `firefox --no-remote --profile /tmp/<task>-profile 'https://…'` — the same flags in every bundle
   - `chromium --user-data-dir=/tmp/<task>-profile` (also `google-chrome`, `brave`: same flag). Add `--no-first-run --no-default-browser-check` to suppress first-run dialogs.
   - A headless alternative: if you only need to *render* a page and read it, `chromium --headless --dump-dom URL` gets you the DOM after JavaScript with no screen at all — prefer that when it is enough.
4. **Treat the profile as disposable.** Never `--profile` a path under the user's home that you did not create.
5. **Kill the screen when done**, then remove the throwaway profile with one explicitly named path: `rm -r /tmp/<task>-profile` (one path, no wildcard).

## 6. Clean up — only what is yours

- `kill` tears down a screen and its app. Kill the screens **you** spawned, once you are done with them.
- **Never kill a screen you did not spawn** — it may be a session the user is driving, and killing it destroys work in progress. **When in doubt, `list` first** and kill only the labels you created.
- `close_app` closes the app and keeps the screen; use it when you will launch another app on the same screen.
- Screens are also torn down automatically when the process exits, so a forgotten screen does not outlive the run — but do not rely on that for a long session.
- Saved captures (`~/.miniouto/computer-screens/`) are pruned automatically to the newest 100 files; you do not need to clean them.

## 7. Verifying GUI work

A GUI action is verified by the screenshot after it, not by the tool's "Clicked … at (x, y)" return — that line only says a click was sent. What counts as evidence:

- The **after-screenshot** shows the result: the saved file in the dialog, the changed value, the completed progress bar.
- Where possible, **confirm outside the GUI**: the file exists on disk (`ls -l`), the page is reachable (`curl`), the setting is in the config file. Prefer this — it is cheaper and more reliable than pixels.
- A result you could not confirm either way is **not verified**. Say so; do not describe what you expected to happen.

When the GUI route fails repeatedly (the app will not map its window, a dialog you cannot dismiss, text that will not land), stop and report the symptom with the last screenshot's description — do not loop on it.

## Quick reference

| Situation | Do |
|---|---|
| "I need to open a browser to read this page" | First: `curl`, the docs' markdown source, or `chromium --headless --dump-dom`. Only then Computer. |
| First `Computer` action of the run | One `screenshot` to test vision. Empty → give up on the tool, say so. |
| Second app | `spawn` a second labelled screen; pass `screen=` on every action. |
| About to click | Screenshot first; read the coordinate off it. |
| `Multiple screens are up; pass screen=…` | You omitted `screen=` with several screens. Add it. |
| `Screen X died and was removed` | `spawn` it again, re-issue the action. |
| Browser | Own labelled screen + throwaway `/tmp/<task>-profile`; never the user's profile. |
| Done | `kill` the screens **you** spawned. Unsure what is yours → `list` first. |
| Proving it worked | After-screenshot, or better, a CLI check (`ls -l`, `curl`). |
