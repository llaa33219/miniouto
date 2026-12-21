---
name: computer-gui
description: Read this BEFORE the first `Computer` action of a run — launching, screenshotting, or clicking anything on a virtual screen — and again whenever you are considering a GUI for a job a command might already do (fetch a page, read or convert a file, drive git, call an API): decide CLI-first here first. Also read it when a screenshot comes back empty, a screen dies, or you need to drive a browser. Covers when a GUI is justified at all, the screenshot → act → screenshot loop, coordinates, multiple screens, browser isolation with a throwaway profile, reading common desktop UIs, what to do without vision, and cleanup.
---

# Computer — driving a GUI

The rule — a GUI is the last resort, the CLI comes first, the tool needs eyes, and you kill only what you spawned — is in the style body. This skill is the how: when a GUI is justified, the loop, the actions, several screens, browser isolation, reading a desktop, and cleanup.

## 1. Is a GUI justified?

**Prefer the CLI.** If a command can do it — `curl` for an HTTP endpoint, `grep` for a file, `python` for a computation, `git` for version control, `jq` for JSON — do that. Never drive a GUI to do something Bash can do faster and more reliably.

The Computer tool is for what genuinely has no command line:

| Situation | Example |
|---|---|
| A native dialog | A file picker, a "Save changes?" prompt, an installer wizard |
| A canvas or a drawing surface | An image editor, a diagram tool, a map |
| A drag gesture, a hover, a right-click menu | Anything whose state exists only on screen |
| A page that stays empty without JavaScript | A client-rendered app, a site behind a bot challenge that a real browser passes |
| Visual verification | Confirming that the TUI/window you changed actually renders |

Before you start, state in one line which of these applies. If none does, use Bash.

**Availability.** The tool is registered only on Linux x86_64 (glibc ≥ 2.28) and can be switched off with `MINIOUTO_COMPUTER=0`. If it is not in your tool list, it is unavailable: use the CLI path or say plainly that it is unavailable — never silently pretend.

## 2. This tool needs eyes

`screenshot` hands you pixels, and pixels are the only thing that makes a GUI drivable — click coordinates are read off the image. If your provider cannot receive image tool results, `screenshot` comes back without an image and the Computer tool is unusable for you. **Give up on it**: use the command-line path, or say plainly that the task needs a GUI and your provider cannot see one.

`screen` is **not** a substitute. It dumps the screen as Unicode art for a terminal or a human to read, with no clickable coordinates and no readable UI text. Never try to drive a GUI from it.

## 3. The loop

One cycle is: **see → act → see again.**

1. `screenshot` — establish what is on screen *now*.
2. Read the target's coordinates off **that** screenshot.
3. Act — one action.
4. `screenshot` again — confirm the result before the next action.

**Always take a screenshot before clicking anything.** Coordinates come from the latest screenshot, never from an earlier one, from memory, or from a guess about where a button "usually" is. After anything that changes the screen — a click, a key, a scroll, a resize, a `wait` — take a new screenshot instead of assuming the result. Clicking on a stale image is how you click the wrong thing, and then keep clicking.

**Coordinates.** `[x, y]` in screen pixels; `(0, 0)` is the top-left corner; x grows rightward, y downward. A control's center is the safest target, not its edge.

**Timing.** GUI apps take a moment to map a window — `wait` 1–2 seconds after `launch` before the first screenshot. After an action that loads or computes, `wait` then screenshot. `duration` is capped at 30 s; for longer waits, chain several `wait` calls and screenshot between them.

**User cancellation.** The user can press `esc` twice in the TUI to cancel an in-flight action. If an action fails with `Action cancelled by user (esc esc).`, the user stopped it — stop driving the GUI and ask nothing; report what you were doing.

## 4. Actions

| Action | Fields | Returns |
|---|---|---|
| `spawn` | `text` = label (optional), `coordinate` = `[w, h]` (optional) | `Screen 'label' up (WxH). …` |
| `launch` | `text` = command line | `Launched 'firefox' (pid N) on screen 'label'. …` |
| `screenshot` | — | the image, plus `png_path` / `art_path` of the saved capture |
| `left_click` / `right_click` / `middle_click` | `coordinate` = `[x, y]` (omit to click at the current pointer) | `Clicked left at (x, y).` |
| `double_click` | `coordinate` | `Double-clicked at (x, y).` |
| `left_click_drag` | `coordinate` = start, `end_coordinate` = end | `Dragged from (x1, y1) to (x2, y2).` |
| `mouse_move` | `coordinate` | `Pointer at (x, y).` |
| `scroll` | `scroll_direction` = `up`/`down`/`left`/`right`, `scroll_amount` = wheel detents (default 3), `coordinate` = where to scroll (optional) | `Scrolled down by 3 detents.` |
| `type` | `text` — typed literally | `Typed N characters.` |
| `key` | `text` = xdotool-style key or combo: `"enter"`, `"tab"`, `"f5"`, `"ctrl+s"`, `"alt+f4"` | `Pressed ctrl+s.` |
| `wait` | `duration` = seconds (default 1, max 30) | `Waited 2 s.` |
| `resize` | `coordinate` = `[w, h]` (16–16384) | `Screen 'label' is now WxH.` |
| `screen_info` | — | size, headless flag, app pid, and the env vars for attaching more apps from Bash |
| `list` | — | every screen with its size and app pid |
| `close_app` | — | closes the app on the screen |
| `kill` | `screen` = id | tears down the screen **and** its app |

Notes that prevent common mistakes:

- **Scroll targets the pointer.** `scroll` goes to whatever is under the pointer. Pass `coordinate` to move first, or `mouse_move` to the pane, then scroll.
- **`type` cannot type a `+`** as a key; `key` splits on `+`. Use `type` for literal text.
- **To type into a field, click it first**, screenshot to confirm the focus (a caret, a highlight), then `type`.
- **A new screen is 1280×720 by default.** Many sites and apps lay out differently at that size. `resize` to `[1440, 900]` or `[1920, 1080]` when a layout is cramped, then screenshot.
- **`text` for `launch` is split as a shell command line** (`shlex`). Quote arguments that contain spaces.

## 5. Several screens

**One screen = one app.** A screen is a virtual display running a single app. `launch` an app on a screen that already has one and you replace its focus.

- With exactly one screen up, you may omit `screen`.
- With several, **pass `screen="<id>"` on every action that targets one** — omitting it is an error once more than one exists.
- `list` shows every screen: its id, size, and app pid. Run it when you have lost track.
- `spawn` with a label you can read later (`text="browser"`, `text="editor"`). A label that already exists is rejected — pick another.

Typical multi-screen run:

```
spawn    text="browser"            → Screen 'browser' up (1280x720).
launch   screen="browser" text="firefox --no-remote --profile /tmp/task-profile"
wait     screen="browser" duration=2
screenshot screen="browser"
…
kill     screen="browser"
```

A screen that died is reported as `died and was removed from the registry. spawn it again, then re-issue the action.` Re-spawn and start the loop over; a dead screen's last screenshot is stale.

## 6. Browsers — your own profile, your own screen, cleaned up afterwards

An automated browser must never touch the user's own browser session. Pointing one at the user's real profile corrupts their session, cookies, and history.

1. `spawn` a screen with a label.
2. `launch` the browser against a **throwaway profile directory you create for the task — before the launch**. Firefox refuses to start on a profile path that does not exist ("Your Firefox profile cannot be loaded. It may be missing or inaccessible." and a blank window) and never creates the directory itself (measured on Firefox 161); an empty one is enough, it is populated on first start:

   ```bash
   mkdir -p /tmp/<task>-profile
   ```

   - Firefox: `firefox --no-remote --profile /tmp/<task>-profile 'https://…'` — the same flags in every bundle
   - Chromium: `chromium --user-data-dir=/tmp/<task>-profile` (creates the directory itself)
   - Chrome: `google-chrome --user-data-dir=/tmp/<task>-profile`
3. Treat that profile as disposable. It holds nothing of the user's.
4. Prefer navigating by URL: click the address bar (`ctrl+l`), `type` the URL, `key "enter"`. Navigating by clicking through homepages is slow and brittle.
5. When done: `kill` the screen. Delete the profile directory only by its explicit path if you created it outside `/tmp`.

A throwaway profile is also the legitimate way past a bot challenge that `curl` cannot pass: load the search page in the browser, accept or dismiss the consent dialog, and read the results from the screenshot. See the `web-research` skill.

## 7. Reading a desktop — the first screenshot

The first screenshot tells you what you are driving. Identify:

- **The window.** Its title bar, and whether it is maximized. A window smaller than the screen has a frame; coordinates inside the frame only.
- **The focused control.** A caret in a text field, a highlighted row, a dotted outline on a button.
- **Dialogs and overlays.** A consent prompt, a first-run wizard, an update notice. Dismiss these before anything else — they swallow clicks meant for the page.
- **Scale.** HiDPI settings can double logical coordinates. If a click lands visibly off its target, compare where the pointer appears in the next screenshot with where you aimed, and compensate.

Then work in the loop: one action, one screenshot. Scroll a little at a time (`scroll_amount` 3–5) — a long scroll loses your place.

## 8. Cleanup — only what is yours

`kill` tears down a screen and its app. Kill the screens **you** spawned, once you are done with them.

**Never kill a screen you did not spawn** — it may be a session the user is driving, and killing it destroys work in progress. When in doubt, `list` first and kill only the ids you created. Screens are also torn down automatically when the process exits, so a forgotten screen does not outlive the run.

Before the final report, every screen you spawned is killed and every throwaway profile you created outside `/tmp` is removed by its explicit path.

## 9. Procedure

1. Justify the GUI in one line against §1. Otherwise use Bash.
2. Confirm the Computer tool is in your tool list and that you can receive image results (§2).
3. `spawn` a labeled screen; `launch` the app (a browser gets a throwaway profile — §6).
4. `wait` 1–2 s; `screenshot`.
5. Loop: read coordinates off the latest screenshot → one action → `screenshot`.
6. Dismiss overlays first; confirm focus before typing; scroll in small steps.
7. Verify the outcome visually — the dialog closed, the page shows the expected content, the changed UI renders.
8. `kill` the screens you spawned (§8). Report what you did on screen and what you saw.
