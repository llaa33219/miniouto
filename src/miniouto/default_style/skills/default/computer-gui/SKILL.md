---
name: computer-gui
description: Read this BEFORE your first `Computer` action of a run — any launch, screenshot, click, type or browser opening on a virtual screen — and again whenever you are considering a GUI for a job a command might already do (fetch a page, read or convert a file, drive git, call an API): decide CLI-first here first. Covers whether a GUI is justified at all, the screenshot → act → screenshot loop and its coordinate rules, multiple screens, browser isolation with a throwaway profile, screenshots that come back empty, and cleanup.
---

# Computer — driving a GUI

`Computer` drives real GUI applications inside virtual headless displays. It is
the **last** resort for automation, not the first.

## 1. Is a GUI justified?

**Prefer the CLI.** If a command can do it — `curl` for an HTTP endpoint, `grep`
for a file, `python` for a computation, `git` for version control, `jq` for
JSON — do that. Never drive a GUI to do something Bash can do faster and more
reliably.

The Computer tool is for what genuinely has no command line:

| Situation | Example |
|---|---|
| A native dialog | A file picker, a "Save changes?" prompt, an installer wizard |
| A canvas or a drawing surface | An image editor, a diagram tool, a map |
| A drag gesture, a hover, a right-click menu | Anything whose state exists only on screen |
| A page that stays empty without JavaScript | A client-rendered app, a search engine that blocks `curl` |
| Visual verification | Confirming that the window you changed actually renders |

Before you start, name in one line which of these applies. If none does, use Bash.

**Who has it.** A delegated run has the same tool list as you, Computer included —
so you may hand a GUI step to a subagent, but each run then drives its own
screens. The tool is registered only on Linux x86_64 (glibc
≥ 2.28) and can be switched off with `MINIOUTO_COMPUTER=0`. If it is not in
your tool list, use the CLI path or say plainly that it is unavailable — never
silently pretend.

## 2. This tool needs eyes

`screenshot` hands you pixels, and pixels are the only thing that makes a GUI
drivable — click coordinates are read off the image. If your provider cannot
receive image tool results, `screenshot` comes back without an image and the
Computer tool is unusable for you. **Give up on it**: use the command-line
path, or say plainly that the task needs a GUI and your provider cannot see one.

`screen` is **not** a substitute. It renders the display as coarse Unicode art
— at the default 100 columns a cell of a 1280×720 screen stands for about 6×6 screen
pixels, and the result header states the exact cell size (`Each cell is NxM screen
pixels.`). It carries no clickable coordinates and no readable UI text. Never try to drive a GUI from it.

## 3. The loop

One cycle is: **see → act → see again.**

1. `screenshot` — establish what is on screen *now*.
2. Read the target's coordinates off **that** screenshot.
3. Act — one action.
4. `screenshot` again — confirm the result before the next action.

**Always take a screenshot before clicking anything.** Coordinates come from the
latest screenshot, never from an earlier one, from memory, or from a guess about
where a button "usually" is. After anything that changes the screen — a click, a
key, a scroll, a resize, a `wait` — take a new screenshot instead of assuming the
result. Clicking on a stale image is how you click the wrong thing, and then keep
clicking.

**Coordinates.** `[x, y]` in screen pixels; `(0, 0)` is the top-left corner; x
grows rightward, y downward. Positions are clamped to the screen. Aim at a
control's center, not its edge.

**Timing.** GUI apps take a moment to map their window — `wait` 1–2 seconds after
`launch` before the first screenshot (a browser needs 4–5 s to show a page).
After an action that loads or computes, `wait` then screenshot. `duration` is
capped at 30 s; for a longer wait, chain several `wait` calls and screenshot
between them.

## 4. Actions

| Action | Fields | What it returns |
|---|---|---|
| `spawn` | `text` = label (optional), `coordinate` = `[w, h]` (optional) | `Screen 'label' up (WxH). …` |
| `launch` | `text` = command line | `Launched 'firefox' (pid N) on screen 'label'. …` |
| `screenshot` | — | the image, and the path of the saved capture |
| `left_click` / `right_click` / `middle_click` | `coordinate` (omit to click at the pointer) | `Clicked left at (x, y).` |
| `double_click` | `coordinate` | — |
| `left_click_drag` | `coordinate` = start, `end_coordinate` = end | — |
| `mouse_move` | `coordinate` | moves the pointer |
| `scroll` | `scroll_direction` = `up`/`down`/`left`/`right`, `scroll_amount` = wheel detents (default 3), `coordinate` (optional) | `Scrolled down by 3 detents.` |
| `type` | `text`, typed literally (`\n` = Enter) | — |
| `key` | `text`, xdotool style: `"enter"`, `"tab"`, `"f5"`, `"ctrl+l"`, `"alt+f4"` | `Pressed escape.` |
| `wait` | `duration` in seconds (default 1, max 30) | `Waited 4 s.` |
| `resize` | `coordinate` = `[w, h]` | `Screen 'label' is now WxH.` |
| `screen_info` | — | size, headless flag, app pid, and env vars for attaching more apps from Bash |
| `list` | — | every screen, or `No screens. Use action=spawn to create one.` |
| `close_app` | — | closes the app on the screen |
| `kill` | `screen` = id | tears down the screen **and** its app |

Notes that prevent real mistakes:

- **Scroll targets whatever is under the pointer.** It moves the pointer to
  `coordinate` first, then scrolls there. Over a nested panel (a sidebar, an
  embedded answer box) the wheel is swallowed and the page does not move — the
  action still reports `Scrolled down by 3 detents.` Put the pointer over the
  main body, then scroll.
- **Confirm a scroll actually scrolled.** Compare the new screenshot with the
  previous one; the success message is not proof.
- **To type into a field, click it first**, then screenshot to confirm the focus
  (a caret, a highlight), then `type`.
- **Navigate by URL**, not by clicking through home pages: `key "ctrl+l"`,
  `type` the URL, `key "enter"`.
- **`launch` text is one command line.** Quote an argument that contains spaces.
- **A new screen is 1280×720 by default.** When a layout is cramped or a panel
  is cut off, `resize` to `[1440, 900]` or `[1920, 1080]`, then screenshot.

## 5. Several screens

**One screen = one app.** A screen is a virtual display running a single app.
`launch` on a screen that already has one replaces its focus.

- With exactly one screen up, you may omit `screen`.
- With several, **pass `screen="<id>"` on every action that targets one** —
  omitting it is an error once more than one exists.
- `list` shows every screen with its size and app pid. Run it when you have lost
  track.
- `spawn` with a label you can read later (`text="browser"`).

```
spawn      text="browser"                 → Screen 'browser' up (1280x720).
launch     screen="browser" text="firefox --no-remote --profile /tmp/browser-profile https://example.com"
wait       screen="browser" duration=5
screenshot screen="browser"
…
kill       screen="browser"               → Screen 'browser' killed.
```

`list` afterwards must show no screen of yours. A label can be reused once its
screen is killed.

## 6. Browsers — your own profile, your own screen, cleaned up afterwards

An automated browser must never touch the user's own browser session. Pointing
one at the user's real profile corrupts its session, cookies, and history.

1. `spawn` a screen with a label.
2. **Create the throwaway profile directory first.** Firefox refuses to start on
   a profile path that does not exist — it shows "Your Firefox profile cannot be
   loaded. It may be missing or inaccessible." and a blank window:

   ```bash
   mkdir -p /tmp/<task>-profile
   ```

3. `launch` against that directory:
   - Firefox: `firefox --no-remote --profile /tmp/<task>-profile 'https://…'`
   - Chromium: `chromium --user-data-dir=/tmp/<task>-profile 'https://…'`
   - Chrome: `google-chrome --user-data-dir=/tmp/<task>-profile 'https://…'`
4. Treat the profile as disposable — it holds nothing of the user's.

**Expect overlays, and clear them before reading.** A fresh profile has never
seen the site, so the first screenshot is usually covered: a translation banner
(a "Translate page?" popup over the content), a privacy/usage notice along the
bottom, a cookie dialog. They swallow clicks meant for the page. Dismiss each
one (`Escape`, or its cancel/close button — read the label, do not click the
primary button blindly), screenshot, and repeat until the page is clear.

The banners come back: **after every navigation, check the new screenshot for
overlays again** before acting on the page.

**The UI locale follows the host locale**, not the page — menus and buttons can
appear in the system language. Read the label from the screenshot; do not
assume a button says "Cancel".

Opening a search page in this browser is the legitimate way past a bot
challenge that `curl` cannot pass. See the `web-research` skill for which
engines need it.

## 7. Reading a desktop — the first screenshot

The first screenshot tells you what you are driving. Identify:

- **The window.** Its title bar, and whether it is maximized. A window smaller
  than the screen has a frame; coordinates inside the frame only.
- **The focused control.** A caret in a text field, a highlighted row, a dotted
  outline on a button.
- **Dialogs and overlays.** A consent prompt, a first-run wizard, an update
  notice. Dismiss these before anything else (§6).
- **Scale.** HiDPI settings can double logical coordinates. If a click lands
  visibly off its target, compare where the pointer appears in the next
  screenshot with where you aimed, and compensate.

Then work in the loop: one action, one screenshot. Scroll a little at a time
(`scroll_amount` 3–5) — a long scroll loses your place.

## 8. Cleanup — only what is yours

`kill` tears down a screen and its app. Kill the screens **you** spawned, once
you are done with them.

**Never kill a screen you did not spawn** — it may be a session the user is
driving, and killing it destroys work in progress. When in doubt, `list` first
and kill only the ids you created. Screens are torn down automatically when the
process exits, so a forgotten screen does not outlive the run — but do not rely
on that.

A profile you created under `/tmp` is removed by its explicit path:

```bash
rm -r /tmp/<task>-profile
```

Do not use a wildcard. If the directory is not yours or you are not sure, leave
it and name it in the report.

## 9. Procedure

1. Name the reason a GUI is needed against §1. Otherwise use Bash.
2. Confirm the Computer tool is in your tool list and that you can receive image
   results (§2).
3. `spawn` a labeled screen. For a browser: `mkdir -p` the throwaway profile,
   then `launch` (§6).
4. `wait` 1–2 s (4–5 s for a browser); `screenshot`.
5. Dismiss every overlay; screenshot until the page is clear.
6. Loop: read coordinates off the latest screenshot → one action → `screenshot`.
   Confirm focus before typing; scroll over the main body, in small steps.
7. Verify the outcome visually — the dialog closed, the page shows the expected
   content, the changed UI renders.
8. `kill` the screens you spawned (§8); `list` to confirm; remove your
   throwaway profile by its explicit path. Report what you did on screen and
   what you saw.
