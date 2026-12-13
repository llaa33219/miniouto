"""The slice of ``pyratatui`` miniouto's TUI uses, re-implemented on ``xnano``.

WHY this module exists: every TUI layer was written against ``pyratatui``
(``import pyratatui as pt``). The rendering substrate is moving to ``xnano`` /
``xnano-core``, but the behavioural suite describes the LOGIC of the port, not
the Rust binding — so the cheap, low-risk move is a compat shim: this module
answers to the exact ``pt`` surface our code exercises, and each call site
changes only its import (``import pyratatui as pt`` → ``from . import pt``).

Every semantic below was READ OFF pyratatui 0.3.0 (introspection plus a pty
probe), never assumed:

* **Immutable builders.** ``Style.fg`` / ``.bold()`` / ``.patch`` each return a
  NEW style; the receiver never changes. Rows hold shared style objects across
  frames, so an in-place builder would rewrite history.
* **Copy-returning getters.** ``Line.spans`` and ``Text.lines`` hand out a COPY
  list: a caller pushes onto its own object, never onto the node it read.
* **Widths are CELLS, not characters.** ``Span("한글").width()`` is 4 (via
  ``rich.cells.cell_len``), not 2. pyratatui answers 2 there; the number the
  port needs is the one the terminal paints, and EVERY row layout in this code
  base already measures with ``cell_len`` for exactly that reason.
* **``patch`` = "the other's set fields win" and modifiers UNION.** A base with
  ``dim`` patched by ``bold`` is ``BOLD | DIM`` — exactly how the paint order
  below composes span → line → text styles.
* **``Text.push_str`` does not split.** It appends ONE line holding the string
  verbatim; ``Text.from_string`` is the splitter, and it drops a single trailing
  newline (``"a\\nb\\n"`` is two lines, ``""`` is none).
* **``TextState`` is a self-contained readline editor.** ``xnano_core
  .TextEditor`` cannot serve here: its ``handle_key`` accepts only an
  ``xnano_core.KeyEvent``, and that type cannot be instantiated from Python
  ("cannot create KeyEvent instances"), so the app's duck-typed
  :class:`~.input.Key` could never reach it.
* **A painted style is the span's own over the line's over the text block's**,
  modifiers unioning across the three. ``Paragraph.style`` is the widget style:
  it fills the rest of the rect and is the WEAKEST layer for the text itself.

``Terminal`` has two modes over one painting path. Headless (the default) owns
an offscreen xnano canvas and paints every ``render_widget(Paragraph/Text,
Rect)`` as one styled write per row, which ``output_text()`` /
``output_lines()`` / ``output_ansi()`` / ``.canvas`` then expose for the tests.
``Terminal(real_screen=True)`` — what ``run_tui`` builds — opens that same
canvas on the actual terminal instead, and doubles as the app's input source
(:meth:`Terminal.hook`): xnano owns stdin, so its hooks are what feed the app's
own ``Key``/``Mouse``/``Paste``/``Resize`` handlers. Both modes compose the
identical frame; only the flush and the alt screen differ.
"""

from __future__ import annotations

import contextlib
import enum
import os
import select
import struct
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

import xnano
import xnano.styles as xstyles
from rich.cells import cell_len

__all__ = [
    "Color",
    "Line",
    "Modifier",
    "Paragraph",
    "PromptStatus",
    "Rect",
    "Span",
    "Style",
    "Terminal",
    "Text",
    "TextState",
]


# ─── colors ─────────────────────────────────────────────────────────────────


_NAMED_COLORS: tuple[str, ...] = (
    "black",
    "red",
    "green",
    "yellow",
    "blue",
    "magenta",
    "cyan",
    "gray",
    "dark_gray",
    "light_red",
    "light_green",
    "light_yellow",
    "light_blue",
    "light_magenta",
    "light_cyan",
    "white",
)
"""The names pyratatui's ``Color`` exposes as ``Color.<name>()`` statics."""


@dataclass(frozen=True, repr=False)
class Color:
    """A pyratatui color: RGB, indexed (256-palette), named, or reset.

    Equality is by VALUE, which is what the tests compare
    (``color("#2fc2ff") == pt.Color.rgb(0x2F, 0xC2, 0xFF)``), and ``str()``
    reproduces pyratatui's dump (``Color(Rgb(47, 194, 255))``) because the Rich
    bridges in ``modals`` / ``nodes`` parse that text.
    """

    _kind: str
    """``"rgb"``, ``"indexed"``, ``"named"`` or ``"reset"``."""

    _value: str
    """``#rrggbb`` for RGB, the slot number for indexed, else the name."""

    # ── constructors ────────────────────────────────────────────────────────
    @staticmethod
    def rgb(red: int, green: int, blue: int) -> Color:
        """A truecolor value; an out-of-range channel raises, never wraps."""

        channels = (int(red), int(green), int(blue))
        if any(channel < 0 or channel > 255 for channel in channels):
            raise ValueError(f"rgb channel out of range: {channels}")
        return Color("rgb", "#{:02x}{:02x}{:02x}".format(*channels))

    @staticmethod
    def indexed(index: int) -> Color:
        """A slot in the 256-color palette."""

        slot = int(index)
        if slot < 0 or slot > 255:
            raise ValueError(f"palette index out of range: {slot}")
        return Color("indexed", str(slot))

    @staticmethod
    def reset() -> Color:
        """The terminal's own default foreground/background."""

        return Color("reset", "reset")

    # ── substrate ───────────────────────────────────────────────────────────
    def to_xnano(self) -> str | Any:
        """The value xnano accepts for this color.

        RGB crosses as its ``#rrggbb`` string. An INDEXED color crosses as an
        ``xnano.Color`` object rather than the string ``"indexed(5)"``: xnano
        rejects that string form, while the object is what its writer emits as
        ``38;5;<n>``.
        """

        if self._kind == "indexed":
            return xstyles.Color.indexed(int(self._value))
        return self._value

    # ── pyratatui's dump ────────────────────────────────────────────────────
    def dumped(self) -> str:
        """This color WITHOUT the ``Color(...)`` wrapper (``Rgb(47, 194, 255)``).

        ``Style``'s dump embeds that form (``fg=Some(Rgb(47, 194, 255))``) and
        the Rich bridges in ``modals`` / ``nodes`` read colors back out of it.
        """

        if self._kind == "rgb":
            red, green, blue = (
                int(self._value[1:3], 16),
                int(self._value[3:5], 16),
                int(self._value[5:7], 16),
            )
            return f"Rgb({red}, {green}, {blue})"
        if self._kind == "indexed":
            return f"Indexed({self._value})"
        if self._kind == "reset":
            return "Reset"
        return "".join(part.capitalize() for part in self._value.split("_"))

    def __str__(self) -> str:
        return f"Color({self.dumped()})"

    def __repr__(self) -> str:
        return str(self)


def _named_color_factory(name: str) -> Callable[[], Color]:
    """A zero-argument ``Color.<name>()`` static for the fixed name table."""

    def make() -> Color:
        return Color("named", name)

    return make


for _color_name in _NAMED_COLORS:
    setattr(Color, _color_name, staticmethod(_named_color_factory(_color_name)))
del _color_name


# ─── modifiers ──────────────────────────────────────────────────────────────

_FLAG_TO_TOKEN: dict[str, str] = {
    "bold": "BOLD",
    "dim": "DIM",
    "italic": "ITALIC",
    "underlined": "UNDERLINED",
    "slow_blink": "SLOW_BLINK",
    "reversed": "REVERSED",
    "hidden": "HIDDEN",
    "crossed_out": "CROSSED_OUT",
}
"""Flag name → the token pyratatui prints in ``Style(... mods=BOLD | DIM)``.

The insertion order is pyratatui's own, so a dumped style reads the same. The
consumers that read modifiers out of ``str(style)`` (``nodes.rich_from_pt``,
``modals._to_rich``) depend on the token spelling.
"""

_FLAG_ORDER: tuple[str, ...] = tuple(_FLAG_TO_TOKEN)


@dataclass(frozen=True, repr=False)
class Modifier:
    """A set of text attributes, combinable with ``|`` and ``&``.

    A frozenset of flag names, so ``Modifier.bold() | Modifier.dim()`` equals
    any other construction of that pair, and ``Modifier()`` is the empty set
    (``render.style_from_rich`` always calls ``add_modifier``, even with none).
    """

    flags: frozenset[str] = field(default_factory=frozenset)

    @staticmethod
    def bold() -> Modifier:
        return Modifier(frozenset({"bold"}))

    @staticmethod
    def dim() -> Modifier:
        return Modifier(frozenset({"dim"}))

    @staticmethod
    def italic() -> Modifier:
        return Modifier(frozenset({"italic"}))

    @staticmethod
    def underlined() -> Modifier:
        return Modifier(frozenset({"underlined"}))

    @staticmethod
    def slow_blink() -> Modifier:
        return Modifier(frozenset({"slow_blink"}))

    @staticmethod
    def reversed() -> Modifier:
        return Modifier(frozenset({"reversed"}))

    @staticmethod
    def hidden() -> Modifier:
        return Modifier(frozenset({"hidden"}))

    @staticmethod
    def crossed_out() -> Modifier:
        return Modifier(frozenset({"crossed_out"}))

    def __or__(self, other: Modifier) -> Modifier:
        return Modifier(self.flags | other.flags)

    def __and__(self, other: Modifier) -> Modifier:
        return Modifier(self.flags & other.flags)

    def __str__(self) -> str:
        tokens = [_FLAG_TO_TOKEN[flag] for flag in _FLAG_ORDER if flag in self.flags]
        return "Modifier({})".format(" | ".join(tokens) if tokens else "NONE")

    def __repr__(self) -> str:
        return str(self)


_NO_MODIFIER = Modifier()
"""The empty modifier — shared, because the type is immutable."""


# ─── styles ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, repr=False)
class Style:
    """An immutable style: colors plus modifiers.

    Every builder returns a NEW style (pyratatui semantics) and equality is
    structural: rows compare styles with ``==`` to decide whether a repaint
    changed anything. ``patch`` lays another style on top — its set fields win,
    modifiers union — which is how the painter composes the three style levels.
    """

    foreground: Color | None = None
    background: Color | None = None
    modifiers: Modifier = _NO_MODIFIER

    # ── builders (each returns a NEW style) ─────────────────────────────────
    def fg(self, color: Color) -> Style:
        """A copy painted in ``color``."""

        return Style(color, self.background, self.modifiers)

    def bg(self, color: Color) -> Style:
        """A copy on a ``color`` background."""

        return Style(self.foreground, color, self.modifiers)

    def add_modifier(self, modifier: Modifier) -> Style:
        """A copy carrying ``modifier``'s flags IN ADDITION to its own."""

        return Style(self.foreground, self.background, self.modifiers | modifier)

    def patch(self, other: Style) -> Style:
        """A copy with ``other``'s SET fields on top of this one's."""

        return Style(
            other.foreground if other.foreground is not None else self.foreground,
            other.background if other.background is not None else self.background,
            self.modifiers | other.modifiers,
        )

    def bold(self) -> Style:
        return self.add_modifier(Modifier.bold())

    def dim(self) -> Style:
        return self.add_modifier(Modifier.dim())

    def italic(self) -> Style:
        return self.add_modifier(Modifier.italic())

    def underlined(self) -> Style:
        return self.add_modifier(Modifier.underlined())

    def reversed(self) -> Style:
        return self.add_modifier(Modifier.reversed())

    def crossed_out(self) -> Style:
        return self.add_modifier(Modifier.crossed_out())

    def hidden(self) -> Style:
        return self.add_modifier(Modifier.hidden())

    def slow_blink(self) -> Style:
        return self.add_modifier(Modifier.slow_blink())

    # ── substrate ───────────────────────────────────────────────────────────
    def to_xnano(self) -> xstyles.Style:
        """This style as an ``xnano.styles.Style``.

        ``slow_blink`` maps onto xnano's ``blink``: it has one blink, and it is
        the slow one terminals implement. ``blink`` and ``hidden`` reach the cell
        grid faithfully (as style bits ``0x10`` / ``0x80``), but xnano 2.3.0's
        ANSI encoder emits neither SGR 5 nor SGR 8 — verified by running a
        hand-built style through ``xnano_core.cell_grid_to_ansi``. No miniouto
        row paints either attribute, so the gap is documented, not worked around.
        """

        flags = self.modifiers.flags
        return xstyles.Style(
            foreground=self.foreground.to_xnano() if self.foreground is not None else None,
            background=self.background.to_xnano() if self.background is not None else None,
            bold="bold" in flags,
            dim="dim" in flags,
            italic="italic" in flags,
            underline="underlined" in flags,
            blink="slow_blink" in flags,
            reverse="reversed" in flags,
            hidden="hidden" in flags,
            crossed_out="crossed_out" in flags,
        )

    def __str__(self) -> str:
        """pyratatui's dump, which the Rich bridges parse for colors/mods."""

        tokens = [_FLAG_TO_TOKEN[flag] for flag in _FLAG_ORDER if flag in self.modifiers.flags]
        return "Style(fg={}, bg={}, mods={})".format(
            f"Some({self.foreground.dumped()})" if self.foreground is not None else "None",
            f"Some({self.background.dumped()})" if self.background is not None else "None",
            " | ".join(tokens) if tokens else "NONE",
        )

    def __repr__(self) -> str:
        return str(self)


# ─── text primitives ────────────────────────────────────────────────────────


@dataclass(frozen=True, repr=False)
class Span:
    """One styled run of text. Its width is measured in terminal CELLS."""

    content: str = ""
    style: Style | None = None

    def width(self) -> int:
        """The cells this run occupies (a CJK glyph is two, a tab is zero)."""

        return cell_len(self.content)

    def styled(self, style: Style) -> Span:
        """A copy carrying ``style`` INSTEAD of this span's own (pyratatui)."""

        return Span(self.content, style)

    def __str__(self) -> str:
        return f"Span({self.content!r})"

    def __repr__(self) -> str:
        return str(self)


class Line:
    """One row of styled runs.

    ``.spans`` returns a COPY: the row and node layers read a line's spans and
    push onto their own objects, never onto the node they read.
    """

    __slots__ = ("_spans", "_style")

    def __init__(self, spans: Iterable[Span] | None = None, style: Style | None = None) -> None:
        self._spans: list[Span] = list(spans or [])
        self._style = style

    # ── access ──────────────────────────────────────────────────────────────
    @property
    def spans(self) -> list[Span]:
        """This line's runs, as a copy."""

        return list(self._spans)

    @property
    def style(self) -> Style | None:
        """The line-wide style, patched UNDER each span's own when painted."""

        return self._style

    def width(self) -> int:
        """The cells the whole line occupies."""

        return sum(span.width() for span in self._spans)

    # ── builders ────────────────────────────────────────────────────────────
    def push_span(self, span: Span) -> None:
        """Append one run in place (pyratatui's ``push_span`` returns None)."""

        self._spans.append(span)

    def styled(self, style: Style) -> Line:
        """A copy whose line-wide style is ``style``."""

        return Line(self._spans, style)

    @staticmethod
    def from_string(text: str) -> Line:
        """One line holding ``text`` verbatim — newlines are NOT split."""

        return Line([Span(text)])

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Line):
            return NotImplemented
        return self._spans == other._spans and self._style == other._style

    def __str__(self) -> str:
        return f"Line(spans={len(self._spans)})"

    def __repr__(self) -> str:
        return str(self)


class Text:
    """A block of lines. ``.lines`` returns a COPY, like ``Line.spans``."""

    __slots__ = ("_alignment", "_lines", "_style")

    def __init__(
        self,
        lines: Sequence[Line] | None = None,
        style: Style | None = None,
        *,
        alignment: str = "left",
    ) -> None:
        self._lines: list[Line] = list(lines or [])
        self._style = style
        self._alignment = alignment

    # ── access ──────────────────────────────────────────────────────────────
    @property
    def lines(self) -> list[Line]:
        """This block's lines, as a copy."""

        return list(self._lines)

    @property
    def style(self) -> Style | None:
        """The block-wide style, patched UNDER every line when painted."""

        return self._style

    @property
    def alignment(self) -> str:
        """``"left"`` (the default), ``"center"`` or ``"right"``."""

        return self._alignment

    @property
    def height(self) -> int:
        """How many rows the block occupies."""

        return len(self._lines)

    def width(self) -> int:
        """The widest line, in cells."""

        return max((line.width() for line in self._lines), default=0)

    # ── builders ────────────────────────────────────────────────────────────
    def push_line(self, line: Line) -> None:
        """Append one line in place."""

        self._lines.append(line)

    def push_str(self, text: str) -> None:
        """Append ONE line holding ``text`` verbatim (pyratatui does not split).

        Use :meth:`from_string` when the newlines should become lines.
        """

        self._lines.append(Line([Span(text)]))

    def styled(self, style: Style) -> Text:
        """A copy whose block-wide style is ``style``."""

        return Text(self._lines, style, alignment=self._alignment)

    def centered(self) -> Text:
        """A copy whose lines are centered inside the painter's rect."""

        return Text(self._lines, self._style, alignment="center")

    def right_aligned(self) -> Text:
        """A copy whose lines are right-aligned inside the painter's rect."""

        return Text(self._lines, self._style, alignment="right")

    @staticmethod
    def from_string(text: str) -> Text:
        """Split ``text`` on ``\\n``; one trailing newline adds no extra line."""

        parts = text.split("\n")
        if parts and parts[-1] == "":
            parts.pop()
        return Text([Line.from_string(part) for part in parts])

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Text):
            return NotImplemented
        return (
            self._lines == other._lines
            and self._style == other._style
            and self._alignment == other._alignment
        )

    def __str__(self) -> str:
        return f"Text(lines={len(self._lines)})"

    def __repr__(self) -> str:
        return str(self)


# ─── geometry ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Rect:
    """A rectangle in cell coordinates.

    Frozen, because a region is DERIVED per frame and replaced, never mutated.
    ``contains`` takes a CELL (``rect.contains(x, y)``) — that is how our rows,
    widgets and modals ask the question; pyratatui's own ``Rect.contains`` takes
    a ``Rect``, and no call site of ours uses that form.
    """

    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0

    def area(self) -> int:
        """The number of cells."""

        return self.width * self.height

    def is_empty(self) -> bool:
        """True when either side is zero, i.e. nothing can be painted."""

        return self.width == 0 or self.height == 0

    def inner(self, horizontal: int = 1, vertical: int = 1) -> Rect:
        """The rect shrunk by ``horizontal`` columns and ``vertical`` rows.

        A shrink that would invert the size answers the zero rect, which is what
        pyratatui returns and what lets layout code paint nothing.
        """

        width = self.width - 2 * int(horizontal)
        height = self.height - 2 * int(vertical)
        if width < 0 or height < 0:
            return Rect(0, 0, 0, 0)
        return Rect(self.x + int(horizontal), self.y + int(vertical), width, height)

    def intersection(self, other: Rect) -> Rect | None:
        """The overlap with ``other``, or ``None`` when they do not overlap."""

        left = max(self.x, other.x)
        top = max(self.y, other.y)
        right = min(self.x + self.width, other.x + other.width)
        bottom = min(self.y + self.height, other.y + other.height)
        if right <= left or bottom <= top:
            return None
        return Rect(left, top, right - left, bottom - top)

    def contains(self, x: int, y: int) -> bool:
        """Whether the cell ``(x, y)`` is inside (half-open on both axes)."""

        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


# ─── paragraphs (a carrier the painter understands) ─────────────────────────


class Paragraph:
    """The text ``app.render`` paints, plus the layout knobs it sets.

    pyratatui's ``Paragraph`` is a full widget; in this port its only consumer
    is ``ChatTUI.render``, which hands over pre-wrapped lines and a 1-row rect
    and lets :class:`Terminal` do the writing. So this object carries the text
    and the knobs, and every builder returns a NEW paragraph (pyratatui behaves
    the same way — verified by identity).
    """

    __slots__ = ("_alignment", "_scroll_x", "_scroll_y", "_style", "_trim", "_wrap", "text")

    def __init__(self, text: Text) -> None:
        self.text = text
        self._style: Style | None = None
        self._wrap = False
        self._trim = True
        self._scroll_y = 0
        self._scroll_x = 0
        self._alignment: str | None = None

    @staticmethod
    def from_string(text: str) -> Paragraph:
        """A paragraph of ``text``, split on newlines like ``Text.from_string``."""

        return Paragraph(Text.from_string(text))

    # ── builders ────────────────────────────────────────────────────────────
    def block(self, block: Any) -> Paragraph:
        """A copy framed by ``block``.

        Our code paints its own borders (``build_lines`` composes them), so the
        block is accepted and dropped rather than silently mis-drawn.
        """

        del block
        return self._copy()

    def style(self, style: Style) -> Paragraph:
        """A copy wearing the widget ``style``: it fills the rect, weakest layer."""

        paragraph = self._copy()
        paragraph._style = style
        return paragraph

    def wrap(self, wrap: bool = True, trim: bool = True) -> Paragraph:
        """A copy that re-wraps. A no-op for painting: the TUI pre-wraps lines."""

        paragraph = self._copy()
        paragraph._wrap = bool(wrap)
        paragraph._trim = bool(trim)
        return paragraph

    def scroll(self, y: int = 0, x: int = 0) -> Paragraph:
        """A copy scrolled by ``y`` rows and ``x`` cells."""

        paragraph = self._copy()
        paragraph._scroll_y = max(0, int(y))
        paragraph._scroll_x = max(0, int(x))
        return paragraph

    def alignment(self, alignment: str) -> Paragraph:
        """A copy aligned ``"left"``, ``"center"`` or ``"right"``."""

        paragraph = self._copy()
        paragraph._alignment = _normalize_alignment(alignment)
        return paragraph

    def centered(self) -> Paragraph:
        """``alignment("center")``, spelled the way pyratatui spells it."""

        return self.alignment("center")

    def right_aligned(self) -> Paragraph:
        """``alignment("right")``, spelled the way pyratatui spells it."""

        return self.alignment("right")

    def left_aligned(self) -> Paragraph:
        """``alignment("left")``, spelled the way pyratatui spells it."""

        return self.alignment("left")

    # ── the painter's view ──────────────────────────────────────────────────
    @property
    def style_or_none(self) -> Style | None:
        """The widget style, or ``None``."""

        return self._style

    @property
    def scroll_y(self) -> int:
        """Rows scrolled off the top."""

        return self._scroll_y

    @property
    def scroll_x(self) -> int:
        """Cells scrolled off the left."""

        return self._scroll_x

    @property
    def alignment_or_text(self) -> str:
        """The paragraph's own alignment, else the text block's."""

        return self._alignment or self.text.alignment

    def _copy(self) -> Paragraph:
        paragraph = Paragraph(self.text)
        paragraph._style = self._style
        paragraph._wrap = self._wrap
        paragraph._trim = self._trim
        paragraph._scroll_y = self._scroll_y
        paragraph._scroll_x = self._scroll_x
        paragraph._alignment = self._alignment
        return paragraph

    def __str__(self) -> str:
        return f"Paragraph(lines={self.text.height}, wrap={str(self._wrap).lower()})"

    def __repr__(self) -> str:
        return str(self)


_ALIGNMENTS = {"left": "left", "center": "center", "centre": "center", "right": "right"}


def _normalize_alignment(alignment: str) -> str:
    """Map an alignment spelling onto ``left``/``center``/``right``."""

    return _ALIGNMENTS.get(str(alignment).lower(), "left")


# ─── the background a CLEAR paints (the resize flash) ───────────────────────


_STDOUT_FD = 1
"""The descriptor the terminal is written on (xnano runs with ``capture=False``)."""

_RESIZE_CLEAR_SGR = "\x1b[48;2;{red};{green};{blue}m"
"""The SGR a terminal's erase fills with (``48;2;r;g;b``)."""


def _bg_sgr(hex_value: str) -> str:
    """The ``ESC[48;2;r;g;b m`` sequence for a ``#rrggbb`` colour.

    Raises on anything else: a silently wrong colour here would be a flash of
    the wrong shade, which is the bug this guards against.
    """

    text = str(hex_value).strip().lstrip("#")
    if len(text) != 6:
        raise ValueError(f"not a #rrggbb colour: {hex_value!r}")
    return _RESIZE_CLEAR_SGR.format(
        red=int(text[0:2], 16), green=int(text[2:4], 16), blue=int(text[4:6], 16)
    )


_LEAVE_ALT_SCREEN = "\x1b[?1049l"
"""Leave the alternate screen, restoring the saved normal screen."""


_TERMINAL_RESET = (
    "\x1b[?2026l\x1b[?2004l\x1b[?1004l\x1b[<1u\x1b[?25h\x1b[0 q\x1b[?7h"
    "\x1b[0m\x1b[!p\x0f\x1b(B\x1b)B\x1b[0m\x1b[39m\x1b[49m\x1b[59m"
    "\x1b[?25h\x1b[0 q\x1b[?7h\x1b[?1000l\x1b[?1002l\x1b[?1003l"
    "\x1b[?1005l\x1b[?1006l\x1b[?1015l\x1b[?1004l\x1b[?2004l\x1b[?2026l"
)
"""Mode/cursor/colour restore, emitted AFTER the alt-screen leave.

The DECSTR (``ESC[!p``) sits in here deliberately AFTER the leave: issued on
the normal screen it is harmless, but issued while the alt screen is active
it resets Konsole's saved normal-screen state (the pre-TUI shell history).
No alt-screen leave follows it, so nothing re-triggers that corruption.
"""


def _suppress_stdout() -> int | None:
    """Point fd 1 at /dev/null; return the saved descriptor (or None)."""

    try:
        saved = os.dup(_STDOUT_FD)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, _STDOUT_FD)
        os.close(devnull)
        return saved
    except OSError:  # pragma: no cover - fd exhaustion
        return None


def _restore_stdout(saved: int | None) -> None:
    """Give fd 1 back to the descriptor saved by :func:`_suppress_stdout`."""

    if saved is None:
        return
    with _suppressed():
        os.dup2(saved, _STDOUT_FD)
        os.close(saved)


def _write_screen(payload: str) -> None:
    """Write escape bytes to the terminal, never raising into the caller."""

    with _suppressed():
        data = payload.encode("ascii", "replace")
        while data:
            written = os.write(_STDOUT_FD, data)
            if written <= 0:
                return
            data = data[written:]


_ERASE_SEQUENCES: tuple[bytes, ...] = (
    b"\x1b[2J",
    b"\x1b[3J",
    b"\x1b[J",
    b"\x1b[0J",
    b"\x1b[1J",
)
"""Every sequence that erases part of the screen, so the pen must be themed first.

``ESC[2J`` is the one xnano emits on a resize and the one the owner saw; ``ESC[3J``
(erase saved lines) and the bare ``ESC[J`` / ``ESC[0J`` / ``ESC[1J`` forms (erase
from or to the cursor) are here because a terminal paints all of them with the
CURRENT SGR background on a back-colour-erase terminal — which Konsole is
(``infocmp konsole`` reports ``bce``). Guarding only ``2J`` would leave the same
flash behind any of the others if a future frame used them.
"""


def _unfinished_tail(data: bytes) -> int:
    """Where the trailing run that may still be an incomplete escape starts.

    A write(2) can split a control sequence in half — measured on a pty, 35 of
    468 writes in one session ended mid-escape (``...48;2;15;20;`` and the like).
    A guard that scanned such a buffer for ``ESC[2J`` would miss an erase whose
    bytes arrive in the NEXT write, so the tail is held back until it is a whole
    sequence again.

    Returns ``len(data)`` when the buffer ends on a whole sequence.
    """

    start = data.rfind(b"\x1b")
    if start < 0:
        return len(data)
    tail = data[start:]
    if len(tail) == 1:
        return start  # a lone ESC: its final byte has not arrived
    introduced = tail[1:2]
    if introduced in (b"(", b")", b"*", b"+", b"#", b"%", b" "):
        return start if len(tail) < 3 else len(data)  # charset designation
    if introduced == b"[":
        # A CSI runs until a final byte in 0x40..0x7E.
        return len(data) if any(0x40 <= byte <= 0x7E for byte in tail[2:]) else start
    if introduced in (b"]", b"P", b"_", b"^", b"X"):
        # OSC / DCS / APC / PM / SOS: terminated by BEL or ST.
        done = tail.endswith(b"\x07") or tail.endswith(b"\x1b\\")
        return len(data) if done else start
    return len(data)  # some other two-byte sequence: complete


def _guard_erases(data: bytes, sgr: bytes) -> bytes:
    """Put ``sgr`` immediately before every erase in ``data``.

    This is the whole fix, and it works because of what a terminal does with an
    erase: it fills the erased cells with the CURRENT SGR background (BCE). Give
    it the theme background in the SAME WRITE as the erase and the clear becomes
    a themed one — the screen goes from one themed frame straight to the next
    instead of flashing the terminal's default colour.

    Why "in the same write" is not a detail: xnano runs the ``'resize'`` hook,
    then draws a frame whose trailing ``ESC[39m ESC[49m ESC[0m`` resets the pen,
    and only then emits ``ESC[2J``. Measured on a pty over a resize storm (24
    resizes, 50-350 ms apart): 43 erases, 4 of them with the pen back at the
    terminal default. A separate hook write is therefore always in a different
    write group from the erase and loses that race. Prefixing the erase HERE —
    inside the bytes actually handed to ``write`` — cannot lose it.

    ``sgr`` is repeated per erase when one buffer carries several, so the
    guarantee is per-erase rather than per-buffer.
    """

    if not data or not sgr:
        return data
    cut = _unfinished_tail(data)
    head, tail = data[:cut], data[cut:]
    out = bytearray()
    start = 0
    while True:
        found = [(head.find(seq, start), seq) for seq in _ERASE_SEQUENCES]
        found = [(index, seq) for index, seq in found if index >= 0]
        if not found:
            out += head[start:]
            break
        index, seq = min(found)
        out += head[start:index] + sgr + seq
        start = index + len(seq)
    out += tail
    return bytes(out)


class _EraseTap:
    """Own fd 1 so every erase xnano emits can be given the theme background.

    WHY A DESCRIPTOR TAP, when a resize hook already exists: xnano emits the
    erase OUTSIDE its synchronized-output block and AFTER the frame that resets
    the pen, so the hook's SGR is in a different write group and the guard loses
    the race (measured: 4 unguarded erases in 43 over a resize storm, and a
    per-frame hook written from Python loses the same race). Reaching the erase
    per-emit makes it a guarantee instead of a race, and the only place every
    byte xnano writes passes through is the descriptor itself: xnano 2.3.0
    exposes no writer seam, and its ``capture`` option swaps fd 1 for a pipe
    that kills resize detection and both OSC lanes.

    HOW: a pty pair. fd 1 becomes the SLAVE, so ``isatty(1)`` stays true and
    ``TIOCGWINSZ`` still answers (both verified on a pty) — that is what xnano
    measures the canvas from, and what :func:`~.input.terminal_size` and the
    graphics lane read. A thread reads the MASTER, prefixes the theme SGR to
    every erase, and writes the result to the descriptor saved from before the
    swap: the real terminal.

    The tap is installed ONLY for the real screen and ONLY when fd 1 is a
    terminal, so a headless canvas, a redirected stdout and the whole test
    suite write nothing through it and nothing offscreen is reordered.
    """

    _CHUNK = 65536
    """How much to read from the master at a time."""

    def __init__(self, sgr: Callable[[], bytes]) -> None:
        self._sgr = sgr
        """What to write before an erase, read fresh so a theme change follows."""

        self._master = -1
        self._saved_fd = -1
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._carry = b""
        """Bytes of a control sequence whose tail has not arrived yet."""

    # ── lifecycle ───────────────────────────────────────────────────────────
    def install(self) -> bool:
        """Point fd 1 at a pty and pump it to the real terminal. False = no tap.

        Returning ``False`` rather than raising is the contract: a terminal that
        cannot give a pty, or a stdout that is not a terminal, must cost the
        GUARD and never the frame — the resize hook still runs in that case, so
        the screen is exactly as good as it was before this class existed.
        """

        if self._thread is not None:
            return True
        if not _stdout_is_terminal():
            return False
        try:
            master, slave = os.openpty()
        except (OSError, AttributeError):  # pragma: no cover - no pty at all
            return False
        try:
            _mirror_window_size(slave)
            _disable_output_processing(slave)
            saved = os.dup(_STDOUT_FD)
        except OSError:  # pragma: no cover - a pty that cannot be configured
            os.close(master)
            os.close(slave)
            return False
        self._master, self._saved_fd = master, saved
        os.dup2(slave, _STDOUT_FD)
        if slave != _STDOUT_FD:  # pragma: no cover - pty(2) gives low numbers
            os.close(slave)
        self._thread = threading.Thread(
            target=self._pump, name="miniouto-erase-guard", daemon=True
        )
        self._thread.start()
        return True

    def close(self) -> None:
        """Give fd 1 back, after the last of xnano's bytes has been forwarded.

        Idempotent: :meth:`Terminal.restore` and the interpreter's exit both call
        it, and the second call must not touch a descriptor already restored.
        """

        thread, self._thread = self._thread, None
        if thread is None:
            return
        self._stop.set()
        thread.join(timeout=1.0)
        self._flush_carry()
        master, saved = self._master, self._saved_fd
        self._master = self._saved_fd = -1
        if saved >= 0:
            with contextlib.suppress(OSError):
                os.dup2(saved, _STDOUT_FD)
                os.close(saved)
        if master >= 0:
            with contextlib.suppress(OSError):
                os.close(master)

    @property
    def is_active(self) -> bool:
        """Whether fd 1 is currently the pty this tap owns."""

        return self._thread is not None

    # ── the pump ────────────────────────────────────────────────────────────
    def _pump(self) -> None:
        """Forward everything fd 1 receives, guarding each erase on the way.

        Never raises: a pump that died would freeze the screen, so the loop just
        ends and :meth:`close` restores the descriptor.
        """

        while True:
            try:
                ready, _, _ = select.select([self._master], [], [], 0.01)
            except (OSError, ValueError):  # pragma: no cover - closed under us
                return
            if not ready:
                if self._stop.is_set():
                    return
                continue
            try:
                chunk = os.read(self._master, self._CHUNK)
            except OSError:  # pragma: no cover - the pty went away
                return
            if not chunk:
                return
            self._forward(chunk)

    def _forward(self, chunk: bytes) -> None:
        """Guard ``chunk`` and write it to the real terminal as one write.

        The unfinished tail is held back, so an erase whose bytes are split
        across two reads is guarded too — the erase only reaches the terminal
        once its whole sequence is in hand.
        """

        buffered = self._carry + chunk
        cut = _unfinished_tail(buffered)
        self._carry = buffered[cut:]
        data = buffered[:cut]
        if not data:
            return
        try:
            guarded = _guard_erases(data, self._sgr())
        except Exception:  # pragma: no cover - a colour that cannot be built
            guarded = data
        _write_all(self._saved_fd, guarded)

    def _flush_carry(self) -> None:
        """Send a held-back tail verbatim: the canvas is gone, nothing follows."""

        carry, self._carry = self._carry, b""
        if carry:
            _write_all(self._saved_fd, carry)

    # ── the pty's own shape ─────────────────────────────────────────────────
    def sync_size(self) -> None:
        """Copy the real window's size onto the pty, after a resize.

        xnano measures fd 1, which is the pty, and the pty keeps whatever size it
        was created with. Without this the canvas would never see a resize.
        """

        if self._thread is None:
            return
        _mirror_window_size(_STDOUT_FD, source=self._saved_fd)


def _stdout_is_terminal() -> bool:
    """Whether fd 1 is a terminal, which is the only case the tap helps."""

    try:
        return os.isatty(_STDOUT_FD)
    except OSError:  # pragma: no cover - a closed descriptor
        return False


def _disable_output_processing(fd: int) -> None:
    """Turn OPOST off on the pty, so escapes reach the real terminal verbatim.

    A pty applies ONLCR by default: every ``\\n`` inside a frame would become
    ``\\r\\n`` and the cursor would jump to column 1 mid-sequence. The tap owns
    this pty for one purpose — carrying bytes unchanged.
    """

    try:
        import termios
    except ImportError:  # pragma: no cover - Windows
        return
    with contextlib.suppress(OSError, ValueError):
        attrs = termios.tcgetattr(fd)
        attrs[1] &= ~termios.OPOST
        termios.tcsetattr(fd, termios.TCSANOW, attrs)


def _mirror_window_size(target: int, *, source: int = _STDOUT_FD) -> None:
    """Copy ``source``'s window size onto ``target``, tolerating a failure.

    A size that cannot be read or set costs nothing: xnano falls back to its own
    80x24, which is what it does on any stdout without a size, and the resize
    poll in the app has the same fallback.
    """

    try:
        import fcntl
        import termios
    except ImportError:  # pragma: no cover - Windows
        return
    with contextlib.suppress(OSError, ValueError):
        packed = fcntl.ioctl(source, termios.TIOCGWINSZ, struct.pack("HHHH", 0, 0, 0, 0))
        fcntl.ioctl(target, termios.TIOCSWINSZ, packed)


def _write_all(fd: int, data: bytes) -> None:
    """Write all of ``data`` to ``fd``, finishing a short write.

    A truncated escape sequence corrupts the terminal's parser instead of merely
    dropping bytes, so a partial write is continued rather than abandoned.
    """

    view = memoryview(data)
    while view:
        try:
            written = os.write(fd, view)
        except OSError:  # pragma: no cover - the terminal went away
            return
        if written <= 0:  # pragma: no cover - defensive
            return
        view = view[written:]


_CARET_SHAPE = "bar"
_CARET_BLINKING = True
"""How the hardware caret looks while the input band owns it.

xnano's ``shape=None`` means "keep the user's own cursor shape", so a canvas
that sets only ``position`` + ``is_visible`` emits no ``DECSCUSR`` at all — a
pty probe found not one ``ESC[N q`` in a whole session of typing. A position
with no shape is drawn in whatever the terminal happens to be set to, and on
many terminals that is invisible, which the owner read as "there is no
cursor". A blinking bar is what a text field shows, so the caret names it.

Re-asserting the same value every frame is free: xnano puts a ``DECSCUSR`` on
the wire only when the shape or the blink bit actually changed (30 assignments
of ``'bar'`` produced exactly one ``ESC[5 q`` on a pty).
"""


class Frame:
    """The frame a draw callback receives: ``.area`` and ``.render_widget``."""

    __slots__ = ("_area", "_paint")

    def __init__(self, area: Rect, paint: Callable[[Any, Rect], None]) -> None:
        self._area = area
        self._paint = paint

    @property
    def area(self) -> Rect:
        """The paintable area — one rect covering the whole canvas."""

        return self._area

    def render_widget(self, widget: Any, area: Rect) -> None:
        """Paint ``widget`` into ``area``, one styled write per row."""

        self._paint(widget, area)


class Terminal:
    """An ``xnano`` canvas wearing the pyratatui ``Terminal`` surface.

    Two modes, one class, because the app's frame loop is the same either way:

    * **Headless** (the default: no ``real_screen``): the canvas is offscreen
      (``xnano.new``), ``draw(fn)`` runs ``fn(frame)`` and paints what it
      rendered, and the painted rows are readable through :meth:`output_text` /
      :meth:`output_lines` / :meth:`output_ansi`, which is what the unit tests
      assert on. ``restore()`` releases the canvas; leaving the ``with`` block
      deliberately does not, so a caller can still read the last frame
      afterwards.
    * **Real screen** (``Terminal(real_screen=True)``, what ``run_tui`` builds):
      ``__enter__`` opens the canvas on the actual terminal — xnano claims the
      alternative screen, turns on the input reporting its hooks need, and runs
      its own draw thread — and ``__exit__`` closes it, which is what emits
      ``?1049l``. Exactly one ``?1049h``/``?1049l`` pair reaches the wire,
      because xnano owns both ends of it.

    The two modes share the whole painting path on purpose: :meth:`draw` fills
    the same per-row placements and the same :class:`Frame` either way, so the
    frame the tests read headless is the frame the terminal shows. What differs
    is WHO flushes it — an offscreen canvas needs an explicit ``render()``, a
    live one is drawn by xnano's loop.

    **Input.** On the real screen this object is also the app's input source:
    :meth:`hook` registers the callbacks ``run_async`` translates into our
    ``Key``/``Mouse``/``Paste``/``Resize`` events. Hooks MUST be registered
    before ``__enter__`` opens the canvas, because xnano turns the terminal
    settings a hook needs on at OPEN time and never afterwards — a mouse hook
    added to an already-open canvas is attached and never runs. ``__enter__``
    does the registration, so a caller only has to say what it wants.

    **Output capture is OFF** (``capture=False``). xnano's default replaces fd 1
    with a pipe while the canvas is up, so anything the program prints cannot
    corrupt the frame. miniouto needs the opposite: it writes OSC sequences to
    fd 1 directly (the window title, the clipboard), and it polls ``TIOCGWINSZ``
    on fd 1 to notice a resize. Measured on a pty, the captured fd answers
    ``Inappropriate ioctl for device`` and the OSC never reaches the terminal —
    so with ``capture`` on, resize detection and both OSC lanes die. The frame
    itself is protected anyway: everything the app paints goes through xnano.
    """

    def __init__(
        self,
        inline_height: int | None = None,
        *,
        width: int = 80,
        height: int = 24,
        real_screen: bool = False,
        fps: float = 60.0,
    ) -> None:
        self._inline_height = inline_height
        self._width = max(1, int(width))
        self._height = max(1, int(height))
        self._real_screen = bool(real_screen)
        self._fps = max(1.0, float(fps))
        self._canvas: Any = None
        self._placements: list[Any] = []
        self._rows: dict[tuple[int, int, int], Any] = {}
        """Placements by ``(x, y, width)``, kept across frames so they can be reused."""
        self._row_marks: dict[tuple[int, int, int], int] = {}
        """The frame number each placement was last painted in."""
        self._frame_marks = 0
        self._last_area: tuple[int, int] | None = None
        self._cursor_visible = False
        self._cursor_cell: tuple[int, int] | None = None
        """The cell last WRITTEN to xnano's cursor, so an unchanged tick writes nothing."""
        self._hooks: list[tuple[str, Callable[[Any], None]]] = []
        self._opened = False
        self._screen_bg: str | None = None
        """The ``#rrggbb`` the terminal's ERASES paint, or ``None`` for its default.

        Set by :meth:`set_screen_background`, and re-asserted from the resize
        hook before xnano clears: xnano erases the display on a resize with no
        background of its own, so without this the clear lands on the terminal
        default and the whole screen flashes.
        """
        self._tap: _EraseTap | None = None
        """The fd-1 tap that gives every erase the theme background, or ``None``.

        Installed by :meth:`_open_real_screen` and given back by
        :meth:`restore`. See :class:`_EraseTap` for why the resize hook alone
        cannot keep the guard ahead of xnano's erase.
        """

    # ── input hooks ─────────────────────────────────────────────────────────
    def hook(self, kind: str, callback: Callable[[Any], None]) -> None:
        """Hear one kind of input on the real screen.

        ``kind`` is xnano's hook trigger: ``'key'``, ``'mouse'``, ``'scroll'``,
        ``'paste'``, ``'resize'``. Registration is deferred until ``__enter__``
        opens the canvas, because xnano decides which terminal settings to turn
        on from the hooks that exist when the canvas goes up. On a headless
        canvas nothing is listening (there is no input to hear), and the call is
        recorded and inert — the ``Pilot`` injects events directly instead.
        """

        self._hooks.append((str(kind), callback))
        canvas = self._canvas
        if canvas is not None:
            canvas.hook(callback, on=str(kind))

    def set_screen_background(self, hex_value: str | None) -> None:
        """Say what colour the terminal's ERASES and CLEARS paint.

        xnano erases the whole display (``ESC[2J``) whenever the canvas is
        resized, and it emits that erase OUTSIDE its synchronized-output block —
        measured on a pty over six resizes: eight ``ESC[2J``, every one of them
        ahead of the ``ESC[?2026h``. An erase is painted the instant it arrives,
        so it lands on the terminal's DEFAULT background and the screen shows a
        full-window flash of the wrong colour until the themed frame follows.
        That is the owner's "the screen feels unstable".

        A back-colour-erase terminal fills an erase with the CURRENT SGR
        background, so naming the theme background right before the erase turns
        the flash into the theme's own colour: the screen goes from one themed
        frame straight to the next. :meth:`_guard_resize_clear` does that on
        every resize report, and this method is how the app says WHICH colour,
        at boot and again whenever the theme changes.

        ``None`` means "stop": the erase paints the terminal default again and
        the canvas goes back to having no background of its own, which is what
        a headless canvas and a caller that never themed the screen want.

        The SECOND clear is the one the owner still saw while TYPING: the cells
        a REMOVED placement covered are filled with the CANVAS background, and
        a canvas with no background of its own fills them with the terminal
        default. :meth:`_paint_canvas_background` assigns it
        (``screen.color.bg``), which is what fixes THAT clear and has no effect
        on the resize erase above — the two were probed separately.
        """

        self._screen_bg = None if hex_value is None else str(hex_value)
        self._paint_screen_background()
        self._paint_canvas_background()

    def _paint_canvas_background(self) -> None:
        """Give the canvas the screen background, so its CLEARS paint it too.

        ``screen.color.bg`` is the colour xnano fills a cell with when no
        placement covers it: a removed row, a row a frame left behind, the tail
        of a placement shorter than the width it declares. Unset — the default
        this shim ran with until now — it is the terminal's own background,
        which is the one colour this UI never shows on purpose.

        That is the flash the owner still saw while TYPING: the log fills from
        the BOTTOM, so a new row shifts every row below it, their
        ``(x, y, width)`` placement keys change, and the old ones are removed
        before the rewritten ones paint (:meth:`_drop_stale_placements`). A
        probe of that removal headless emitted ``ESC[0m`` and blank spaces with
        no canvas background, and ``ESC[0;48;2;10;14;20m`` with one.

        Assigned on the HEADLESS canvas too: a probe showed the assignment alone
        puts nothing on the wire, it only changes what a later clear paints, and
        it is what lets the offscreen tests reproduce the flash and prove it
        gone.

        ``"reset"`` is how xnano is told to go back to the terminal default: it
        rejects ``None`` ("a color cannot be None").
        """

        canvas = self._canvas
        if canvas is None:  # no canvas yet: the opener and the property theme it
            return
        # A value the canvas cannot take must cost the guard, never the frame.
        with _suppressed():
            canvas.screen.color.bg = self._screen_bg if self._screen_bg is not None else "reset"

    def _paint_screen_background(self) -> None:
        """Assert the screen background now, if there is one and a real screen."""

        if not self._real_screen or self._screen_bg is None:
            return
        # The SGR covers the write AND the colour conversion: a malformed value
        # must cost the guard, never the frame.
        with _suppressed():
            _write_screen(_bg_sgr(self._screen_bg))

    def _guard_resize_clear(self, _context: Any = None) -> None:
        """Re-assert the screen background, and keep the tap's pty the right size.

        This was the WHOLE mechanism until the race was measured: xnano runs the
        hook, but then draws a frame whose trailing ``ESC[39m ESC[49m ESC[0m``
        resets the pen, and only then emits ``ESC[2J`` — so on a fast resize the
        SGR written here is in a different write group and the erase still
        paints the terminal default (4 unguarded erases in 43, measured). It
        stays because it is free and it covers an erase that arrives with no
        frame in between; the guarantee is :class:`_EraseTap`, which prefixes
        the SGR to the erase itself.

        The size sync belongs here too: this hook is how the app learns the
        window moved, and the tap's pty has to follow before xnano measures it.
        """

        self._paint_screen_background()
        if self._tap is not None:
            self._tap.sync_size()

    def sync_window_size(self) -> None:
        """Re-read the window's size onto fd 1 when the tap owns it.

        The app polls ``TIOCGWINSZ`` on fd 1 as a backstop for a resize xnano
        never reported, and fd 1 is the tap's pty while the tap is up. Mirroring
        the real window's size onto it keeps that poll honest; without the tap
        there is nothing to mirror and this is a no-op.
        """

        if self._tap is not None:
            self._tap.sync_size()

    def _erase_background(self) -> bytes:
        """The SGR the tap writes before an erase, or empty when there is none."""

        if self._screen_bg is None:
            return b""
        try:
            return _bg_sgr(self._screen_bg).encode("ascii")
        except ValueError:  # pragma: no cover - set_screen_background checks it
            return b""

    # ── context ─────────────────────────────────────────────────────────────
    def __enter__(self) -> Terminal:
        """Enter the terminal.

        Headless: nothing happens until the first draw. Real screen: the canvas
        is created, its hooks are registered, and it is opened on the terminal —
        which is what puts up the alt screen and turns on mouse/paste reporting.
        """

        if self._real_screen:
            self._open_real_screen()
        return self

    def __exit__(self, *_exc: object) -> bool:
        """Leave the terminal; the real screen's alt-screen pair closes here."""

        self.restore()
        return False

    def _open_real_screen(self) -> None:
        """Claim the screen: create the canvas, hook it, open it, size up."""

        # The tap goes on BEFORE the canvas opens, so the erases xnano emits
        # while opening are guarded too, and so every write the canvas makes
        # from here on travels through it. A pty that cannot be had leaves the
        # resize hook below as the (racy, but non-zero) guard it was.
        tap = _EraseTap(self._erase_background)
        self._tap = tap if tap.install() else None

        canvas = xnano.new()
        # The resize-flash guard goes on FIRST, before the caller's hooks: xnano
        # runs hooks in registration order, and this one only has to get its SGR
        # onto the wire ahead of xnano's own erase. Being registered before
        # `open()` also means it joins the canvas without needing input, so it
        # cannot turn a terminal setting on by accident.
        canvas.hook(self._guard_resize_clear, on="resize")
        for kind, callback in self._hooks:
            canvas.hook(callback, on=kind)
        # `mouse='motion'` is what makes row hover work (the log highlights the
        # row under the pointer), and `scroll`/`paste` are the wheel and
        # bracketed paste. `interrupt=False` keeps Ctrl+C as OUR key event: with
        # the default xnano stops the canvas itself, and the app would never see
        # the chord its own router owns.
        canvas.open(
            mouse="motion",
            scroll=True,
            paste=True,
            interrupt=False,
            capture=False,
            fps=self._fps,
            # `disambiguated` is REQUIRED, not a nicety: with the default
            # ("basic") xnano reads a bare CR as Ctrl+J, so Enter never reached
            # our router as Enter and submit was dead on the real terminal
            # (measured on a pty: `hi\r` produced keys h, i, ctrl+j). The
            # disambiguated protocol is what makes CR arrive as `enter`.
            keyboard="disambiguated",
        )
        self._canvas = canvas
        self._opened = True
        self._width = max(1, int(canvas.screen.width))
        self._height = max(1, int(canvas.screen.height))
        # The pty starts at the window's size, so this is a no-op unless the
        # window moved between the install and the open.
        if self._tap is not None:
            self._tap.sync_size()
        # The screen background lives on the CANVAS too (it is what a removed
        # placement's cells are filled with), and the canvas only exists from
        # here: `set_screen_background` ran at boot with nothing to theme yet.
        self._paint_canvas_background()

    # ── the canvas ──────────────────────────────────────────────────────────
    @property
    def canvas(self) -> Any:
        """The underlying ``xnano`` canvas (an offscreen one when headless)."""

        if self._canvas is None:
            self._canvas = xnano.new(width=self._width, height=self._height)
            # An offscreen canvas themes its CLEARS too, so the frame the
            # tests read here is the one the real screen paints.
            self._paint_canvas_background()
        return self._canvas

    @property
    def real_screen(self) -> bool:
        """Whether this terminal draws on the actual screen (not offscreen)."""

        return self._real_screen

    @property
    def cursor_visible(self) -> bool:
        """Whether the caret is currently shown (see :meth:`show_cursor`)."""

        return self._cursor_visible

    def area(self) -> Rect:
        """The paintable area: the canvas, whose origin is always 0, 0.

        On the real screen the size is read off the live canvas every call, so a
        resize is visible immediately; the app compares it against
        ``self.size`` each tick and goes through its ordinary ``Resize`` path.
        """

        canvas = self._canvas
        if canvas is not None:
            return Rect(0, 0, max(1, int(canvas.screen.width)), max(1, int(canvas.screen.height)))
        return Rect(0, 0, self._width, self._height)

    # ── the frame loop ──────────────────────────────────────────────────────
    def draw(self, draw_fn: Callable[[Frame], None]) -> None:
        """Run ``draw_fn(frame)``, then paint and present the frame.

        Placements are REUSED across frames rather than made fresh each time: a
        row that paints the same cells at the same width keeps its placement and
        only has its text replaced, so the canvas can diff and emit nothing when
        the row did not change. When a frame paints FEWER rows than the last one
        (a resize, a modal that covered a row and is gone), the leftovers are
        removed first, or the old text would stay on screen underneath the new
        frame.

        On the real screen that change runs as ONE step, on xnano's own loop
        thread. A live canvas composes a frame whenever it likes, and one that
        composed between a placement's removal and the rewrite that follows
        painted the uncovered cells with the terminal's DEFAULT background for
        a frame — the flash that survived the themed clears, on every theme
        change, modal, stream shift and resize. ``canvas._host.call`` runs the
        mutation on the loop's thread and waits, and while it runs the loop
        cannot compose: a frame is drawn from before the change or after it,
        never the half-done middle. A canvas with no host — or a call that
        fails, because the canvas closed under us — takes the direct call
        instead, which is the old behaviour and still paints the frame.
        """

        self._frame_marks += 1
        area = self.area()
        self._width, self._height = area.width, area.height

        def mutate() -> None:
            """Every placement change this frame makes, as one indivisible step."""

            if (area.width, area.height) != self._last_area:
                # A resize invalidates every placement's geometry at once.
                self._remove_placements()
                self._last_area = (area.width, area.height)
            draw_fn(Frame(area, self.render_widget))
            self._drop_stale_placements()

        # The host is the canvas's own loop; `call` hands it the mutation and
        # waits for it, and while it runs the loop cannot compose a frame. Only
        # a real screen has a loop to race — an offscreen canvas is rendered
        # explicitly, below, on this thread.
        host = getattr(self._canvas, "_host", None) if self._real_screen else None
        if host is None:
            mutate()
        else:
            try:
                host.call(mutate)
            except Exception:
                # The canvas closed under us (xnano raises): paint the frame
                # here instead, the way an offscreen canvas is painted, so it
                # still lands.
                mutate()
        # A live canvas redraws itself on its own loop; asking it to render here
        # would draw twice per frame. Offscreen, this IS the presentation.
        if not self._real_screen:
            self.canvas.render()

    def _drop_stale_placements(self) -> None:
        """Remove the placements this frame did NOT paint."""

        stale = [key for key in self._rows if self._row_marks.get(key) != self._frame_marks]
        for key in stale:
            placement = self._rows.pop(key)
            placement.remove()
            self._placements = [item for item in self._placements if item is not placement]

    def render_widget(self, widget: Any, area: Rect) -> None:
        """Paint a ``Paragraph``/``Text`` into ``area``, one write per row.

        The style chain is pyratatui's: the span's own style wins, then the
        line's, then the text block's, modifiers unioning across the three. The
        widget style is not painted as a rect fill — every line the TUI hands
        over is already padded edge to edge, and that padding is what carries
        the row's background.
        """

        if area.width <= 0 or area.height <= 0:
            return
        text = _widget_text(widget)
        alignment = _widget_alignment(widget, text)
        skip_rows = _widget_scroll_y(widget)
        skip_cells = _widget_scroll_x(widget)
        for offset, line in enumerate(text.lines):
            if offset < skip_rows:
                continue
            row = offset - skip_rows
            if row >= area.height:
                break
            pieces = _effective_pieces(line, text.style)
            if skip_cells:
                pieces = _drop_cells(pieces, skip_cells)
            if not pieces:
                continue
            start = _alignment_offset(alignment, _pieces_width(pieces), area.width)
            self._write(_styled(pieces), area.x + start, area.y + row, area.width - start)

    def _write(self, content: Any, x: int, y: int, width: int) -> None:
        """One styled row at ``(x, y)``, clipped to ``width`` cells.

        The row's placement is REUSED when the same cell and width was painted
        before, and only its text is replaced. That is what lets the canvas
        diff: a fresh placement is a new object, so xnano repaints every one of
        its cells, while a reused one whose text compares equal emits nothing.
        Measured on a pty, recreate-every-frame cost ~4 kB per frame for a
        120x32 screen — a full repaint 60 times a second, and the input band
        visibly flickered; reuse costs ~0.5 kB.
        """

        if y < 0 or y >= self._height or x >= self._width or width <= 0:
            return
        canvas = self.canvas
        key = (x, y, width)
        self._row_marks[key] = self._frame_marks
        placement = self._rows.get(key)
        if placement is None:
            placement = canvas.write(content, x=x, y=y, width=width, height=1, edges="clip")
            self._rows[key] = placement
            self._placements.append(placement)
            return
        try:
            placement.text = content
        except Exception:
            # The placement died under us (a swapped canvas, a closed screen):
            # forget it and paint the row again from scratch.
            self._rows.pop(key, None)
            self._placements = [item for item in self._placements if item is not placement]
            self._write(content, x, y, width)

    def _remove_placements(self) -> None:
        for placement in self._placements:
            placement.remove()
        self._placements = []
        self._rows.clear()
        self._row_marks.clear()

    # ── screen-wide operations ──────────────────────────────────────────────
    def force_full_repaint(self) -> None:
        """Drop every placement so the next ``draw`` repaints the whole frame.

        The canvas diffs a frame against the placements the previous frame left
        behind, so a placement whose text compares equal emits nothing — exactly
        right for an unchanged tick, and exactly wrong when the CELLS UNDER
        those placements are no longer what the placement says: a stray stderr
        write, a hard-copy, or any other paint this app did not make. The reuse
        memo (``_rows`` / ``_row_marks``) would keep that diff alive, so both
        are cleared here and the next ``draw`` recreates every placement from
        scratch — the full clear+redraw of the alt screen, on this substrate.

        ``_last_area`` is left alone deliberately: the canvas really is that
        size, and ``draw``'s own resize branch would only repeat this clear.

        The removal follows ``draw``'s serialization (``host.call``): on a real
        screen xnano's loop must not compose a frame while the placements are
        half removed. Unlike ``draw`` there is no repaint in the same step —
        that is the next ``draw``'s job — so the window the removal opens is
        covered by the CANVAS background (``screen.color.bg``), which the theme
        sets and which is what any compose in the gap paints the uncovered cells
        with: themed, never the terminal default. A canvas with no host, or a
        call that fails because the canvas closed under us, removes inline —
        the way a headless canvas always does.
        """

        def strip() -> None:
            self._remove_placements()

        host = getattr(self._canvas, "_host", None) if self._real_screen else None
        if host is None:
            strip()
        else:
            try:
                host.call(strip)
            except Exception:
                strip()
        if not self._real_screen:
            self.canvas.render()

    def clear(self) -> None:
        """Erase everything painted so far."""

        self._remove_placements()
        if not self._real_screen:
            self.canvas.render()

    def hide_cursor(self) -> None:
        """Hide the caret for the next frame."""

        self._cursor_visible = False
        # Forgetting the cell is what makes the next `move_cursor` write again:
        # hiding is the one transition where xnano's state moved out from under
        # the memo, so a later move to the SAME cell must not be skipped.
        self._cursor_cell = None
        self._set_cursor_visible(False)

    def show_cursor(self) -> None:
        """Show the caret again."""

        self._cursor_visible = True
        # Showing after a hide has to write again, so the memo is cleared here
        # exactly as `hide_cursor` clears it.
        self._cursor_cell = None
        self._set_cursor_visible(True)

    def move_cursor(self, x: int, y: int) -> None:
        """Put the caret on cell ``(x, y)``, in the canvas's own coordinates.

        This is xnano's cursor, not an escape sequence: a canvas on the screen
        re-asserts its cursor on every frame it draws, so a raw
        ``ESC[row;colH`` written between frames is undone by the next one. The
        app hands the cell over and xnano keeps it there.

        The caret also names its SHAPE. xnano's ``shape=None`` means "keep the
        user's own shape", and a cursor with a position but no shape emits no
        ``DECSCUSR`` at all — measured on a pty, not one ``ESC[N q`` in a whole
        session of typing — so the caret was drawn in whatever the terminal was
        set to. That is what the owner read as "no cursor": the position was
        right (``?25h`` and the CUP both landed in the input band,
        probe-verified); only the shape was left to the terminal. A blinking
        bar is what a text field shows, and re-asserting it per frame is free
        because xnano emits ``DECSCUSR`` only when the value changed.

        A shape is used rather than ``cursor.follow``: follow ties the caret to
        a placement and loses it when that placement is removed, while the app
        recomputes the cell from the live layout every frame. Assigning
        ``position`` also clears whatever follow xnano had (``Cursor.position``
        sets ``_cursor_follow = None``), so our position is the one that wins.
        """

        canvas = self._canvas
        if canvas is None or getattr(canvas, "is_closed", False):
            return
        # `_cursor_cell` remembers what was last WRITTEN, not merely where the
        # caret is: assigning `position` on every tick makes xnano advance a
        # frame each time (measured on a pty: 173 frames and 5.3% of a core over
        # 3 idle seconds, against 0 frames for an untouched canvas). Writing
        # only on a change keeps the caret where it is at no cost, and the
        # first call after a blink/shape reset still lands because `None`
        # never compares equal.
        cell = (max(0, int(x)), max(0, int(y)))
        if cell == self._cursor_cell:
            self._cursor_visible = True
            return
        with _suppressed():
            cursor = canvas.screen.cursor
            cursor.position = cell
            cursor.shape = _CARET_SHAPE
            cursor.is_blinking = _CARET_BLINKING
            cursor.is_visible = True
        self._cursor_cell = cell
        self._cursor_visible = True

    def _set_cursor_visible(self, visible: bool) -> None:
        """Set the xnano cursor's visibility, tolerating a closed canvas."""

        canvas = self._canvas
        if canvas is None or getattr(canvas, "is_closed", False):
            return
        with _suppressed():
            canvas.screen.cursor.is_visible = visible

    def restore(self) -> None:
        """Release the canvas; a no-op when it was never created.

        On the real screen this is what leaves the alternative screen: closing
        the canvas makes xnano emit ``?1049l`` (and turn the input reporting
        back off) exactly once, on the same thread that opened it.
        """

        self._placements = []
        canvas, self._canvas = self._canvas, None
        self._opened = False
        if canvas is not None and not canvas.is_closed:
            # xnano's close() emits its reset blob (which contains DECSTR,
            # ``ESC[!p``) BEFORE the alt-screen leave. On Konsole a DECSTR
            # issued while the alt screen is active resets the saved
            # normal-screen state, so the leave then restores a BLANK screen —
            # the shell history the user had before the TUI is wiped. We
            # therefore discard xnano's close output (fd 1 -> /dev/null for the
            # duration) and emit our OWN restore below: a single leave FIRST,
            # then the mode/reset blob, so the DECSTR lands on the normal
            # screen where it is harmless and the saved screen survives.
            saved_fd = _suppress_stdout()
            try:
                with _suppressed():
                    canvas.close()
            finally:
                _restore_stdout(saved_fd)
            if self._real_screen:
                _write_screen(_LEAVE_ALT_SCREEN + _TERMINAL_RESET)
        # AFTER the canvas closed: xnano's leave sequences travel through the
        # tap, so giving fd 1 back first would send them into the pty instead.
        tap, self._tap = self._tap, None
        if tap is not None:
            with _suppressed():
                tap.close()

    @property
    def is_open(self) -> bool:
        """Whether ``__enter__`` claimed the screen (the app's leave-owns-it flag)."""

        return self._opened

    # ── what the tests read ─────────────────────────────────────────────────
    def output_text(self) -> str:
        """The painted screen as plain text, rows joined by ``\\n``."""

        return self.canvas.screen.output.text

    def output_lines(self) -> list[str]:
        """The painted screen as one string per row."""

        return list(self.canvas.screen.output.lines())

    def output_ansi(self) -> str:
        """The painted screen with escape sequences — what a pty receives."""

        return self.canvas.screen.output.ansi

    def __str__(self) -> str:
        if self._real_screen:
            mode = "real"
        else:
            mode = "inline" if self._inline_height is not None else "headless"
        area = self.area()
        return f"Terminal({mode}, {area.width}x{area.height})"

    def __repr__(self) -> str:
        return str(self)


def _suppressed() -> Any:
    """``contextlib.suppress(Exception)``, so a dead terminal cannot raise."""

    return contextlib.suppress(Exception)


def _widget_text(widget: Any) -> Text:
    """The ``Text`` block a paintable widget carries."""

    if isinstance(widget, Paragraph):
        return widget.text
    if isinstance(widget, Text):
        return widget
    raise TypeError(f"render_widget cannot paint {type(widget).__name__}")


def _widget_alignment(widget: Any, text: Text) -> str:
    """The paragraph's alignment when it has one, else the text block's."""

    if isinstance(widget, Paragraph):
        return widget.alignment_or_text
    return text.alignment


def _widget_scroll_y(widget: Any) -> int:
    return widget.scroll_y if isinstance(widget, Paragraph) else 0


def _widget_scroll_x(widget: Any) -> int:
    return widget.scroll_x if isinstance(widget, Paragraph) else 0


def _effective_pieces(line: Line, text_style: Style | None) -> list[tuple[str, Style]]:
    """A line's runs with the line and text styles patched UNDER each span's."""

    pieces: list[tuple[str, Style]] = []
    for span in line.spans:
        if not span.content:
            continue
        style = span.style or Style()
        if line.style is not None:
            style = line.style.patch(style)
        if text_style is not None:
            style = text_style.patch(style)
        pieces.append((span.content, style))
    return pieces


def _pieces_width(pieces: Iterable[tuple[str, Style]]) -> int:
    """The cells a run list occupies."""

    return sum(cell_len(content) for content, _style in pieces)


def _drop_cells(pieces: list[tuple[str, Style]], cells: int) -> list[tuple[str, Style]]:
    """The run list without its first ``cells`` columns."""

    out: list[tuple[str, Style]] = []
    remaining = int(cells)
    for content, style in pieces:
        if remaining <= 0:
            out.append((content, style))
            continue
        width = cell_len(content)
        if width <= remaining:
            remaining -= width
            continue
        head = ""
        for char in content:
            if remaining > 0:
                remaining -= cell_len(char)
                continue
            head += char
        if head:
            out.append((head, style))
    return out


def _alignment_offset(alignment: str, width: int, area_width: int) -> int:
    """The column that aligns ``width`` cells inside ``area_width``.

    pyratatui centers with ``area_width // 2 - width // 2`` (not
    ``(area_width - width) // 2``): the two differ by one cell when both are odd,
    and a probe of the real terminal shows it uses the halved form.
    """

    if alignment == "center":
        return max(0, area_width // 2 - width // 2)
    if alignment == "right":
        return max(0, area_width - width)
    return 0


def _styled(pieces: Sequence[tuple[str, Style]]) -> xstyles.StyledText:
    """Styled runs as the value xnano writes."""

    return xstyles.StyledText(
        [xstyles.TextSpan(content, style=style.to_xnano()) for content, style in pieces]
    )


# ─── the single-line editor ─────────────────────────────────────────────────


class PromptStatus(enum.Enum):
    """The three states of a :class:`TextState` (pyratatui's ``PromptStatus``)."""

    Pending = "pending"
    Complete = "complete"
    Aborted = "aborted"

    def __str__(self) -> str:
        return f"PromptStatus.{self.name}"

    __repr__ = __str__


class TextState:
    """A single-line readline editor: the buffer, the caret and its edit keys.

    ``TextInputModal`` and the command palette drive one of these with the app's
    duck-typed :class:`~.input.Key`, and the modal tests are its specification:
    type, move, Ctrl+K, Enter completes, Esc/Ctrl+C aborts, and after either the
    editor consumes nothing until ``reset_status``.

    It is our own rather than ``xnano_core.TextEditor``: that editor's
    ``handle_key`` takes an ``xnano_core.KeyEvent``, which cannot be instantiated
    from Python, so a duck-typed key could never reach it. The behaviour below
    was read off pyratatui's ``TextState`` one chord at a time.

    The named keys come before the ctrl CHORDS, and a named key's modifiers
    count: Shift turns Left/Right/Home/End into a selection gesture, Ctrl
    turns an arrow into a word jump and a deletion into a word deletion. The
    selection — the span between the anchor and the caret — is what the next
    typed character, paste or deletion acts on.
    """

    __slots__ = ("_anchor", "_cursor", "_focused", "_status", "_value")

    def __init__(self, initial: str = "") -> None:
        self._value = str(initial)
        self._cursor = len(self._value)
        self._status = PromptStatus.Pending
        self._focused = False
        self._anchor: int | None = None

    # ── focus ───────────────────────────────────────────────────────────────
    def focus(self) -> None:
        """Mark the editor focused (the caret shows)."""

        self._focused = True

    def blur(self) -> None:
        """Mark the editor unfocused."""

        self._focused = False

    @property
    def is_focused(self) -> bool:
        """Whether :meth:`focus` was the last of the pair called."""

        return self._focused

    # ── buffer ──────────────────────────────────────────────────────────────
    def value(self) -> str:
        """The current buffer."""

        return self._value

    def set_value(self, value: str) -> None:
        """Replace the buffer, caret at its end; the status is untouched."""

        self._value = str(value)
        self._cursor = len(self._value)
        self._anchor = None

    @property
    def cursor_pos(self) -> int:
        """The caret's offset, in characters."""

        return self._cursor

    def clear_input(self) -> None:
        """Empty the buffer, keeping the status and the focus."""

        self._value = ""
        self._cursor = 0
        self._anchor = None

    # ── selection ───────────────────────────────────────────────────────────
    @property
    def selection(self) -> tuple[int, int] | None:
        """The selected span as a sorted ``(start, end)``, or ``None``.

        The selection lives between the anchor (where the gesture began) and
        the caret; a gesture that returned to its anchor has selected nothing.
        """

        if self._anchor is None or self._anchor == self._cursor:
            return None
        return (min(self._anchor, self._cursor), max(self._anchor, self._cursor))

    @property
    def selected_text(self) -> str:
        """What :attr:`selection` covers — ``""`` when nothing is selected."""

        span = self.selection
        if span is None:
            return ""
        return self._value[span[0] : span[1]]

    def select_all(self) -> None:
        """Ctrl+A: select the whole line, caret at its end."""

        self._anchor = 0
        self._cursor = len(self._value)

    def clear_selection(self) -> None:
        """Collapse the selection onto the caret, leaving the text untouched."""

        self._anchor = None

    # ── status ──────────────────────────────────────────────────────────────
    @property
    def status(self) -> PromptStatus:
        """Where the line stands: pending, complete or aborted."""

        return self._status

    def is_pending(self) -> bool:
        return self._status is PromptStatus.Pending

    def is_complete(self) -> bool:
        return self._status is PromptStatus.Complete

    def is_aborted(self) -> bool:
        return self._status is PromptStatus.Aborted

    def reset_status(self) -> None:
        """Back to ``Pending``; the buffer and the caret stay where they are."""

        self._status = PromptStatus.Pending

    def reset(self) -> None:
        """Empty the buffer and go back to ``Pending``."""

        self._value = ""
        self._cursor = 0
        self._anchor = None
        self._status = PromptStatus.Pending

    # ── input ───────────────────────────────────────────────────────────────
    def handle_key(self, key: Any) -> bool:
        """Edit by one key; returns whether the editor consumed it.

        A completed or aborted editor consumes nothing — the modal has already
        dismissed, so the next keystroke belongs to the screen underneath.
        """

        if self._status is not PromptStatus.Pending:
            return False
        code = str(getattr(key, "code", ""))
        if code == "Enter":
            self._status = PromptStatus.Complete
            return True
        if code == "Esc":
            self._status = PromptStatus.Aborted
            return True
        ctrl = bool(getattr(key, "ctrl", False))
        shift = bool(getattr(key, "shift", False))
        edit = _NAMED_EDITS.get(code)
        if edit is not None:
            edit(self, ctrl=ctrl, shift=shift)
            return True
        if ctrl:
            return self._handle_ctrl(code)
        if len(code) == 1 and code.isprintable() and not bool(getattr(key, "alt", False)):
            self._insert(code)
            return True
        return False

    def _handle_ctrl(self, code: str) -> bool:
        """The readline chords; anything else is not ours (and not consumed)."""

        if code == "c":
            self._status = PromptStatus.Aborted
            return True
        edit = _CTRL_EDITS.get(code)
        if edit is None:
            return False
        edit(self)
        return True

    # ── paste ───────────────────────────────────────────────────────────────
    def insert_text(self, text: str) -> bool:
        """Paste ``text`` at the caret; returns whether it was consumed.

        Only a pending editor takes it. The text is made single-line first —
        ``\\r\\n`` is folded to ``\\n``, then every ``\\n`` and lone ``\\r`` becomes a
        space and every tab four spaces — and a selection is REPLACED by what
        comes in, the caret landing at the end of the pasted run.
        """

        if self._status is not PromptStatus.Pending:
            return False
        text = text.replace("\r\n", "\n").replace("\n", " ").replace("\r", " ")
        text = text.replace("\t", " " * 4)
        # `_insert` replaces the selection itself, and an empty paste still
        # counts as one: it removes the selection and adds nothing.
        self._insert(text)
        return True

    # ── the edit primitives ─────────────────────────────────────────────────
    def _insert(self, text: str) -> None:
        if self.selection is not None:
            self._delete_selection()
        self._value = self._value[: self._cursor] + text + self._value[self._cursor :]
        self._cursor += len(text)

    def _delete_selection(self) -> bool:
        """Remove the selection and put the caret at its start; ``False`` if none."""

        span = self.selection
        if span is None:
            return False
        start, end = span
        self._value = self._value[:start] + self._value[end :]
        self._cursor = start
        self._anchor = None
        return True

    def _set_caret(self, index: int, extend: bool = False) -> None:
        """Move the caret to ``index``, keeping the anchor only when ``extend``.

        ``extend`` plants the anchor where the caret stands NOW, so the first
        shifted movement of a gesture is what fixes its fixed end.
        """

        if extend:
            if self._anchor is None:
                self._anchor = self._cursor
        else:
            self._anchor = None
        self._cursor = max(0, min(index, len(self._value)))

    def _word_boundary(self, direction: int) -> int:
        """The caret offset one WORD away (``-1`` back, ``+1`` forward).

        The same rule ``_kill_word`` uses: skip the spaces, then the word.
        """

        index = self._cursor
        if direction < 0:
            while index > 0 and self._value[index - 1].isspace():
                index -= 1
            while index > 0 and not self._value[index - 1].isspace():
                index -= 1
            return index
        while index < len(self._value) and self._value[index].isspace():
            index += 1
        while index < len(self._value) and not self._value[index].isspace():
            index += 1
        return index

    def _left(self, ctrl: bool = False, shift: bool = False) -> None:
        self._set_caret(self._word_boundary(-1) if ctrl else self._cursor - 1, extend=shift)

    def _right(self, ctrl: bool = False, shift: bool = False) -> None:
        self._set_caret(self._word_boundary(1) if ctrl else self._cursor + 1, extend=shift)

    def _home(self, shift: bool = False) -> None:
        self._set_caret(0, extend=shift)

    def _end(self, shift: bool = False) -> None:
        self._set_caret(len(self._value), extend=shift)

    def _backspace(self, ctrl: bool = False) -> None:
        """Backspace: the selection when there is one, else one character back.

        Either way the anchor goes: a span planted by a shifted move that was
        clamped at the text's edge selected nothing, and keeping its anchor
        would leave a selection pointing past the new end of the text.
        """

        if self._delete_selection():
            return
        self._anchor = None
        if ctrl:
            self._kill_word()
            return
        if self._cursor > 0:
            self._value = self._value[: self._cursor - 1] + self._value[self._cursor :]
            self._cursor -= 1

    def _delete(self, ctrl: bool = False) -> None:
        """Delete: the selection when there is one, else one character forward.

        The anchor goes with it, for the reason ``_backspace`` gives.
        """

        if self._delete_selection():
            return
        self._anchor = None
        if ctrl:
            end = self._word_boundary(1)
            self._value = self._value[: self._cursor] + self._value[end :]
            return
        if self._cursor < len(self._value):
            self._value = self._value[: self._cursor] + self._value[self._cursor + 1 :]

    def _kill_to_end(self) -> None:
        self._value = self._value[: self._cursor]
        self._anchor = None

    def _kill_all(self) -> None:
        """Ctrl+U: pyratatui empties the WHOLE buffer, not just the left half."""

        self._value = ""
        self._cursor = 0
        self._anchor = None

    def _kill_word(self) -> None:
        """Ctrl+W / Ctrl+Backspace: drop the spaces, then the word before the caret.

        The anchor goes too, like every other edit that removes text — a stale
        one would leave a selection pointing past the new end of the text.
        """

        start = self._word_boundary(-1)
        self._value = self._value[:start] + self._value[self._cursor :]
        self._cursor = start
        self._anchor = None
    def __str__(self) -> str:
        return f"TextState(value={self._value!r}, cursor={self._cursor}, status={self._status})"

    def __repr__(self) -> str:
        return str(self)


_NAMED_EDITS: dict[str, Callable[..., None]] = {
    "Left": lambda state, ctrl=False, shift=False: state._left(ctrl=ctrl, shift=shift),
    "Right": lambda state, ctrl=False, shift=False: state._right(ctrl=ctrl, shift=shift),
    "Home": lambda state, ctrl=False, shift=False: state._home(shift=shift),
    "End": lambda state, ctrl=False, shift=False: state._end(shift=shift),
    "Backspace": lambda state, ctrl=False, shift=False: state._backspace(ctrl=ctrl),
    "Delete": lambda state, ctrl=False, shift=False: state._delete(ctrl=ctrl),
}
"""Named keys that edit, modifier-aware (``handle_key`` passes ``ctrl`` / ``shift``).

Any OTHER named key (Tab, F1, Up …) is not consumed.
"""

_CTRL_EDITS: dict[str, Callable[[TextState], None]] = {
    "a": lambda state: state._home(),
    "e": lambda state: state._end(),
    "b": lambda state: state._left(),
    "f": lambda state: state._right(),
    "h": lambda state: state._backspace(),
    "u": lambda state: state._kill_all(),
    "k": lambda state: state._kill_to_end(),
    "w": lambda state: state._kill_word(),
}
"""Ctrl chords, spelled exactly as pyratatui spells them (lowercase only)."""
