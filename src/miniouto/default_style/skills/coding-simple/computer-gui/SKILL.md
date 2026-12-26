---
name: computer-gui
description: How to drive GUI applications with the Computer tool — the screen model (one screen = one app; spawn / list / screen_info / resize / kill; screen= targeting), the full action table with its parameters and return lines, the launch → wait → screenshot → act → screenshot loop, coordinates, text entry and key names, reading a desktop and a screenshot, the throwaway browser profile, a provider without vision, the text-art screen action, availability, cleanup of only the screens you spawned, and verifying GUI work.
---

# Computer — driving a GUI

`Computer` drives real GUI applications inside virtual headless displays; Bash runs commands. What Bash covers: `curl` for an HTTP endpoint, `grep` for a file, `python` for a computation, `git` for version control, `jq` for JSON, `ffmpeg`, `pdftotext`, `convert`, a CLI flag, an HTTP API. What `Computer` covers — the things whose state exists only on screen:

| Situation | Example |
|---|---|
| A native dialog | A file picker, a "Save changes?" prompt, an installer wizard |
| A canvas or a drawing surface | An image editor, a diagram tool, a map |
| A drag gesture, a hover, a right-click menu | Anything whose state exists only on screen |
| A page that stays empty without JavaScript | A client-rendered app, a site behind a bot challenge that a real browser passes |
| A login-free interactive flow | A form or a wizard with no non-dynamic source behind it |
| Visual verification | Confirming that the TUI/window you changed actually renders |

The result of a GUI action exists only as pixels, so it is slower, more fragile, and harder to verify than a command. A site or app that offers an API or a non-dynamic source (docs markdown, `/llms.txt`, a sitemap, a JSON endpoint) has a second route to the same material. This skill is the how: the loop, the actions, several screens, browser isolation, reading a desktop, cleanup, and verification.

## 1. Availability and eyes

Two preconditions, both required:

1. **The tool must be registered.** It is registered only on Linux x86_64 (glibc ≥ 2.28) and can be switched off with `MINIOUTO_COMPUTER=0`. If the `Computer` tool is not in the tool list, it is unavailable — the command-line path serves instead, or the report says plainly that the task needs a GUI and the tool is unavailable. It is never silently pretended.
2. **The provider must be vision-capable.** `screenshot` hands over pixels, and pixels are the only thing that makes a GUI drivable — click coordinates are read off the image.

**The vision test is one call.** A single `screenshot` shows what comes back:

- **Pixels that can be seen** → the provider is vision-capable. Continue.
- **A text notice instead of an image** — it begins `Screenshot TAKEN and SAVED — but the model cannot receive it` — the provider cannot carry image tool results. The capture *is* on disk (the `Image saved to:` / `Saved to:` line names it) and the user's terminal shows it; only the model cannot see it. This is a property of the CURRENT provider (the openai chat-completions format cannot carry images; anthropic, openai-response and google can) — a provider that has been switched since is tried once more.

The test is **"can the pixels be seen?"**, not "did the call return something" — the notice is a full, non-empty result. On a notice:

- **Stop driving the GUI.** Clicks and typing would still be *sent* — the control actions are not blocked — but they would be acting blind, with no way to see what landed. That is not verification. The command-line path serves instead, or the report says plainly: "this task needs a GUI and my provider cannot see one."
- **`screen` is not a substitute.** It renders the display as Unicode art — meant for a terminal or a human to read, with no clickable coordinates and no readable UI text. **A GUI is never driven from it.** It serves exactly one thing: telling a human "the app is showing an error dialog".

A delegated run has the Computer tool too, and the same two preconditions apply to it.

## 2. Screens: one screen = one app

A **screen** is a virtual display running a single app. Screens are spawned lazily (default 1280×720), shared across calls, and identified by a label of the caller's choosing.

| Action | Fields | Returns |
|---|---|---|
| `spawn` | `text` = label (optional), `coordinate` = `[width, height]` (optional) | `Screen 'label' up (WxH). … Pass screen="label" on every action that should target it.` |
| `list` | — | One line per screen with its size, app pid and env, or `No screens. Use action=spawn to create one.` |
| `screen_info` | — | `Screen X: WxH, headless=…, app_pid=…` + a `WAYLAND_DISPLAY=… XDG_RUNTIME_DIR=… <command> &` line: the env vars for attaching more apps from Bash |
| `resize` | `coordinate` = `[width, height]` (16–16384) | `Screen X is now WxH.` (the size actually applied) |
| `kill` | `screen` = id | Tears down the screen **and its app**: `Screen X killed.` |

Rules:

- **One screen = one app.** For a second app, spawn a second screen. `launch` an app on a screen that already has one and its focus is replaced.
- **`screen=` targeting.** With no `screen` argument: zero screens → one is auto-spawned; exactly one → it is used; several → the call fails with `Multiple screens are up; pass screen="<id>"`. So `screen="<id>"` is passed on every action once more than one screen exists.
- **A label must be unique.** Spawning a label that already exists is rejected — kill it first or pick another name. A readable label (`text="browser"`, `text="editor"`) pays for itself later.
- **A dead screen is pruned on next use.** The error says it died and was removed from the registry; `spawn` it again, then re-issue the action. A dead screen's last screenshot is stale, so the loop starts over. It is not retried against the dead id.
- **Actions are serialized.** Every action runs under one lock, so parallel `Computer` calls do not run in parallel. They are issued one at a time, in order.

Typical multi-screen run:

```
spawn    text="browser"            → Screen 'browser' up (1280x720).
launch   screen="browser" text="firefox --no-remote --profile /tmp/task-profile"
wait     screen="browser" duration=2
screenshot screen="browser"
…
kill     screen="browser"
```

`list` shows every screen: its id, size, and app pid — the way back after losing track of which is which.

## 3. Actions

| Action | Fields | Returns / notes |
|---|---|---|
| `launch` | `text` = command line, e.g. `"firefox --no-remote --profile /tmp/task-profile"` | `Launched 'firefox' (pid N) on screen 'label'. …` The app's stdout/stderr goes to `<runtime_dir>/app.log`. |
| `screenshot` | (`chars`, `color`, `glyph` affect only the saved art) | The image, plus the `png_path` / `art_path` of the saved capture. A `.png` and an `.art` sibling are saved best-effort under `~/.miniouto/computer-screens/`. |
| `left_click` / `right_click` / `middle_click` | `coordinate` = `[x, y]`; omit to click at the current pointer | `Clicked left at (x, y).` |
| `double_click` | `coordinate` | `Double-clicked at (x, y).` |
| `mouse_move` | `coordinate` | `Pointer at (x, y).` |
| `left_click_drag` | `coordinate` = `[x1, y1]` (start), `end_coordinate` = `[x2, y2]` (end) | `Dragged from (x1, y1) to (x2, y2).` Both are required. |
| `scroll` | `scroll_direction` = `up`/`down`/`left`/`right`, `scroll_amount` = wheel detents (default 3), `coordinate` = where to scroll (optional) | `Scrolled down by 3 detents.` **Scroll goes to whatever is under the pointer**, so `coordinate` is passed to scroll a specific pane — or `mouse_move` to the pane first. |
| `type` | `text` — typed literally | `Typed N characters.` US layout; `"\n"` = Enter. |
| `key` | `text` = xdotool-style key or combo: `"enter"`, `"tab"`, `"f5"`, `"ctrl+s"`, `"alt+f4"` | `Pressed ctrl+s.` `key` splits on `+`, so it cannot type a literal `+` — `type` does. |
| `wait` | `duration` = seconds (default 1, max 30) | `Waited 2 s.` For longer waits, several `wait` calls are chained with a screenshot between them. |
| `resize` | `coordinate` = `[w, h]` (16–16384) | `Screen 'label' is now WxH.` |
| `screen_info` | — | Size, headless flag, app pid, and the env vars for attaching more apps from Bash |
| `list` | — | Every screen with its size and app pid |
| `close_app` | — | Closes the app on the screen and keeps the screen — for launching another app on the same screen |
| `kill` | `screen` = id | Tears down the screen **and** its app |

Notes that prevent common mistakes:

- **Scroll targets the pointer.** `scroll` goes to whatever is under the pointer. `coordinate` is passed to move first, or `mouse_move` to the pane, then scroll.
- **`type` cannot type a `+`** as a key; `key` splits on `+`. `type` is for literal text.
- **To type into a field, click it first** (to focus it), then screenshot to confirm the focus (a caret, a highlight), then `type`. A field that did not receive focus swallows the text or sends it to a shortcut. After typing, a screenshot confirms the field holds what was sent before it is submitted.
- **A new screen is 1280×720 by default.** Many sites and apps lay out differently at that size. `resize` to `[1440, 900]` or `[1920, 1080]` for a cramped layout, then screenshot.
- **`text` for `launch` is split as a shell command line** (`shlex`). Arguments that contain spaces are quoted.

## 4. The loop

```
launch app  →  wait 1–2 s  →  screenshot  →  decide  →  act (click / type / key / scroll / drag)  →  screenshot  →  …
```

One cycle is: **see → act → see again.**

1. `screenshot` — establish what is on screen *now*.
2. Read the target's coordinates off **that** screenshot.
3. Act — one action.
4. `screenshot` again — confirm the result before the next action.

**Always take a screenshot before clicking anything.** Coordinates come from the latest screenshot, never from an earlier one, from memory, or from a guess about where a button "usually" is. After anything that changes the screen — a click, a key, a scroll, a resize, a `wait` — a new screenshot is taken instead of assuming the result. Clicking on a stale image is how the wrong thing gets clicked, and then keeps getting clicked.

**Timing.** GUI apps take a moment to map a window — `wait` 1–2 seconds after `launch` before the first screenshot. After an action that loads or computes, `wait` then screenshot.

**User cancellation.** The user can press `esc` twice in the TUI to cancel an in-flight action. An action that fails with `Action cancelled by user (esc esc).` means the user stopped it — the GUI is left alone and nothing is asked; the report says what was being done.

### Coordinates

- Units are **screen pixels**; `(0, 0)` is the **top-left** corner; x grows rightward, y downward. A control's center is the safest target, not its edge.
- The tool contract says positions are **clamped to the screen**: an out-of-range point is not rejected, it lands somewhere not aimed for (an edge). A wrong coordinate fails quietly instead of loudly — which is why the coordinate is read off the latest screenshot rather than estimated.
- The screen's size is verified with `screen_info` (or the `spawn` / `resize` result) before computing positions from a proportion.

### Reading a screenshot

Say what is seen before acting on it: the window that has focus, the control about to be hit and its approximate center, and anything that says the previous action did not land (a still-open menu, an unchanged field, an error banner). If the screen did not change after an action, **the action is not repeated harder** — the reason is looked for (no focus, a modal in the way, the app still loading).

## 5. Reading a desktop — the first screenshot

The first screenshot tells what is being driven. Identify:

- **The window.** Its title bar, and whether it is maximized. A window smaller than the screen has a frame; coordinates inside the frame only.
- **The focused control.** A caret in a text field, a highlighted row, a dotted outline on a button.
- **Dialogs and overlays.** A consent prompt, a first-run wizard, an update notice. These are dismissed before anything else — they swallow clicks meant for the page.
- **Scale.** HiDPI settings can double logical coordinates. If a click lands visibly off its target, where the pointer appears in the next screenshot is compared with where it was aimed, and the aim is compensated.

Then work in the loop: one action, one screenshot. Scrolling goes a little at a time (`scroll_amount` 3–5) — a long scroll loses the place.

## 6. Browsers — your own profile, your own screen, cleaned up afterwards

**An automated browser must never touch the user's own browser session.** Pointing one at the user's real profile corrupts their session, cookies, and history.

1. **Create a throwaway profile directory for the task — before the launch.** Firefox refuses to start on a profile path that does not exist ("Your Firefox profile cannot be loaded. It may be missing or inaccessible." and a blank window) and never creates the directory itself (measured on Firefox 161); an empty one is enough, it is populated on first start:

   ```bash
   mkdir -p /tmp/<task>-profile
   ```

2. **Spawn a labelled screen**: `spawn` with `text="<task>"`.
3. **Launch the browser against that profile**, on that screen:
   - Firefox: `firefox --no-remote --profile /tmp/<task>-profile 'https://…'` — the same flags in every bundle
   - Chromium: `chromium --user-data-dir=/tmp/<task>-profile` (creates the directory itself; also `google-chrome`, `brave`: same flag). `--no-first-run --no-default-browser-check` suppresses first-run dialogs.
   - Chrome: `google-chrome --user-data-dir=/tmp/<task>-profile`
   - A headless alternative: to *render* a page and read it, `chromium --headless --dump-dom URL` gets the DOM after JavaScript with no screen at all.
4. **Treat that profile as disposable.** It holds nothing of the user's. Never `--profile` a path under the user's home that was not created for this task.
5. **Navigate by URL.** Click the address bar (`ctrl+l`), `type` the URL, `key "enter"`. Clicking through homepages is slow and brittle.
6. **Kill the screen at the end**, then remove the throwaway profile with one explicitly named path: `rm -r /tmp/<task>-profile` (one path, no wildcard). A profile created outside `/tmp` is deleted only by its explicit path.

A throwaway profile is also the legitimate way past a bot challenge that `curl` cannot pass: load the search page in the browser, accept or dismiss the consent dialog, and read the results from the screenshot.

## 7. Cleanup — only what is yours

- `kill` tears down a screen and its app. The screens **spawned by this run** are killed once they are done with.
- **Never kill a screen you did not spawn** — it may be a session the user is driving, and killing it destroys work in progress. **In doubt, `list` first** and kill only the ids created here.
- `close_app` closes the app and keeps the screen; it serves for launching another app on the same screen.
- Screens are also torn down automatically as the process exits, so a forgotten screen does not outlive the run — but a long session does not rely on that.
- Saved captures (`~/.miniouto/computer-screens/`) are pruned automatically to the newest 100 files; they need no cleaning.

Before the final report, every screen spawned by this run is killed and every throwaway profile created outside `/tmp` is removed by its explicit path.

## 8. Verifying GUI work

A GUI action is verified by the screenshot after it, not by the tool's "Clicked … at (x, y)" return — that line only says a click was sent. What counts as evidence:

- The **after-screenshot** shows the result: the saved file in the dialog, the changed value, the completed progress bar. The dialog closed, the page shows the expected content, the changed UI renders.
- Where possible, **confirm outside the GUI**: the file exists on disk (`ls -l`), the page is reachable (`curl`), the setting is in the config file. That is cheaper and more reliable than pixels.
- A result that could not be confirmed either way is **not verified**. The report says so; it does not describe what was expected to happen.

A GUI route that fails repeatedly (the app will not map its window, a dialog that cannot be dismissed, text that will not land) is stopped and reported with the last screenshot's description — not looped on.

## 9. Procedure

1. Confirm the Computer tool is in the tool list and that image results can be received (§1).
2. `spawn` a labeled screen; `launch` the app (a browser gets a throwaway profile — §6).
3. `wait` 1–2 s; `screenshot`.
4. Loop: read coordinates off the latest screenshot → one action → `screenshot`.
5. Dismiss overlays first; confirm focus before typing; scroll in small steps.
6. Verify the outcome visually — the dialog closed, the page shows the expected content, the changed UI renders (§8).
7. `kill` the screens spawned by this run (§7). Report what was done on screen and what was seen.

## Quick reference

| Situation | Do |
|---|---|
| Second app | `spawn` a second labelled screen; pass `screen=` on every action. |
| About to click | Screenshot first; read the coordinate off it. |
| `Multiple screens are up; pass screen=…` | `screen=` was omitted with several screens. Add it. |
| `Screen X died and was removed` | `spawn` it again, re-issue the action. |
| Browser | Own labelled screen + throwaway `/tmp/<task>-profile`; never the user's profile. |
| Done | `kill` the screens **you** spawned. Unsure what is yours → `list` first. |
| Proving it worked | After-screenshot, or better, a CLI check (`ls -l`, `curl`). |
| A screenshot comes back as a notice, not an image | The provider cannot see pixels. Stop driving; use the command-line path or say so. |
