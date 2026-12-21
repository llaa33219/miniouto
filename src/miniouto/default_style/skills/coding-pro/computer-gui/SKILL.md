---
name: computer-gui
description: Read this BEFORE the first `Computer` action of a run — whenever you need to launch or drive a GUI app in a virtual headless display, click or type into a window, take and read screenshots, open a JavaScript-rendered page or a site that curl cannot fetch, or verify a UI change visually — and again whenever you are considering a GUI for a job a command might already do (fetch a page, read or convert a file, drive git, call an API): decide CLI-first here first. Also read it when screenshots come back as text instead of an image. Covers the spawn → launch → screenshot → act → screenshot loop, the screenshot-before-click rule, coordinate rules, multi-screen isolation, cleanup, and what to do without vision.
---

# Computer GUI

The Computer tool drives GUI apps inside virtual headless displays. One screen runs **one app**. The core loop is: `launch` → `screenshot` → act → `screenshot`.

**Always take a screenshot before clicking anything.** Click coordinates come from the latest screenshot; never from memory, from an earlier screenshot, or from a guess.

## 1. Decide whether you need the GUI at all

The GUI is the slowest and least precise tool available. Use it only when the job genuinely needs a rendered surface. Work down this list and stop at the first that works:

| The job | Prefer | Use Computer only when |
|---|---|---|
| Call an HTTP API, read a static page | `curl` via Bash | The page is JavaScript-rendered or needs a click to reveal content |
| Read a file, edit text | `rwe` via Bash | Never |
| Run a CLI, a build, a test | Bash | Never |
| Drive a TUI | Bash in a pty | The TUI needs real terminal graphics you cannot capture |
| Search the web | `curl` on a search engine or API | Every engine blocks `curl`, or results are rendered by script — see `web-research` |
| Use an app that has no CLI (a browser-only console, a desktop editor, an installer wizard) | — | This is the Computer's real job |
| Confirm what a user will see | — | A screenshot is the evidence |

If a CLI exists for the action, use the CLI. A GUI session costs one call per screen state and each screenshot is large.

## 2. Actions

| Action | Fields | Returns |
|---|---|---|
| `spawn` | `text` (optional label — becomes the screen id), `coordinate` (optional `[width, height]`) | `Screen '<id>' up (WxH).` |
| `list` | — | One line per screen: id, size, app pid, env |
| `launch` | `text` = command line; `screen` | `Launched '<cmd>' (pid N) on screen '<id>'.` |
| `screenshot` | `screen` | The pixels, as an image you can see |
| `screen` | `screen`, `chars`, `color`, `glyph` | A **text rendering** of the same pixels — not an image |
| `screen_info` | `screen` | Size, app pid, and the env vars for attaching more apps from Bash |
| `left_click` / `right_click` / `middle_click` | `coordinate [x, y]` (or none = click at pointer); `screen` | `Clicked <button> at (x, y).` |
| `double_click` | `coordinate`; `screen` | `Double-clicked at (x, y).` |
| `left_click_drag` | `coordinate` (start), `end_coordinate` (end); `screen` | `Dragged from … to …` |
| `mouse_move` | `coordinate`; `screen` | `Pointer at (x, y).` |
| `scroll` | `scroll_direction` (up/down/left/right), `scroll_amount` (wheel detents, default 3), `coordinate` (optional — moves the pointer there first); `screen` | `Scrolled <dir> by N detents.` |
| `type` | `text` (literal; `\n` = Enter); `screen` | `Typed N characters.` |
| `key` | `text` (xdotool style: `enter`, `tab`, `f5`, `ctrl+s`, `alt+f4`); `screen` | `Pressed <keys>.` |
| `wait` | `duration` (seconds, ≤ 30) | `Waited N s.` |
| `resize` | `coordinate [width, height]`; `screen` | `Screen '<id>' is now WxH.` |
| `close_app` | `screen` | `App on screen '<id>' closed.` |
| `kill` | `screen` | `Screen '<id>' killed.` |

`scroll` goes to whatever is under the pointer: pass `coordinate` to move first when the pointer is not already over the target.

## 3. Screens

- A screen is created lazily with a default size of **1280×720** when you act without one. With exactly one screen up you may omit `screen`; with several, **every action must name its screen** — omitting it is an error listing the ids.
- Run several apps = several screens: `spawn` with `text="browser"`, `spawn` with `text="editor"`, then `launch` on each. The label becomes the screen id. A label already in use is rejected: `kill` it first or pick another label.
- `list` shows every screen with its size and app pid. `screen_info` prints the `WAYLAND_DISPLAY` / `XDG_RUNTIME_DIR` values for attaching an extra GUI app to that screen from Bash:
  `WAYLAND_DISPLAY=… XDG_RUNTIME_DIR=… <command> &`
- A screen whose compositor dies mid-session is pruned, and the next call tells you to spawn it again — re-issue `spawn`, `launch`, and re-navigate. State does not survive.
- The screen's runtime directory (`XDG_RUNTIME_DIR=/run/user/<uid>/vwayland/<screen-id>`) holds the app's stdout/stderr in `app.log`. **`kill` removes it** — when an app misbehaves, read `app.log` (`rwe read`) *before* killing the screen, or the evidence is gone.
- `screen_info` reports `app_pid=none` when the launched process has already exited: the app died on startup. Read `app.log` before concluding anything.

### Browser profile isolation — the screen is NOT a sandbox

What is isolated is the **display**, not the user. A launched app inherits the caller's ordinary environment: `HOME` is the user's real home and `XDG_CONFIG_HOME` / `XDG_DATA_HOME` are not overridden (measured: a launched process saw `HOME=/home/luke`, no `XDG_*_HOME`). Consequences:

- **A browser launched here reads the user's real browser profile** — history, cookies, saved logins, extensions — unless you give it a private profile explicitly.
- So the page may open already logged in as the user. Do not treat that as authorization to act on their accounts: read what the task needs, change nothing, submit nothing, buy nothing.
- When the task should not touch the user's profile, launch a throwaway one and say so in the report. **Create its directory first** — Firefox refuses to start on a profile path that does not exist ("Your Firefox profile cannot be loaded. It may be missing or inaccessible." and a blank window; measured on Firefox 161 with `--no-remote`, with `--new-instance`, and with neither). It never creates the directory itself:

  ```bash
  mkdir -p /tmp/mo-profile-<name>
  firefox --no-remote --profile /tmp/mo-profile-<name> 'https://example.com'
  ```

  Same flags in every bundle, so a procedure learned in one style holds in another: Firefox `--no-remote --profile <dir>`, Chromium / Chrome / Brave `--user-data-dir=<dir>` (they create the directory themselves). An existing empty directory is enough — Firefox populates it on first start.
- Never type the user's credentials unless the brief supplies them. A login wall without supplied credentials is a report item, not a problem to solve.
- If a logged-in view is required and none is supplied, that is a decision for the parent — surface it.

## 4. The loop

```
1. spawn (optional; needed for a label or a non-default size)
2. launch  "firefox --no-remote --profile /tmp/mo-profile-<name> 'https://example.com'"   → wait 1–2 s → screenshot   (directory created in §3)
3. look at the screenshot: decide ONE action and its coordinate
4. act     (left_click / type / key / scroll)
5. screenshot again                        → confirm the action did what you meant
6. repeat 3–5 until the goal is on screen
```

Rules:

- **One action, then a screenshot.** Batching several clicks between screenshots means one mis-aimed click corrupts every click after it, and you cannot tell which.
- **After any action that changes the screen, screenshot again** rather than assuming the result. A click that opened a dialog moves every subsequent target.
- **A `launch` is not a loaded page.** GUI apps take a moment to map their window: `wait 1–2` then `screenshot`. An empty or black first screenshot means "not ready yet" — wait and screenshot again, up to two or three times, before concluding failure.
- **Coordinates come from the latest screenshot only.** The screenshot is in screen pixels: `(0, 0)` is the top-left corner, `x` grows right, `y` grows down. Positions are clamped to the screen, so an out-of-range coordinate lands on the edge instead of failing — a click "on the edge" is a sign your coordinate was wrong.
- **Aim at the center of the target**, not its border. For a button or link, estimate its bounding box from the screenshot and click the middle.
- **Scrolling invalidates coordinates.** After `scroll`, take a new screenshot before the next click.
- **Typing is literal, US layout.** Use `type` for text and `\n` for Enter. Use `key` for shortcuts and special keys. To type a literal `+`, use `type` — `key` splits on `+`.

## 5. Reading a screenshot

- **`screenshot` gives you the pixels.** Use it to see the page and to pick exact coordinates.
- **`screen` gives you text, not a picture.** It is a coarse Unicode rendering of the same pixels: good for checking that *something* is on screen (a window exists, a button is highlighted), useless for reading fine text. The result states the cell-to-pixel ratio, but a cell in the art is **not** a pixel of the screen, and its coordinates are an approximation — **never click from art**; coordinates come from a screenshot only. `cat` the `.art` file it names for the full render.
- **Read the actual content.** A screenshot proves what is on screen only if you look at it: the page title, the error text, the field values. Then quote what you saw.

## 6. Common recipes

**Open a page and read it** (when `curl` returns a JavaScript shell):

```
spawn            text="browser"
launch           text="firefox --no-remote --profile /tmp/mo-profile-<name> 'https://example.com'"   screen="browser"   (mkdir -p the profile first — §3)
wait             duration=2
screenshot       screen="browser"
```

**Fill a search box:** `screenshot` → `left_click` the center of the input → `type` the query → `key` `enter` → `wait 1` → `screenshot` → read results.

**Handle a dialog:** `screenshot` → read the button labels → `left_click` the intended button's center → `screenshot` → confirm the dialog closed and the expected state followed.

**Log in, only when the brief supplies credentials:** `screenshot` → click the user field → `type` user → click the password field → `type` password → `key` `enter` → `screenshot` → confirm. Never echo the password into the report.

**Capture evidence of a UI state:** navigate to the state → `screenshot` → describe in the report exactly what the screenshot shows.

## 7. When you cannot see the image

On a provider whose format cannot carry image tool results, `screenshot` is still taken and saved, but you receive a text notice in place of the image. Then:

1. **Stop driving the GUI.** Without the pixels you cannot pick a click coordinate, and clicks would still be *sent* — you would be acting blind, with no way to see what landed. That is not verification, so it is not allowed.
2. **Switch to the command-line path.** If the page has an API, a feed, or a static HTML form, get the facts with `curl` and do the step without the GUI.
3. **Or report that you cannot see.** Say plainly that the task needs a GUI and your provider cannot deliver screenshots to you. The capture *is* on disk (the `Image saved to:` line names it); the user can look at it.
4. **Do not work around it with `screen`.** `screen` returns a coarse text rendering — it can tell you that a window exists, but its coordinates are an approximation, not the pixels a click needs. Use it only to tell a human what is roughly on screen ("the app is showing an error dialog"); never click from it.

## 8. Cleanup — your own screens only

- Close what you opened: `close_app` for the app, `kill` for the screen. Screens are also killed at process exit, so a short-lived run need not kill them explicitly.
- **Kill only screens you spawned.** Never `kill` or `close_app` on a screen id you did not create — another run, or the user's own session, may own it. When in doubt, `list` and leave alone anything you did not spawn.
- A wedged app (`The app did not exit within the timeout`) → `kill` the screen instead of retrying `close_app`.
- Do not leave a browser holding a logged-in session open longer than the task needs.

## 9. Reporting

State what you did and what you saw, not what you infer:

```
- Launched firefox on screen "browser" (1280x720), opened https://example.com.
- Screenshot shows the heading "Example Domain" and one link, "More information".
- Clicked the link at (640, 318); the following screenshot shows the IANA page.
- Not verified: the screenshot was received as text art only (provider carries no images); exact page text was not read.
```

A screenshot you took but did not look at is not evidence.
