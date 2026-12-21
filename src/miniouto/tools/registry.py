"""Register the bash/media/computer tools as coreouto tools."""

from __future__ import annotations

import coreouto as co

from .ascii_art import GLYPH_MIX
from .bash import bash
from .computer import (
    ART_DEFAULT_CHARS,
    ComputerAction,
    GlyphStyle,
    Screenshot,
    ScrollDirection,
    computer,
    computer_supported,
)
from .continue_session import DESCRIPTION as CONTINUE_SESSION_DESCRIPTION
from .continue_session import continue_session
from .media import load_audio, load_image, load_video


def register_all(api_format: str | None = None) -> None:
    """Register Bash, Image, Video, Audio, Computer as coreouto tools.

    Idempotent: if a name is already registered, leave it alone. Computer
    is registered whenever `computer_supported()` (platform gate) with ONE
    handler; screenshot availability is decided AT CALL TIME from
    `_SCREENSHOTS_SUPPORTED`, which this function refreshes on every
    invocation (build_runtime runs per turn — including after a mid-session
    provider switch in the long-lived TUI): on openai (Chat Completions),
    which cannot carry multimodal tool results, `screenshot` still captures
    and names its saved PNG/.art siblings (the TUI renders the screen from
    those lines) but returns the text caption plus an explanatory notice
    INSTEAD of the image block; every other action is a text result and
    works unchanged; anthropic / openai-response / google return the image
    as always.
    """
    global _SCREENSHOTS_SUPPORTED
    _SCREENSHOTS_SUPPORTED = api_format != "openai"

    _register_if_missing("Bash", _bash_handler, _bash_schema(), _bash_description())
    _register_if_missing("Image", _image_handler, _image_schema(), _image_description())
    _register_if_missing("Video", _video_handler, _video_schema(), _video_description())
    _register_if_missing("Audio", _audio_handler, _audio_schema(), _audio_description())
    _register_if_missing(
        "continue_session",
        continue_session,
        _continue_session_schema(),
        CONTINUE_SESSION_DESCRIPTION,
    )
    if computer_supported():
        # parallelizable=False: the virtual screen is one shared, order-
        # sensitive resource — it must never run concurrently with another
        # tool call.
        _register_if_missing(
            "Computer",
            _computer_handler,
            _computer_schema(),
            _computer_description(),
            parallelizable=False,
        )


def _register_if_missing(
    name: str, handler, schema: dict, description: str, *, parallelizable: bool = True
) -> None:
    if co.get_tool(name) is not None:
        return
    co.register_tool(name, description=description, parallelizable=parallelizable)(handler)


async def _bash_handler(command: str, cwd: str | None = None) -> str:
    return await bash(command, cwd=cwd)


# The Image/Video/Audio handlers below return list[co.ContentBlock] (a TextBlock
# caption + the binary block), NOT a plain str. coreouto forwards multimodal
# tool results to the provider so the model actually perceives the media.
# Do NOT "simplify" them to return str — that would discard the payload.
# Contract: coreouto/docs/tools.md, "Multimodal tool results".


def _image_handler(file_path: str) -> list:
    media = load_image(file_path)
    return [
        co.TextBlock(
            text=(
                f"Image at {media.path} ({len(media.data)} bytes, "
                f"{media.mime_type})."
            )
        ),
        co.ImageBlock(data=media.data, mime_type=media.mime_type),
    ]


def _video_handler(file_path: str) -> list:
    media = load_video(file_path)
    return [
        co.TextBlock(
            text=(
                f"Video at {media.path} ({len(media.data)} bytes, "
                f"{media.mime_type})."
            )
        ),
        co.VideoBlock(data=media.data, mime_type=media.mime_type),
    ]


def _audio_handler(file_path: str) -> list:
    media = load_audio(file_path)
    return [
        co.TextBlock(
            text=(
                f"Audio at {media.path} ({len(media.data)} bytes, "
                f"{media.mime_type})."
            )
        ),
        co.AudioBlock(data=media.data, mime_type=media.mime_type),
    ]


def _continue_session_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "summary_dir": {
                "type": "string",
                "description": "Folder holding the summary documents (*.md) to continue from.",
            },
        },
        "required": ["summary_dir"],
    }


def _bash_description() -> str:
    return (
        "Run a shell command. Captures stdout and stderr; exits with the "
            "command's exit code. stdin is /dev/null, so commands that "
            "prompt for input fail fast — pass input via flags or files "
            "instead. Hard 1-hour timeout — a command that exceeds it is "
            "killed (with its whole process group) and returns an error. "
            "To run something in the background, ALWAYS redirect its "
            "output (nohup … > /tmp/out.log 2>&1 &) and have the job notify you "
            "when it finishes instead of polling: end its command with "
            "`miniouto message insert --session <session> --kind alarm "
            "--source <label> \"<what finished, where the output is>\"`. A "
            "background process that keeps stdout/stderr open is killed a few "
            "seconds after the shell exits. "
        "Output >30KB is truncated with a note. Default cwd is the "
        "directory miniouto was invoked from. This is the ONLY "
        "file-manipulation tool: read "
        "with `cat`/`grep`/`find`, create with `cat > file <<'EOF'` or "
        "`tee`, edit with `sed -i` or a short Python snippet, delete with "
        "`rm`. Also use it for `git`, `pytest`, package managers, etc."
    )


def _bash_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Shell command to execute."},
            "cwd": {
                "type": "string",
                "description": "Override working directory (default: process cwd).",
            },
        },
        "required": ["command"],
    }


def _image_description() -> str:
    return (
        "View an image file and return it to the model so it can actually be "
        "seen. Supports PNG, JPEG, GIF, WebP. Capped at 20 MB. Pass an "
        "absolute path, or a path relative to the directory miniouto was "
        "invoked from. The file's raw bytes are uploaded to the provider as "
        "an image content block — the model receives the pixels, not a text "
        "description. For unsupported formats or oversized files, convert "
        "first with Bash (e.g. ImageMagick `convert`, Pillow)."
    )


def _image_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path of the image file to view.",
            },
        },
        "required": ["file_path"],
    }


def _video_description() -> str:
    return (
        "View a video file and return it to the model so it can actually be "
        "perceived. Supports MP4, MOV, WebM. Capped at 50 MB. Pass an "
        "absolute path, or a path relative to the directory miniouto was "
        "invoked from. The file's raw bytes are uploaded to the provider as "
        "a video content block. For unsupported formats or oversized files, "
        "downsample first with Bash (e.g. ffmpeg)."
    )


def _video_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path of the video file to view.",
            },
        },
        "required": ["file_path"],
    }


def _audio_description() -> str:
    return (
        "View an audio file and return it to the model so it can actually be "
        "heard. Supports WAV, MP3. Capped at 25 MB. Pass an absolute path, "
        "or a path relative to the directory miniouto was invoked from. The "
        "file's raw bytes are uploaded to the provider as an audio content "
        "block. For unsupported formats or oversized files, downsample "
        "first with Bash (e.g. sox, ffmpeg)."
    )


def _audio_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path of the audio file to view.",
            },
        },
        "required": ["file_path"],
    }


# Refreshed by register_all() on every build_runtime (per turn). Kept as a
# module flag so the one registered Computer handler can react to mid-session
# provider switches without depending on re-registration timing.
_SCREENSHOTS_SUPPORTED = True


_SCREENSHOT_UNSUPPORTED = (
    "Screenshot TAKEN and SAVED — but the model cannot receive it: the "
    "CURRENT provider uses the openai chat-completions format, which "
    "cannot carry image tool results. The capture IS on disk (the "
    "`Image saved to:` / `Saved to:` lines above name it) and the USER's "
    "terminal displays it from those lines — only the MODEL cannot see "
    "the pixels on this provider. GUI control actions — launch / click / "
    "type / scroll — still work exactly as before; seeing screenshots "
    "needs a provider whose api_format carries image tool results "
    "(anthropic, openai-response, or google). This is a property of the "
    "CURRENT provider only — if the provider has been switched since, "
    "call screenshot again and the image will come through.\n"
    "Do NOT switch to the `screen` action to work around this: `screen` "
    "returns a COARSE TEXT RENDERING of the screen (Unicode block art), "
    "not an image. It can show that a window exists and roughly what it "
    "contains, but it cannot be read as a picture — fine text is "
    "unreadable, and its coordinates are an approximation, not the exact "
    "pixels a click needs. Use it only if you must know WHAT is on screen "
    "and no image can be delivered; otherwise tell the user that the "
    "provider cannot deliver screenshots to you."
)


def _computer_handler(
    # Literals are safe again since coreouto >= 0.11.3 (its schema
    # generator now emits {"type": "string", "enum": [...]} for str-based
    # Literals — 0.11.2 and earlier omitted the type, which strict
    # validators such as moonshot's flavored JSON schema rejected with a
    # 400). Hence the >=0.11.3 floor in pyproject. Values are still
    # validated at runtime by computer(): an unknown action or scroll
    # direction raises ComputerUseError.
    action: ComputerAction,
    coordinate: list[int] | None = None,
    end_coordinate: list[int] | None = None,
    text: str | None = None,
    scroll_direction: ScrollDirection | None = None,
    scroll_amount: int = 3,
    duration: float = 1.0,
    screen: str | None = None,
    chars: int = ART_DEFAULT_CHARS,
    color: bool = True,
    glyph: GlyphStyle = GLYPH_MIX,
) -> str | list:
    result = computer(
        action,
        coordinate=coordinate,
        end_coordinate=end_coordinate,
        text=text,
        scroll_direction=scroll_direction,
        scroll_amount=scroll_amount,
        duration=duration,
        screen=screen,
        chars=chars,
        color=color,
        glyph=glyph,
    )
    if isinstance(result, Screenshot):
        # Same multimodal contract as the media handlers above: the model
        # must receive the pixels, not a description of them. `action="screen"`
        # never lands here — it returns a plain `str` (path + art preview), so
        # it bypasses this gate entirely and stays usable where screenshots do not.
        # A screenshot also wrote a `.art` sibling of its capture (best effort); the
        # `Saved to:` line shape `screen` uses is the hook the TUI renders from.
        png = f"\nImage saved to: {result.png_path}" if result.png_path else ""
        # The `.art` line stays LAST: it is the older, documented hook the
        # TUI keys on, and an art line after the png line keeps the pair
        # readable top-down (raw image first, then the text render).
        saved = f"\nSaved to: {result.art_path}" if result.art_path else ""
        caption = (
            f"Screenshot of the virtual display "
            f"({result.width}x{result.height} pixels). "
            "Click coordinates for the next action refer to this "
            "image; (0, 0) is the top-left corner."
            f"{png}{saved}"
        )
        # The capture ALWAYS happens and its PNG/.art siblings are ALWAYS
        # named: the TUI renders the screen from those two lines, so the user
        # sees the capture on every provider. The gate decides only whether
        # the MODEL receives the pixels — openai (Chat Completions) cannot
        # carry an ImageBlock, so there the result is the caption plus a
        # notice, and no image block (decided at call time: invariant 15).
        if not _SCREENSHOTS_SUPPORTED:
            return [co.TextBlock(text=f"{caption}\n{_SCREENSHOT_UNSUPPORTED}")]
        return [
            co.TextBlock(text=caption),
            co.ImageBlock(data=result.data, mime_type=result.mime_type),
        ]
    return result


def _computer_description() -> str:
    return (
        "Operate GUI applications inside virtual headless displays "
        "(screens). One screen runs ONE app; screens are spawned lazily "
        "(default 1280x720) and shared across calls. "
        "Core loop: `launch` an app, then repeat screenshot -> act -> "
        "screenshot. On providers whose format cannot carry image tool "
        "results, `screenshot` is still taken and saved, but you receive a "
        "text notice in place of the image (the user still sees it); all "
        "other actions are unaffected. ALWAYS take a screenshot before clicking anything — "
        "click coordinates come from the latest screenshot; (0, 0) is the "
        "top-left corner, units are screen pixels, positions are clamped "
        "to the screen. After any action that changes the screen, "
        "screenshot again rather than assuming the result. "
        "Multiple apps: spawn an extra screen per app (action=spawn, "
        "text=optional label used as its id, coordinate=optional "
        "[width, height]) and pass screen=\"<id>\" on every action "
        "targeting it. With exactly one screen up you may omit screen; "
        "with several, omitting it is an error. "
        "Actions and their fields: "
        "screenshot: capture the screen; you receive the image itself. "
        "screen: render the CURRENT screen as Unicode sub-cell art, written "
        "to a `.art` file; you get the file path plus a short text preview of "
        "it. This is a TEXT RENDERING of the screen, NOT a picture: it shows "
        "roughly what is on screen (a window exists, a button is highlighted) "
        "but fine text is unreadable, and its cells are an APPROXIMATION of "
        "screen pixels, not the exact coordinates a click needs. Use it only "
        "when you cannot receive images at all and must still know WHAT is on "
        "screen; prefer `screenshot` whenever the provider can deliver images. "
        "`chars` sets the art width in "
        "terminal cells (default 100, clamped 16..200; larger = finer detail "
        "and a taller file), `color=false` drops the colour escapes for a "
        "plain luminance ramp, `glyph` picks the sub-cell glyph family: "
        "\"mix\" (default) uses solid block octants for crisp colour "
        "regions and braille dots where colours blend, \"braille\" forces "
        "dots everywhere (for fonts with no block-octant coverage), "
        "\"octant\" forces blocks. `cat` the file for the full art. Click "
        "coordinates still come from `screenshot` — art carries no clickable "
        "coordinates. "
        "launch: start a GUI app (text = command line, e.g. \"firefox\" "
        "or \"code --new-window\"). One app per screen — close_app "
        "before launching another on the same screen, or spawn a new "
        "screen. Apps take a moment to appear: wait, then screenshot. "
        "close_app: terminate the launched app. "
        "mouse_move: move the pointer to coordinate [x, y]. "
        "left_click / right_click / middle_click / double_click: click at "
        "coordinate, or at the current pointer position when coordinate "
        "is omitted. "
        "left_click_drag: drag from coordinate to end_coordinate. "
        "scroll: scroll_direction up/down/left/right, scroll_amount wheel "
        "detents (default 3); coordinate moves the pointer first because "
        "scroll goes to whatever is under the pointer. "
        "type: type text literally (US layout; shift symbols handled; "
        "\"\\n\" = Enter). "
        "key: press a key or combo, xdotool style in text: \"enter\", "
        "\"tab\", \"f5\", \"ctrl+s\", \"alt+f4\", \"ctrl+shift+t\". "
        "wait: pause duration seconds (default 1, max 30) to let the app "
        "react. "
        "resize: resize the screen to coordinate [width, height] "
        "(16..16384); the app window is reconfigured. "
        "screen_info: the screen's size, display name, running app pid, "
        "and the env vars for attaching extra apps from Bash. "
        "spawn: create another screen (text = optional label, "
        "coordinate = optional [width, height]). "
        "kill: tear down a screen and its app (screen = id). "
        "list: show every screen with its size, app pid, and attach env "
        "vars. "
        "Requires a vision-capable model for `screenshot` (it returns the "
        "pixels); the `screen` action is the text-only fallback."
    )


def _computer_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "action": {
                "enum": [
                    "screenshot",
                    "screen",
                    "launch",
                    "close_app",
                    "mouse_move",
                    "left_click",
                    "right_click",
                    "middle_click",
                    "double_click",
                    "left_click_drag",
                    "scroll",
                    "type",
                    "key",
                    "wait",
                    "resize",
                    "screen_info",
                    "spawn",
                    "kill",
                    "list",
                ],
            },
            "coordinate": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "[x, y] screen pixels; (0, 0) is top-left.",
            },
            "end_coordinate": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Drag destination [x, y].",
            },
            "text": {"type": "string"},
            "scroll_direction": {"enum": ["up", "down", "left", "right"]},
            "scroll_amount": {"type": "integer"},
            "duration": {"type": "number"},
            "chars": {
                "type": "integer",
                "description": "screen action: art width in terminal cells (16..200, default 100).",
            },
            "color": {
                "type": "boolean",
                "description": "screen action: truecolour sub-cells (default) vs plain ramp.",
            },
            "glyph": {
                "enum": ["mix", "octant", "braille"],
                "description": "screen action: sub-cell glyph family — mix (default) uses "
                "block octants for crisp regions and braille dots for blends; "
                "braille is for fonts with no Unicode-16 octant coverage.",
            },
            "screen": {
                "type": "string",
                "description": "Target screen id (from spawn/list).",
            },
        },
        "required": ["action"],
    }

