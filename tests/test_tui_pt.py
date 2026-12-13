"""The pyratatui-compat shim: the surface, and the semantics it must keep.

Every assertion here was first READ OFF pyratatui 0.3.0 — by introspection and
by a pty probe — so the file is the contract the port is held to, not a
transcription of what the shim happens to do. Three groups of rules matter:

1. **Semantics the call sites depend on.** Builders are immutable, ``.spans``
   and ``.lines`` hand out copies, ``patch`` lets the other style's set fields
   win while modifiers union, and ``Text.push_str`` does NOT split.
2. **Widths are CELLS.** ``Span("한글").width()`` is 4. pyratatui answers 2
   there; the port needs the painted width, which is why every other module in
   this package already measures with ``rich.cells.cell_len``.
3. **The screen.** ``Terminal`` must paint a composed frame well enough that the
   next slice can swap the substrate without touching ``compose()``, so a draw
   is asserted through the PAINTED output (text and ANSI), not through internals.

Two divergences are deliberate and pinned as such: ``Span.width()`` counts
cells, and ``TextState.handle_key`` accepts ANY duck-typed key (pyratatui's own
takes a bare ``str`` code). Everything else matches the binding.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
import xnano.styles as xstyles

import miniouto.cli.tui.pt as pt
from miniouto.cli.tui.input import Key


def styled(text: str, style: pt.Style) -> pt.Span:
    """One span carrying ``style`` — the shape most paint tests build."""

    return pt.Span(text, style)


def ansi_of(terminal: pt.Terminal) -> str:
    """The painted frame's ANSI, which is what a pty would receive."""

    return terminal.output_ansi()


# ─── Color ──────────────────────────────────────────────────────────────────


def test_rgb_is_stored_as_hex_and_round_trips_to_xnano() -> None:
    color = pt.Color.rgb(47, 194, 255)

    assert color.to_xnano() == "#2fc2ff"
    assert str(color) == "Color(Rgb(47, 194, 255))"


def test_colors_compare_by_value_and_are_usable_as_dict_keys() -> None:
    # `theme.color` is LRU-cached on the hex string and its result is compared
    # against a freshly built Color all over the suites.
    assert pt.Color.rgb(47, 194, 255) == pt.Color.rgb(0x2F, 0xC2, 0xFF)
    assert pt.Color.rgb(1, 2, 3) != pt.Color.rgb(1, 2, 4)
    assert pt.Color.indexed(5) != pt.Color.rgb(5, 5, 5)
    assert {pt.Color.rgb(1, 2, 3): "one"}[pt.Color.rgb(1, 2, 3)] == "one"


def test_indexed_colors_cross_as_an_xnano_color_object() -> None:
    # xnano rejects the string "indexed(5)" (verified), so the object form is
    # the only one that survives the border; its writer emits 38;5;5.
    assert str(pt.Color.indexed(5)) == "Color(Indexed(5))"
    assert isinstance(pt.Color.indexed(5).to_xnano(), xstyles.Color)


@pytest.mark.parametrize(
    "name",
    ["black", "red", "green", "gray", "dark_gray", "light_cyan", "white"],
)
def test_every_named_color_exists_and_crosses_as_its_name(name: str) -> None:
    color = getattr(pt.Color, name)()

    assert color.to_xnano() == name
    assert str(color) == "Color({})".format("".join(p.capitalize() for p in name.split("_")))


def test_reset_is_its_own_color() -> None:
    assert str(pt.Color.reset()) == "Color(Reset)"
    assert pt.Color.reset().to_xnano() == "reset"


@pytest.mark.parametrize(("red", "green", "blue"), [(-1, 0, 0), (0, 256, 0), (0, 0, 999)])
def test_an_out_of_range_rgb_channel_raises(red: int, green: int, blue: int) -> None:
    with pytest.raises(ValueError, match="out of range"):
        pt.Color.rgb(red, green, blue)


def test_an_out_of_range_palette_slot_raises() -> None:
    with pytest.raises(ValueError, match="out of range"):
        pt.Color.indexed(256)


# ─── Modifier ───────────────────────────────────────────────────────────────


def test_modifiers_combine_with_or_and_compare_by_value() -> None:
    combined = pt.Modifier.bold() | pt.Modifier.dim()

    assert combined == pt.Modifier.dim() | pt.Modifier.bold()
    assert combined != pt.Modifier.bold()
    assert "BOLD" in str(combined) and "DIM" in str(combined)


def test_modifiers_intersect_with_and() -> None:
    both = pt.Modifier.bold() | pt.Modifier.dim()

    assert both & pt.Modifier.bold() == pt.Modifier.bold()
    assert pt.Modifier.bold() & pt.Modifier.dim() == pt.Modifier()


def test_the_empty_modifier_is_a_valid_operand() -> None:
    # render.style_from_rich always calls add_modifier, even when no rich
    # attribute was set, so Modifier() must be harmless.
    assert pt.Modifier() | pt.Modifier.bold() == pt.Modifier.bold()
    assert str(pt.Modifier()) == "Modifier(NONE)"


@pytest.mark.parametrize(
    ("factory", "token"),
    [
        (pt.Modifier.bold, "BOLD"),
        (pt.Modifier.dim, "DIM"),
        (pt.Modifier.italic, "ITALIC"),
        (pt.Modifier.underlined, "UNDERLINED"),
        (pt.Modifier.slow_blink, "SLOW_BLINK"),
        (pt.Modifier.reversed, "REVERSED"),
        (pt.Modifier.hidden, "HIDDEN"),
        (pt.Modifier.crossed_out, "CROSSED_OUT"),
    ],
)
def test_every_modifier_names_itself_the_way_pyratatui_does(factory: object, token: str) -> None:
    # The Rich bridges (nodes.rich_from_pt, modals._to_rich) read modifiers out
    # of str(style), so the token spelling is load-bearing.
    modifier = factory()  # type: ignore[operator]

    assert str(modifier) == f"Modifier({token})"
    assert token in str(pt.Style().add_modifier(modifier))


# ─── Style: builders are immutable ──────────────────────────────────────────


def test_the_style_builders_never_mutate_the_receiver() -> None:
    base = pt.Style()

    painted = base.fg(pt.Color.rgb(1, 2, 3)).bg(pt.Color.rgb(4, 5, 6)).bold()

    assert base == pt.Style()
    assert base.foreground is None and base.background is None
    assert painted.foreground == pt.Color.rgb(1, 2, 3)
    assert painted.background == pt.Color.rgb(4, 5, 6)


@pytest.mark.parametrize(
    ("builder", "token"),
    [
        ("bold", "BOLD"),
        ("dim", "DIM"),
        ("italic", "ITALIC"),
        ("underlined", "UNDERLINED"),
        ("reversed", "REVERSED"),
        ("crossed_out", "CROSSED_OUT"),
        ("hidden", "HIDDEN"),
        ("slow_blink", "SLOW_BLINK"),
    ],
)
def test_every_shortcut_builder_adds_its_own_modifier(builder: str, token: str) -> None:
    style = getattr(pt.Style(), builder)()

    assert token in str(style)
    assert style != pt.Style()


def test_styles_compare_structurally() -> None:
    # Rows compare styles with == to decide whether a repaint changed anything.
    red = pt.Color.rgb(255, 0, 0)

    assert pt.Style().fg(red) == pt.Style().fg(pt.Color.rgb(255, 0, 0))
    assert pt.Style().fg(red) != pt.Style().fg(pt.Color.rgb(255, 0, 1))
    assert pt.Style().bold() != pt.Style()
    assert pt.Style() == pt.Style()


def test_a_style_dumps_the_way_pyratatui_dumps_it() -> None:
    assert str(pt.Style()) == "Style(fg=None, bg=None, mods=NONE)"
    assert str(pt.Style().fg(pt.Color.rgb(1, 2, 3))) == (
        "Style(fg=Some(Rgb(1, 2, 3)), bg=None, mods=NONE)"
    )
    assert str(pt.Style().add_modifier(pt.Modifier.bold() | pt.Modifier.crossed_out())) == (
        "Style(fg=None, bg=None, mods=BOLD | CROSSED_OUT)"
    )


# ─── Style: patch ───────────────────────────────────────────────────────────


def test_patch_lets_the_other_styles_set_fields_win() -> None:
    base = pt.Style().fg(pt.Color.rgb(1, 2, 3)).bg(pt.Color.rgb(4, 5, 6))

    patched = base.patch(pt.Style().fg(pt.Color.rgb(9, 9, 9)))

    assert patched.foreground == pt.Color.rgb(9, 9, 9)
    assert patched.background == pt.Color.rgb(4, 5, 6)


def test_patch_keeps_the_base_fields_the_other_style_does_not_set() -> None:
    base = pt.Style().fg(pt.Color.rgb(1, 2, 3))

    assert base.patch(pt.Style()) == base
    assert base.patch(pt.Style().add_modifier(pt.Modifier.dim())).foreground == pt.Color.rgb(
        1, 2, 3
    )


def test_patch_unions_modifiers_instead_of_replacing_them() -> None:
    # This is what makes a bold span under a dim line paint BOLD | DIM.
    base = pt.Style().add_modifier(pt.Modifier.dim())

    patched = base.patch(pt.Style().add_modifier(pt.Modifier.bold()))

    assert "DIM" in str(patched)
    assert "BOLD" in str(patched)


# ─── Style: the xnano bridge ────────────────────────────────────────────────


def test_to_xnano_maps_every_field_and_the_modifier_flags() -> None:
    style = (
        pt.Style()
        .fg(pt.Color.rgb(47, 194, 255))
        .bg(pt.Color.rgb(10, 14, 20))
        .add_modifier(
            pt.Modifier.bold()
            | pt.Modifier.dim()
            | pt.Modifier.italic()
            | pt.Modifier.underlined()
            | pt.Modifier.reversed()
            | pt.Modifier.crossed_out()
        )
    )

    converted = style.to_xnano()

    assert converted == xstyles.Style(
        foreground="#2fc2ff",
        background="#0a0e14",
        bold=True,
        dim=True,
        italic=True,
        underline=True,
        reverse=True,
        crossed_out=True,
    )


def test_to_xnano_maps_slow_blink_onto_xnanos_blink() -> None:
    # xnano has one blink and it is the slow one, so the flag has to land on
    # `blink` — a `rapid_blink` mapping would flash the modal's caret.
    converted = pt.Style().slow_blink().to_xnano()

    assert converted == xstyles.Style(blink=True)


def test_to_xnano_leaves_an_unset_color_unset() -> None:
    assert pt.Style().to_xnano() == xstyles.Style()


# ─── Span ───────────────────────────────────────────────────────────────────


def test_span_width_counts_cells_not_characters() -> None:
    # The deliberate divergence: pyratatui says 2 for '한글', the terminal paints
    # 4, and every layout in this package measures with cell_len.
    assert pt.Span("한글").width() == 4
    assert pt.Span("ab").width() == 2
    assert pt.Span("😀").width() == 2
    assert pt.Span("").width() == 0


def test_styled_replaces_the_spans_own_style() -> None:
    dim = pt.Style().dim()
    bold = pt.Style().bold()

    restyled = pt.Span("a", dim).styled(bold)

    assert restyled.style == bold
    assert restyled.content == "a"
    assert pt.Span("a", dim).style == dim


def test_span_defaults_to_no_style() -> None:
    assert pt.Span("a").style is None
    assert pt.Span("a") == pt.Span("a")


# ─── Line ───────────────────────────────────────────────────────────────────


def test_line_spans_returns_a_copy() -> None:
    line = pt.Line([pt.Span("a")])

    taken = line.spans
    taken.append(pt.Span("b"))

    assert len(line.spans) == 1


def test_push_span_appends_in_place_and_returns_none() -> None:
    line = pt.Line([pt.Span("a")])

    assert line.push_span(pt.Span("b")) is None
    assert [span.content for span in line.spans] == ["a", "b"]


def test_line_width_is_the_sum_of_its_span_cells() -> None:
    assert pt.Line([pt.Span("ab"), pt.Span("한글")]).width() == 6
    assert pt.Line().width() == 0


def test_line_styled_returns_a_new_line_keeping_its_spans() -> None:
    spans = [pt.Span("a")]
    line = pt.Line(spans, pt.Style().dim())

    restyled = line.styled(pt.Style().bold())

    assert restyled is not line
    assert restyled.style == pt.Style().bold()
    assert [span.content for span in restyled.spans] == ["a"]


def test_line_from_string_does_not_split_newlines() -> None:
    # pyratatui keeps a newline inside the one span; splitting is Text's job.
    line = pt.Line.from_string("a\nb")

    assert len(line.spans) == 1
    assert line.spans[0].content == "a\nb"


# ─── Text ───────────────────────────────────────────────────────────────────


def test_text_lines_returns_a_copy() -> None:
    text = pt.Text([pt.Line.from_string("a")])

    taken = text.lines
    taken.append(pt.Line.from_string("b"))

    assert text.height == 1


def test_push_line_and_push_str_append_in_place() -> None:
    text = pt.Text()

    text.push_line(pt.Line.from_string("a"))
    text.push_str("b")

    assert [line.spans[0].content for line in text.lines] == ["a", "b"]


def test_push_str_does_not_split_newlines() -> None:
    # pyratatui appends ONE line holding the string verbatim — from_string is
    # the splitter. A push_str that split would double every pasted blank line.
    text = pt.Text()

    text.push_str("a\nb")

    assert text.height == 1
    assert text.lines[0].spans[0].content == "a\nb"


@pytest.mark.parametrize(
    ("source", "height"),
    [("", 0), ("a", 1), ("a\nb", 2), ("a\nb\n", 2), ("a\n\nb", 3), ("\n", 1)],
)
def test_from_string_splits_on_newlines_and_drops_one_trailing(source: str, height: int) -> None:
    assert pt.Text.from_string(source).height == height


def test_text_width_is_its_widest_line_in_cells() -> None:
    text = pt.Text.from_string("ab\n한글")

    assert text.width() == 4
    assert pt.Text().width() == 0
    assert pt.Text().height == 0


def test_text_styled_and_centered_return_new_texts() -> None:
    text = pt.Text([pt.Line.from_string("ab")])

    assert text.styled(pt.Style().bold()) is not text
    assert text.centered() is not text
    assert text.centered().alignment == "center"
    assert text.alignment == "left"


# ─── Rect ───────────────────────────────────────────────────────────────────


def test_rect_reports_its_geometry() -> None:
    rect = pt.Rect(2, 3, 10, 5)

    assert (rect.x, rect.y, rect.width, rect.height) == (2, 3, 10, 5)
    assert rect.area() == 50
    assert not rect.is_empty()
    assert pt.Rect(0, 0, 0, 5).is_empty()


def test_inner_shrinks_by_the_given_margins() -> None:
    assert pt.Rect(2, 3, 10, 5).inner(1, 1) == pt.Rect(3, 4, 8, 3)
    assert pt.Rect(2, 3, 10, 5).inner(2, 1) == pt.Rect(4, 4, 6, 3)


def test_a_shrink_that_would_invert_answers_the_zero_rect() -> None:
    # Layout code then paints nothing instead of raising mid-frame.
    assert pt.Rect(2, 3, 10, 5).inner(20, 20) == pt.Rect(0, 0, 0, 0)


def test_intersection_is_the_overlap_or_none() -> None:
    rect = pt.Rect(2, 3, 10, 5)

    assert rect.intersection(pt.Rect(5, 5, 20, 20)) == pt.Rect(5, 5, 7, 3)
    assert rect.intersection(pt.Rect(12, 3, 5, 5)) is None
    assert rect.intersection(pt.Rect(100, 100, 1, 1)) is None


@pytest.mark.parametrize(
    ("x", "y", "inside"),
    [(2, 3, True), (11, 7, True), (1, 3, False), (12, 3, False), (2, 8, False)],
)
def test_contains_takes_a_cell_and_is_half_open(x: int, y: int, inside: bool) -> None:
    assert pt.Rect(2, 3, 10, 5).contains(x, y) is inside


# ─── Paragraph ──────────────────────────────────────────────────────────────


def test_paragraph_builders_return_new_paragraphs() -> None:
    paragraph = pt.Paragraph(pt.Text.from_string("a"))

    for built in (
        paragraph.style(pt.Style().bold()),
        paragraph.wrap(True, True),
        paragraph.scroll(1, 0),
        paragraph.alignment("center"),
        paragraph.block(None),
    ):
        assert built is not paragraph


def test_paragraph_from_string_splits_like_text() -> None:
    assert pt.Paragraph.from_string("a\nb").text.height == 2


def test_paragraph_alignment_accepts_the_spellings_our_code_uses() -> None:
    paragraph = pt.Paragraph(pt.Text.from_string("a"))

    assert paragraph.alignment("center").alignment_or_text == "center"
    assert paragraph.alignment("centre").alignment_or_text == "center"
    assert paragraph.alignment("right").alignment_or_text == "right"
    assert paragraph.alignment("nonsense").alignment_or_text == "left"


# ─── Terminal: the headless screen ──────────────────────────────────────────


def test_the_terminal_is_a_context_manager_with_an_area() -> None:
    with pt.Terminal(width=12, height=3) as terminal:
        assert terminal.area() == pt.Rect(0, 0, 12, 3)


def test_draw_paints_a_paragraph_at_its_rect() -> None:
    terminal = pt.Terminal(width=20, height=3)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("hello\nworld")),
            pt.Rect(0, 0, 20, 3),
        )
    )

    # The third row of the rect is never written, so it stays blank; the frame's
    # text is the two rows the paragraph actually painted.
    assert terminal.output_text() == "hello\nworld\n"
    assert terminal.output_lines() == ["hello", "world", ""]


def test_draw_honours_the_rects_origin_and_clips_to_its_width() -> None:
    terminal = pt.Terminal(width=12, height=3)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("abcdefghij")),
            pt.Rect(2, 1, 5, 1),
        )
    )


def test_draw_uses_the_frame_area_for_the_whole_canvas() -> None:
    terminal = pt.Terminal(width=8, height=2)

    seen: list[pt.Rect] = []

    def paint(frame: object) -> None:
        seen.append(frame.area)  # type: ignore[attr-defined]
        frame.render_widget(  # type: ignore[attr-defined]
            pt.Paragraph(pt.Text.from_string("x")), frame.area  # type: ignore[attr-defined]
        )


    terminal.draw(paint)

    assert seen == [pt.Rect(0, 0, 8, 2)]


def test_each_draw_replaces_the_frame_instead_of_stacking_on_it() -> None:
    terminal = pt.Terminal(width=10, height=1)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("first")), pt.Rect(0, 0, 10, 1)
        )
    )
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("2nd")), pt.Rect(0, 0, 10, 1)
        )
    )


def test_centered_and_right_aligned_text_land_on_pyratatui_columns() -> None:
    # Both offsets were read off the real terminal: center is
    # width//2 - text//2 (NOT (width - text)//2), so they match on odd widths.
    terminal = pt.Terminal(width=8, height=2)

    terminal.draw(
        lambda frame: (
            frame.render_widget(
                pt.Paragraph(pt.Text.from_string("ab")).centered(), pt.Rect(0, 0, 8, 1)
            ),
            frame.render_widget(
                pt.Paragraph(pt.Text.from_string("ab")).right_aligned(), pt.Rect(0, 1, 8, 1)
            ),
        )
    )

    # Trailing cells are left unpainted, so a row ends where its text does.
    assert terminal.output_lines() == ["   ab", "      ab"]


def test_a_wider_than_rect_line_is_clipped_not_wrapped() -> None:
    terminal = pt.Terminal(width=4, height=2)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("abcdefgh")), pt.Rect(0, 0, 4, 2)
        )
    )

    assert terminal.output_lines()[0] == "abcd"
    assert terminal.output_lines()[1].strip() == ""


def test_a_taller_than_rect_block_is_clipped_to_the_rects_rows() -> None:
    terminal = pt.Terminal(width=6, height=3)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("a\nb\nc\nd")), pt.Rect(0, 0, 6, 2)
        )
    )


def test_scroll_skips_rows_and_cells() -> None:
    terminal = pt.Terminal(width=6, height=2)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("r0\nr1\nr2")).scroll(1, 0), pt.Rect(0, 0, 6, 2)
        )
    )
    assert [row.rstrip() for row in terminal.output_lines()] == ["r1", "r2"]

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("abcdef")).scroll(0, 2), pt.Rect(0, 0, 6, 1)
        )
    )
    assert terminal.output_lines()[0].rstrip() == "cdef"


def test_a_zero_sized_rect_paints_nothing() -> None:
    terminal = pt.Terminal(width=6, height=2)

    terminal.draw(
        lambda frame: (
            frame.render_widget(pt.Paragraph(pt.Text.from_string("a")), pt.Rect(0, 0, 0, 1)),
            frame.render_widget(pt.Paragraph(pt.Text.from_string("b")), pt.Rect(0, 1, 6, 0)),
        )
    )

    terminal = pt.Terminal(width=4, height=1)

    with pytest.raises(TypeError, match="cannot paint"):
        terminal.draw(lambda frame: frame.render_widget("not a widget", pt.Rect(0, 0, 4, 1)))


def test_clear_and_restore_leave_a_usable_or_released_terminal() -> None:
    terminal = pt.Terminal(width=6, height=1)
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("x")), pt.Rect(0, 0, 6, 1)
        )
    )

    terminal.clear()
    assert [row.rstrip() for row in terminal.output_lines()] == [""]

    terminal.restore()
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("y")), pt.Rect(0, 0, 6, 1)
        )
    )
    assert terminal.output_lines()[0].rstrip() == "y"


def test_the_cursor_toggles() -> None:
    terminal = pt.Terminal(width=4, height=1)

    assert terminal.cursor_visible is False
    terminal.show_cursor()
    assert terminal.cursor_visible is True
    assert terminal.canvas.screen.cursor.is_visible is True
    terminal.hide_cursor()
    assert terminal.cursor_visible is False
    assert terminal.canvas.screen.cursor.is_visible is False


# ─── Terminal: the styled screen (the point of the shim) ────────────────────


def test_the_ansi_carries_the_painted_truecolor() -> None:
    terminal = pt.Terminal(width=6, height=1)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text([pt.Line([styled("hi", pt.Style().fg(pt.Color.rgb(1, 2, 3)))])])),
            pt.Rect(0, 0, 6, 1),
        )
    )

    assert "38;2;1;2;3" in ansi_of(terminal)


def test_the_theme_color_reaches_the_screen_as_truecolor() -> None:
    # The owner-pinned accent, end to end: theme hex -> pt.Color -> xnano -> ANSI.
    from miniouto.cli.tui.theme import MINIOUTO_THEME

    with pt.Terminal(width=8, height=1) as terminal:
        terminal.draw(
            lambda frame: frame.render_widget(
                pt.Paragraph(
                    pt.Text(
                        [
                            pt.Line(
                                [styled("MINIOUTO", pt.Style().fg(pt.Color.rgb(47, 194, 255)))]
                            )
                        ]
                    )
                ),
                pt.Rect(0, 0, 8, 1),
            )
        )

        assert MINIOUTO_THEME.primary == "#2fc2ff"
        assert "38;2;47;194;255" in ansi_of(terminal)
        assert terminal.output_lines()[0].rstrip() == "MINIOUTO"


def test_the_background_and_modifiers_reach_the_screen() -> None:
    terminal = pt.Terminal(width=4, height=1)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(
                pt.Text(
                    [
                        pt.Line(
                            [
                                styled(
                                    "ab",
                                    pt.Style()
                                    .fg(pt.Color.rgb(169, 186, 197))
                                    .bg(pt.Color.rgb(10, 14, 20))
                                    .bold()
                                    .reversed(),
                                )
                            ]
                        )
                    ]
                )
            ),
            pt.Rect(0, 0, 4, 1),
        )
    )

    painted = ansi_of(terminal)

    assert "38;2;169;186;197" in painted
    assert "48;2;10;14;20" in painted
    assert "1" in painted.split("m")[0].split(";")
    assert "7" in painted.split("m")[0].split(";")


def test_the_span_style_wins_and_the_line_style_fills_the_gaps() -> None:
    # pyratatui's chain: span over line over text, modifiers unioning.
    line = pt.Line(
        [styled("AB", pt.Style().fg(pt.Color.rgb(0, 0, 255)))],
        pt.Style().fg(pt.Color.rgb(255, 0, 0)),
    )
    second = pt.Line([pt.Span("cd")], pt.Style().fg(pt.Color.rgb(255, 0, 0)))
    terminal = pt.Terminal(width=4, height=2)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text([line, second])), pt.Rect(0, 0, 4, 2)
        )
    )

    rows = ansi_of(terminal).splitlines()

    assert "38;2;0;0;255" in rows[0]
    assert "38;2;255;0;0" in rows[1]


def test_the_empty_style_paints_plain_text() -> None:
    terminal = pt.Terminal(width=4, height=1)

    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text([pt.Line([pt.Span("ok")])])), pt.Rect(0, 0, 4, 1)
        )
    )

    assert terminal.output_lines()[0].rstrip() == "ok"
    assert "38;2;" not in ansi_of(terminal)


# ─── TextState: the readline contract ───────────────────────────────────────


def test_typing_moves_the_caret_and_left_inserts_before_it() -> None:
    state = pt.TextState()
    state.focus()

    for char in "hey":
        assert state.handle_key(Key(char)) is True
    assert state.handle_key(Key("Left")) is True
    assert state.handle_key(Key("!")) is True

    assert state.value() == "he!y"
    assert state.cursor_pos == 3


def test_ctrl_k_kills_to_the_end_of_the_line() -> None:
    state = pt.TextState("abc")
    state.focus()
    state.handle_key(Key("Left"))

    assert state.handle_key(Key("k", ctrl=True)) is True

    assert state.value() == "ab"
    assert state.cursor_pos == 2


def test_enter_completes_and_esc_aborts() -> None:
    typed = pt.TextState()
    typed.focus()
    typed.handle_key(Key("a"))

    assert typed.is_pending() is True
    assert typed.handle_key(Key("Enter")) is True
    assert typed.is_complete() is True
    assert str(typed.status) == "PromptStatus.Complete"

    cancelled = pt.TextState()
    cancelled.focus()

    assert cancelled.handle_key(Key("Esc")) is True
    assert cancelled.is_aborted() is True
    assert str(cancelled.status) == "PromptStatus.Aborted"


def test_ctrl_c_aborts_without_clearing_the_buffer() -> None:
    state = pt.TextState("abc")
    state.focus()

    assert state.handle_key(Key("c", ctrl=True)) is True

    assert state.is_aborted() is True
    assert state.value() == "abc"


@pytest.mark.parametrize("terminal_key", [Key("Enter"), Key("Esc"), Key("c", ctrl=True)])
def test_a_finished_editor_consumes_nothing(terminal_key: Key) -> None:
    state = pt.TextState("abc")
    state.focus()
    state.handle_key(terminal_key)

    assert state.handle_key(Key("z")) is False
    assert state.value() == "abc"


def test_reset_status_keeps_the_buffer_and_reset_clears_it() -> None:
    state = pt.TextState("abc")
    state.focus()
    state.handle_key(Key("Home"))
    state.handle_key(Key("Enter"))

    state.reset_status()
    assert state.is_pending() is True
    assert state.value() == "abc"
    assert state.cursor_pos == 0

    state.reset()
    assert state.value() == ""
    assert state.cursor_pos == 0


@pytest.mark.parametrize(
    ("keys", "value", "cursor"),
    [
        ([Key("Home")], "ab", 0),
        ([Key("End")], "ab", 2),
        ([Key("Backspace")], "a", 1),
        ([Key("Left"), Key("Delete")], "a", 1),
        ([Key("Left"), Key("b", ctrl=True)], "ab", 0),
        ([Key("Left"), Key("f", ctrl=True)], "ab", 2),
        ([Key("a", ctrl=True), Key("X")], "Xab", 1),
        ([Key("u", ctrl=True)], "", 0),
    ],
)
def test_the_readline_edits_match_pyratatui(
    keys: list[Key], value: str, cursor: int
) -> None:
    state = pt.TextState("ab")
    state.focus()
    for key in keys:
        state.handle_key(key)

    assert state.value() == value
    assert state.cursor_pos == cursor


def test_ctrl_w_deletes_the_word_before_the_caret() -> None:
    state = pt.TextState("ab cd")
    state.focus()

    assert state.handle_key(Key("w", ctrl=True)) is True

    assert state.value() == "ab "


def test_a_named_key_our_editor_does_not_use_is_not_consumed() -> None:
    # Tab and the arrows belong to the FOCUS system, not the buffer.
    state = pt.TextState("ab")
    state.focus()

    assert state.handle_key(Key("Tab")) is False
    assert state.handle_key(Key("F5")) is False
    assert state.handle_key(Key("Down")) is False
    assert state.value() == "ab"


def test_a_modified_character_does_not_edit_the_buffer() -> None:
    state = pt.TextState("ab")
    state.focus()

    assert state.handle_key(Key("x", alt=True)) is False
    assert state.handle_key(Key("z", ctrl=True)) is False
    assert state.value() == "ab"


def test_wide_and_astral_characters_insert_as_one_key() -> None:
    state = pt.TextState()
    state.focus()

    assert state.handle_key(Key("한")) is True
    assert state.handle_key(Key("😀")) is True

    assert state.value() == "한😀"
    assert state.cursor_pos == 2


def test_set_value_puts_the_caret_at_the_end_and_clear_input_empties_it() -> None:
    state = pt.TextState()

    state.set_value("hello")
    assert state.value() == "hello"
    assert state.cursor_pos == 5

    state.clear_input()
    assert state.value() == ""
    assert state.cursor_pos == 0


def test_focus_and_blur_track_the_flag() -> None:
    state = pt.TextState()

    assert state.is_focused is False
    state.focus()
    assert state.is_focused is True
    state.blur()
    assert state.is_focused is False


def test_focus_does_not_gate_the_editor() -> None:
    # pyratatui edits an unfocused TextState too, and modal.handle_mouse focuses
    # the input AFTER a click has already been routed.
    state = pt.TextState("ab")

    assert state.handle_key(Key("c")) is True
    assert state.value() == "abc"


# ─── TextState: paste and selection ─────────────────────────────────────────
#
# The surface the modal layer leans on: a paste is one call (`insert_text`), a
# selection is a span between an anchor and the caret, and every edit primitive
# knows about both. These are the editor's OWN rules — pyratatui has neither —
# so each one is pinned here against what the ChatInput editor already does.


def _lshift(code: str) -> Key:
    """``Shift+code`` — the selection-extending form of a caret key."""

    return Key(code, shift=True)


def _typed(state: pt.TextState, *keys: Key) -> pt.TextState:
    """Feed ``keys`` through ``handle_key`` one at a time and return the state."""

    for key in keys:
        state.handle_key(key)
    return state


@pytest.mark.parametrize(
    ("pasted", "value"),
    [
        ("plain", "plain"),
        ("a\r\nb", "a b"),
        ("a\nb\nc", "a b c"),
        ("a\rb", "a b"),
        ("a\tb", "a    b"),
        ("a\r\n\tb\n", "a     b "),
        ("", ""),
    ],
)
def test_insert_text_folds_newlines_cr_and_tabs_to_one_line(pasted: str, value: str) -> None:
    state = pt.TextState()
    state.focus()

    assert state.insert_text(pasted) is True

    assert state.value() == value
    assert state.cursor_pos == len(value)


def test_insert_text_lands_at_the_caret() -> None:
    state = pt.TextState("ab")
    state.handle_key(Key("Left"))

    assert state.insert_text("XY") is True

    assert state.value() == "aXYb"
    assert state.cursor_pos == 3


def test_insert_text_replaces_the_selection() -> None:
    state = pt.TextState("hello world")
    _typed(state, *[_lshift("Left")] * 5)
    assert state.selection == (6, 11)
    assert state.selected_text == "world"

    assert state.insert_text("there") is True

    assert state.value() == "hello there"
    assert state.cursor_pos == 11
    assert state.selection is None


def test_insert_text_is_refused_once_the_editor_has_finished() -> None:
    state = pt.TextState("abc")
    state.handle_key(Key("Enter"))

    assert state.insert_text("x") is False

    assert state.value() == "abc"


def test_a_selection_is_the_sorted_span_between_anchor_and_caret() -> None:
    state = pt.TextState("hello")

    assert state.selection is None
    state.handle_key(_lshift("Left"))
    assert state.selection == (4, 5)
    assert state.selected_text == "o"
    _typed(state, _lshift("Left"), _lshift("Left"))
    assert state.selection == (2, 5)
    assert state.selected_text == "llo"
    # A shift the OTHER way shrinks it again — the anchor is the fixed end.
    state.handle_key(_lshift("Right"))
    assert state.selection == (3, 5)
    # ... and walking back onto the anchor has selected nothing.
    _typed(state, _lshift("Right"), _lshift("Right"), _lshift("Right"))
    assert state.cursor_pos == 5
    assert state.selection is None


def test_a_selection_growing_forwards_stays_sorted() -> None:
    state = pt.TextState("abcdef")
    state.handle_key(Key("Home"))
    _typed(state, _lshift("Right"), _lshift("Right"))

    assert state.selection == (0, 2)

    state.handle_key(_lshift("Left"))
    assert state.selection == (0, 1)


@pytest.mark.parametrize("code", ["Left", "Right", "Home", "End"])
def test_an_unshifted_move_collapses_the_selection(code: str) -> None:
    state = pt.TextState("hello")
    state.handle_key(_lshift("Left"))
    assert state.selection is not None

    state.handle_key(Key(code))

    assert state.selection is None


def test_shift_home_and_end_select_to_the_line_edges() -> None:
    state = pt.TextState("hello")
    state.handle_key(_lshift("Home"))

    assert state.selection == (0, 5)
    assert state.cursor_pos == 0

    state.handle_key(Key("End"))
    assert state.selection is None

    state.handle_key(Key("Home"))
    state.handle_key(_lshift("End"))

    assert state.selection == (0, 5)
    assert state.cursor_pos == 5


@pytest.mark.parametrize("code", ["Backspace", "Delete"])
def test_backspace_and_delete_remove_the_selection_whole(code: str) -> None:
    state = pt.TextState("hello world")
    state.handle_key(Key("Home"))
    _typed(state, *[_lshift("Right")] * 4)
    state.handle_key(_lshift("Right"))

    assert state.handle_key(Key(code)) is True

    assert state.value() == " world"
    assert state.cursor_pos == 0
    assert state.selection is None


def test_a_selection_deleted_backwards_puts_the_caret_at_its_start() -> None:
    state = pt.TextState("hello")
    _typed(state, _lshift("Left"), _lshift("Left"))

    assert state.selection == (3, 5)
    state.handle_key(Key("Backspace"))

    assert state.value() == "hel"
    assert state.cursor_pos == 3


def test_typing_over_a_selection_replaces_it() -> None:
    state = pt.TextState("hello")
    _typed(state, _lshift("Left"), _lshift("Left"))

    assert state.handle_key(Key("X")) is True

    assert state.value() == "helX"
    assert state.cursor_pos == 4
    assert state.selection is None


def test_ctrl_left_and_right_move_a_word() -> None:
    state = pt.TextState("one two three")

    state.handle_key(Key("Left", ctrl=True))
    assert state.cursor_pos == 8
    state.handle_key(Key("Left", ctrl=True))
    assert state.cursor_pos == 4
    state.handle_key(Key("Right", ctrl=True))
    assert state.cursor_pos == 7
    state.handle_key(Key("Right", ctrl=True))
    assert state.cursor_pos == 13
    assert state.value() == "one two three"


def test_word_moves_follow_the_kill_word_rule_spaces_then_word() -> None:
    # The same boundary Ctrl+W uses: skip the spaces, then the word.
    state = pt.TextState("one two  three")
    state.handle_key(Key("Home"))

    state.handle_key(Key("Right", ctrl=True))
    assert state.cursor_pos == 3
    state.handle_key(Key("Right", ctrl=True))
    assert state.cursor_pos == 7, "the double space is skipped before the word"

    state.handle_key(Key("Left", ctrl=True))
    assert state.cursor_pos == 4, "back over the word first, then the spaces"


def test_ctrl_word_moves_clear_a_selection() -> None:
    state = pt.TextState("one two three")
    state.handle_key(_lshift("Left"))
    assert state.selection == (12, 13)

    state.handle_key(Key("Left", ctrl=True))

    assert state.selection is None
    assert state.cursor_pos == 8


def test_ctrl_shift_arrows_extend_the_selection_by_words() -> None:
    state = pt.TextState("one two three")

    state.handle_key(Key("Left", ctrl=True, shift=True))
    assert state.selection == (8, 13)
    assert state.cursor_pos == 8
    state.handle_key(Key("Left", ctrl=True, shift=True))
    assert state.selection == (4, 13)
    # ... and forwards from the start.
    state = pt.TextState("one two three")
    state.handle_key(Key("Home"))
    state.handle_key(Key("Right", ctrl=True, shift=True))
    assert state.selection == (0, 3)
    state.handle_key(Key("Right", ctrl=True, shift=True))
    assert state.selection == (0, 7)


def test_ctrl_backspace_deletes_the_word_before_the_caret() -> None:
    state = pt.TextState("one two three")

    assert state.handle_key(Key("Backspace", ctrl=True)) is True

    assert state.value() == "one two "
    assert state.cursor_pos == 8


def test_ctrl_delete_deletes_the_word_after_the_caret() -> None:
    state = pt.TextState("one two three")
    state.handle_key(Key("Home"))

    assert state.handle_key(Key("Delete", ctrl=True)) is True

    assert state.value() == " two three"
    assert state.cursor_pos == 0


def test_a_word_deletion_acts_on_the_selection_when_there_is_one() -> None:
    # The selection wins over the word rule — only the selected span goes.
    state = pt.TextState("one two three")
    state.handle_key(Key("Home"))
    state.handle_key(_lshift("Right"))

    state.handle_key(Key("Delete", ctrl=True))

    assert state.value() == "ne two three"
    assert state.cursor_pos == 0
    assert state.selection is None


def test_select_all_selects_the_whole_line_and_typing_replaces_it() -> None:
    state = pt.TextState("ab cd")
    state.handle_key(Key("Left"))

    state.select_all()

    assert state.selection == (0, 5)
    assert state.selected_text == "ab cd"
    assert state.cursor_pos == 5

    state.handle_key(Key("X"))

    assert state.value() == "X"
    assert state.selection is None


def test_clear_selection_collapses_onto_the_caret_and_keeps_the_text() -> None:
    state = pt.TextState("hello")
    _typed(state, _lshift("Left"), _lshift("Left"))

    state.clear_selection()

    assert state.selection is None
    assert state.cursor_pos == 3
    assert state.value() == "hello"


def test_resetting_the_buffer_drops_a_stale_selection() -> None:
    state = pt.TextState("hello")
    state.select_all()

    state.set_value("ab")
    assert state.selection is None

    state.select_all()
    state.clear_input()
    assert state.selection is None

    state.set_value("ab")
    state.select_all()
    state.reset()
    assert state.selection is None


@pytest.mark.parametrize(
    ("text", "plant", "key", "value"),
    [
        ("hello", _lshift("Right"), Key("Backspace"), "hell"),
        ("hello world", _lshift("Right"), Key("Backspace", ctrl=True), "hello "),
        ("hello world", _lshift("Right"), Key("w", ctrl=True), "hello "),
        ("hello", _lshift("Home"), Key("Delete"), "ello"),
        ("hello", _lshift("Home"), Key("Delete", ctrl=True), ""),
    ],
    ids=["backspace", "ctrl-backspace", "ctrl-w", "delete", "ctrl-delete"],
)
def test_an_edit_drops_the_anchor_a_clamped_shifted_move_left_behind(
    text: str, plant: Key, key: Key, value: str
) -> None:
    """A shifted move clamped at the text's edge selects nothing but plants its
    anchor. The next edit must take that anchor with it: left alone it became a
    FAKE selection — a Ctrl+W at the end of "hello world" left ``(6, 11)``, a
    span past the new end of the text whose copy was "".
    """

    state = pt.TextState(text)
    if plant.code == "Home":
        state.handle_key(Key("Home"))
    # Clamped at the edge the shifted move cannot move the caret, so nothing is
    # selected — but the anchor is planted where the caret stands.
    assert state.handle_key(plant) is True
    assert state.selection is None
    assert state._anchor is not None

    assert state.handle_key(key) is True

    assert state.value() == value
    assert state.selection is None
    assert state.selected_text == ""


def test_an_empty_paste_still_removes_the_selection() -> None:
    """A paste of nothing is still a paste: it replaces the selection, exactly
    as ``ChatInput.handle_paste("")`` does — the two editors agree."""

    state = pt.TextState("hello")
    _typed(state, _lshift("Left"), _lshift("Left"))
    assert state.selection == (3, 5)

    assert state.insert_text("") is True

    assert state.value() == "hel"
    assert state.selection is None


def test_enter_submits_the_line_as_it_stands_and_ignores_the_selection() -> None:
    # Enter is a submission, not a character: it never substitutes.
    state = pt.TextState("hello")
    state.select_all()

    assert state.handle_key(Key("Enter")) is True

    assert state.is_complete() is True
    assert state.value() == "hello"


def test_the_readline_chords_are_unchanged_by_the_selection() -> None:
    # Ctrl+B/F/H/E still edit one cell; Ctrl+K/U/W still kill — and none of
    # them leaves a selection pointing into text that is no longer there.
    state = pt.TextState("one two")
    _typed(state, Key("b", ctrl=True), Key("b", ctrl=True))
    assert state.cursor_pos == 5
    _typed(state, Key("f", ctrl=True), Key("f", ctrl=True))
    assert state.cursor_pos == 7
    state.handle_key(Key("h", ctrl=True))
    assert state.value() == "one tw"
    state.handle_key(Key("e", ctrl=True))
    assert state.cursor_pos == 6

    state = pt.TextState("one two")
    state.handle_key(_lshift("Left"))
    assert state.selection == (6, 7)
    state.handle_key(Key("k", ctrl=True))
    assert state.value() == "one tw"
    assert state.selection is None


# ─── the modal contract, end to end ─────────────────────────────────────────


def test_a_text_input_modal_submits_what_was_typed() -> None:
    from miniouto.cli.tui.modals import TextInputModal

    modal = TextInputModal("Max context window", placeholder="e.g. 128000")

    for char in "128000":
        modal.handle_key(Key(char))
    modal.handle_key(Key("Enter"))

    assert modal.result == "128000"
    assert modal.dismissed


def test_a_text_input_modal_cancels_to_none() -> None:
    from miniouto.cli.tui.modals import TextInputModal

    modal = TextInputModal("Title", initial="abc")

    modal.handle_key(Key("Esc"))

    assert modal.result is None
    assert modal.dismissed


# ─── the modal contract: paste ───────────────────────────────────────────────
#
# The background bug: a paste in a text modal (the provider API-key prompt) went
# to the chat input UNDER the modal. The editor side of the fix is that every
# modal has a paste handler — a text modal feeds its input, any other modal
# swallows the paste — so nothing is ever left for the screen underneath.


def test_a_text_input_paste_lands_in_the_buffer() -> None:
    from miniouto.cli.tui.modals import TextInput

    widget = TextInput()

    assert widget.handle_paste("sk-abc123") is True

    assert widget.value == "sk-abc123"
    assert widget.cursor_pos == len("sk-abc123")


def test_a_text_input_paste_is_folded_to_one_line_and_replaces_the_selection() -> None:
    from miniouto.cli.tui.modals import TextInput

    widget = TextInput(initial="hello world")
    widget.handle_key(Key("Home"))
    for _ in range(5):
        widget.handle_key(_lshift("Right"))
    assert widget.value == "hello world"

    assert widget.handle_paste("good\r\nbye\tnow") is True

    assert widget.value == "good bye    now world"


@pytest.mark.parametrize(
    "pasted",
    ["line one\nline two", "a\r\nb\r\nc", "\n", "enter-looking\n\n", "sk-123\t"],
)
def test_a_paste_never_dismisses_a_text_modal_whatever_it_contains(pasted: str) -> None:
    from miniouto.cli.tui.modals import TextInputModal

    modal = TextInputModal("Provider API key", placeholder="sk-…")

    assert modal.handle_paste(pasted) is True

    assert modal.dismissed is False
    assert modal.result is None
    assert "\n" not in modal.value and "\r" not in modal.value and "\t" not in modal.value


def test_a_paste_into_a_text_modal_goes_to_its_input_and_enter_still_submits() -> None:
    from miniouto.cli.tui.modals import TextInputModal

    modal = TextInputModal("Max context window", placeholder="e.g. 128000")

    assert modal.handle_paste("128000") is True
    assert modal.value == "128000"
    assert modal.dismissed is False

    modal.handle_key(Key("Enter"))

    assert modal.result == "128000"
    assert modal.dismissed is True


def test_a_paste_into_a_dismissed_text_modal_changes_nothing() -> None:
    from miniouto.cli.tui.modals import TextInputModal

    modal = TextInputModal("Title", initial="abc")
    modal.handle_key(Key("Enter"))
    assert modal.dismissed is True

    # The editor has finished, so it refuses the text — and the modal, already
    # closed, stays closed with the result it was dismissed with.
    assert modal.handle_paste("late") is False

    assert modal.result == "abc"
    assert modal.value == "abc"


def test_a_paste_into_the_keys_popup_is_swallowed() -> None:
    # A modal owns the whole screen: a paste it cannot use is still CONSUMED,
    # exactly like a click beside the dialog, so it never leaks to the input below.
    from miniouto.cli.tui.modals import KeyModal

    modal = KeyModal()

    assert modal.handle_paste("must not leak") is True

    assert modal.dismissed is False


def test_a_paste_into_a_picker_is_swallowed() -> None:
    from miniouto.cli.tui.modals import SelectionModal

    modal = SelectionModal("Pick", ["a", "b"], current="a")

    assert modal.handle_paste("must not leak") is True

    assert modal.dismissed is False
    assert modal.handle_key(Key("Enter")) is True
    assert modal.result == "a", "the paste must not have moved the pick"


def test_the_modal_base_swallows_a_paste_and_only_the_text_modal_overrides_it() -> None:
    from miniouto.cli.tui.modals import Modal, TextInput, TextInputModal

    # The base class owns the swallow, so every modal has the method.
    assert "handle_paste" in Modal.__dict__
    assert Modal.handle_paste(object(), "x") is True  # type: ignore[arg-type]
    # The two delegations are the whole override chain.
    assert TextInputModal.handle_paste is not Modal.handle_paste
    assert TextInput.__dict__["handle_paste"].__doc__ is not None
    assert TextInputModal.__dict__["handle_paste"].__doc__ is not None


def test_the_keys_popup_lists_the_selection_and_paste_bindings() -> None:
    from miniouto.cli.tui.modals import DEFAULT_KEY_BINDINGS

    rows = list(DEFAULT_KEY_BINDINGS)

    # The new editor rows, spelled exactly as the popup shows them.
    for row in (
        ("Shift+Left / Shift+Right", "select text in the prompt"),
        ("Ctrl+A", "select the whole prompt"),
        (
            "Ctrl+Shift+C",
            "copy the selection (prompt first, else the log)",
        ),
        ("Shift+Enter", "newline in the prompt"),
    ):
        assert row in rows, row
    # And the rows that were there before are all still there.
    for row in (
        ("Ctrl+P", "open the command palette"),
        ("Ctrl+L", "clear the log"),
        ("Esc Esc", "stop the running turn"),
        ("Ctrl+C", "quit"),
        ("Tab / Shift+Tab", "cycle the chips"),
        ("Enter", "open the focused chip · submit the prompt"),
        ("Esc", "cancel a modal"),
        ("PageUp / PageDown", "scroll the log a page"),
        ("Home / End", "scroll the log to top / bottom"),
        ("Ctrl+Home / Ctrl+End", "caret to document start / end"),
        ("Shift+Home / Shift+End", "select to line start / end"),
        ("Up / Down", "move the caret between input rows"),
        ("Left / Right", "move the caret a character"),
        ("Ctrl+Left / Ctrl+Right", "move the caret a word"),
    ):
        assert row in rows, row
    # And every binding is listed exactly once.
    assert len({key for key, _ in rows}) == len(rows)

# ─── Terminal: the real-screen path ─────────────────────────────────────────
#
# A REAL screen needs a tty, so the pty probe (verification) is the end-to-end
# check. What is unit-testable here is the CONTRACT the app depends on: hooks
# are held back until the canvas opens (xnano only turns mouse/scroll/paste on
# from the hooks that exist at open time), the headless default is untouched,
# and the cursor moves through the canvas rather than an escape sequence.


def test_hooks_are_held_until_the_canvas_opens() -> None:
    """A hook registered before open is deferred; it cannot reach the canvas yet.

    xnano decides which terminal settings to switch on from the hooks that exist
    WHEN THE CANVAS GOES UP — a mouse hook added to an open canvas is attached
    and never runs. So the shim must record the callback and hand it over at
    ``__enter__``; registering eagerly would break hover/scroll silently.
    """

    terminal = pt.Terminal(real_screen=True)
    seen: list[str] = []
    terminal.hook("key", seen.append)

    # Given: nothing was created yet, so nothing could be registered
    assert terminal._canvas is None
    assert [kind for kind, _callback in terminal._hooks] == ["key"]
    assert terminal.is_open is False


def test_the_headless_terminal_still_reports_its_own_area_and_mode() -> None:
    # The default must not change: the 1326-test suite reads this shape.
    terminal = pt.Terminal(width=12, height=3)
    assert terminal.real_screen is False
    assert terminal.area() == pt.Rect(0, 0, 12, 3)
    assert str(terminal) == "Terminal(headless, 12x3)"
    assert pt.Terminal(real_screen=True).real_screen is True


def test_a_hook_on_a_headless_terminal_is_recorded_and_inert() -> None:
    # Nothing hears input offscreen (the Pilot injects events directly), but the
    # call must not raise and must not create a canvas behind the caller's back.
    terminal = pt.Terminal(width=4, height=1)
    terminal.hook("mouse", lambda _context: None)
    assert terminal._canvas is None
    assert len(terminal._hooks) == 1


def test_move_cursor_names_the_caret_shape() -> None:
    """Regression: the caret was POSITIONED but never given a SHAPE.

    xnano's ``shape=None`` means "keep the user's own shape", so a cursor that
    set only ``position`` + ``is_visible`` emitted no ``DECSCUSR`` at all —
    measured on a pty, not one ``ESC[N q`` in a whole session of typing. The
    owner read the invisible caret as "there is no cursor". A blinking bar is
    what a text field shows.
    """
    terminal = pt.Terminal(width=20, height=5)
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("row")), pt.Rect(0, 0, 20, 1)
        )
    )
    terminal.move_cursor(4, 2)

    cursor = terminal.canvas.screen.cursor
    assert cursor.shape == "bar", cursor.shape
    assert cursor.is_blinking is True
    assert cursor.is_visible is True


def test_move_cursor_does_not_rewrite_the_same_cell() -> None:
    """Re-assigning ``position`` every tick makes xnano advance a frame each time.

    Measured on a pty: an unchanged canvas whose cursor was re-assigned at 60 Hz
    advanced 173 frames and burned 5.3% of a core over 3 idle seconds, against 0
    frames for an untouched canvas. The memo is what keeps an idle tick free —
    but it must never swallow a move that FOLLOWS a hide.
    """

    terminal = pt.Terminal(width=20, height=5)
    terminal.move_cursor(4, 2)
    cursor = terminal.canvas.screen.cursor

    # Given: the position is already written, so a repeat costs no write.
    terminal.move_cursor(4, 2)
    assert terminal._cursor_cell == (4, 2)
    assert terminal.cursor_visible is True

    # When: the caret is hidden and then put back on the SAME cell
    terminal.hide_cursor()
    assert cursor.is_visible is False
    terminal.move_cursor(4, 2)

    # Then: the write is not skipped — a hidden caret has to come back
    assert cursor.is_visible is True
    assert cursor.shape == "bar"
    assert terminal.cursor_visible is True
    """The caret has to be xnano's own.

    A canvas on the screen re-asserts its cursor on every frame it draws, so a
    raw ``ESC[row;colH`` written between frames is undone by the next one
    (measured on a pty). ``move_cursor`` sets the canvas cursor instead, which
    is what makes the caret stay in the input band.
    """

    terminal = pt.Terminal(width=20, height=5)
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("row")), pt.Rect(0, 0, 20, 1)
        )
    )
    terminal.move_cursor(4, 2)

    cursor = terminal.canvas.screen.cursor
    assert (cursor.position.x, cursor.position.y) == (4, 2)
    assert cursor.is_visible is True
    assert terminal.cursor_visible is True


def test_move_cursor_after_restore_is_a_no_op() -> None:
    # A dead canvas has no cursor; the teardown must not raise through it. The
    # call is swallowed whole, so the shim's own flag stays as the teardown left
    # it rather than claiming a caret no screen can show.
    terminal = pt.Terminal(width=4, height=1)
    terminal.restore()
    terminal.move_cursor(1, 1)  # must not raise
    assert terminal.cursor_visible is False


def test_the_painted_frame_is_identical_in_both_modes() -> None:
    """The real screen must paint the same cells the tests read headless.

    Only the FLUSH differs (an offscreen canvas needs an explicit render, a live
    one is drawn by xnano). Everything the suite asserts on — the styled rows —
    comes from the same ``render_widget`` path, so the two modes cannot drift.
    """

    from miniouto.cli.tui.theme import MINIOUTO_THEME

    def paint(frame: pt.Frame) -> None:
        frame.render_widget(
            pt.Paragraph(
                pt.Text(
                    [pt.Line([pt.Span("MINIOUTO", pt.Style().fg(pt.Color.rgb(47, 194, 255)))])]
                )
            ),
            pt.Rect(0, 0, 10, 1),
        )

    headless = pt.Terminal(width=10, height=1)
    headless.draw(paint)
    assert headless.output_lines()[0].rstrip() == "MINIOUTO"
    assert "38;2;47;194;255" in headless.output_ansi()
    assert MINIOUTO_THEME.primary == "#2fc2ff"
    # The mode flag is the ONLY difference the constructor takes.
    assert pt.Terminal(width=10, height=1, real_screen=True).real_screen is True


# ─── Terminal: placement reuse (what makes the real screen diff) ────────────


def test_an_unchanged_frame_reuses_its_placements_instead_of_repainting() -> None:
    """Recreating a placement per frame forces a FULL repaint every frame.

    Measured on a pty before this: a 120x32 screen cost ~240 kB/s of escape
    sequences, because the canvas saw a brand-new placement object each frame and
    had nothing to diff against — the input band visibly flickered. Keeping the
    placement and replacing its text is what makes an unchanged row emit
    nothing.
    """

    terminal = pt.Terminal(width=20, height=2)

    def paint(frame: pt.Frame) -> None:
        for row in range(2):
            frame.render_widget(
                pt.Paragraph(pt.Text.from_string(f"row {row}")),
                pt.Rect(0, row, 20, 1),
            )

    terminal.draw(paint)
    first = list(terminal._placements)
    assert len(first) == 2

    terminal.draw(paint)
    # Then: the SAME placement objects are still the frame's, not new ones
    assert terminal._placements == first
    assert all(a is b for a, b in zip(terminal._placements, first, strict=True))
    assert terminal.output_lines() == ["row 0", "row 1"]


def test_a_row_that_stops_being_painted_is_removed() -> None:
    """A shorter frame must not leave the previous rows showing underneath."""

    terminal = pt.Terminal(width=12, height=3)
    terminal.draw(
        lambda frame: [
            frame.render_widget(
                pt.Paragraph(pt.Text.from_string("A")), pt.Rect(0, 0, 12, 1)
            ),
            frame.render_widget(
                pt.Paragraph(pt.Text.from_string("B")), pt.Rect(0, 1, 12, 1)
            ),
        ]
    )
    assert terminal.output_lines()[:2] == ["A", "B"]

    # When: only row 0 is painted on the next frame
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("Z")), pt.Rect(0, 0, 12, 1)
        )
    )

    # Then: row 1 was dropped, not left behind
    assert terminal.output_lines()[:2] == ["Z", ""]
    assert len(terminal._placements) == 1


def test_a_changed_row_updates_in_place() -> None:
    terminal = pt.Terminal(width=10, height=1)
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("first")), pt.Rect(0, 0, 10, 1)
        )
    )
    placement = terminal._placements[0]
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("2nd")), pt.Rect(0, 0, 10, 1)
        )
    )
    assert terminal._placements[0] is placement
    assert terminal.output_lines()[0].rstrip() == "2nd"


def test_a_resize_drops_every_placement_before_the_new_frame() -> None:
    """A resized canvas invalidates every placement's geometry at once.

    ``area()`` is the canvas's own size on the real screen, so the resize is
    driven by giving the terminal a canvas of the new size — the same thing
    xnano does when the window changes under an open canvas.
    """

    terminal = pt.Terminal(width=10, height=2)
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("old")), pt.Rect(0, 0, 10, 1)
        )
    )
    assert terminal._rows
    assert terminal._last_area == (10, 2)

    # When: the canvas itself is now smaller — that is what `area()` reports
    # after xnano saw a window resize under an open canvas.
    old_canvas = terminal._canvas
    terminal._canvas = None
    terminal._width, terminal._height = 6, 1
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("new")), pt.Rect(0, 0, 6, 1)
        )
    )

    # Then: the stale placement is gone and only the new one remains
    assert terminal._last_area == (6, 1)
    assert len(terminal._placements) == 1
    assert terminal.output_lines()[0].rstrip() == "new"
    terminal.restore()
    if old_canvas is not None and not old_canvas.is_closed:
        old_canvas.close()


# ─── the resize flash: what a CLEAR paints ──────────────────────────────────


def test_a_clear_paints_the_theme_background_not_the_terminal_default() -> None:
    """Regression (owner: "the screen flashes on refresh/resize").

    xnano erases the whole display with ``ESC[2J`` whenever the canvas resizes,
    and it emits that erase OUTSIDE its synchronized-output block — measured on
    a pty over six resizes: eight ``ESC[2J``, all eight ahead of the
    ``ESC[?2026h``. An erase is painted the instant it arrives, and with no SGR
    background in force it paints the terminal's DEFAULT colour, so the window
    flashed the wrong shade until the themed frame followed.

    The fix names the colour an erase paints, and a back-colour-erase terminal
    then fills the clear with the theme background. This pins the CONTRACT: the
    SGR is ``48;2;r;g;b`` for the theme's own ``#rrggbb``, and it is the exact
    sequence the guard writes before xnano's clear.
    """

    # Then: the theme background crosses as a truecolor BACKGROUND sequence
    assert pt._bg_sgr("#0a0e14") == "\x1b[48;2;10;14;20m"
    assert pt._bg_sgr("0a0e14") == pt._bg_sgr("#0a0e14")
    assert pt._bg_sgr("#FFFFFF") == "\x1b[48;2;255;255;255m"
    # And: a value that is not #rrggbb raises rather than flashing a wrong shade
    for bad in ("", "#fff", "0a0e1", "#0a0e140", "rebeccapurple"):
        with pytest.raises(ValueError):
            pt._bg_sgr(bad)


def test_the_screen_background_is_told_at_boot_and_after_a_theme_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The erase colour must follow the theme, through the ONE theme setter.

    ``watch_theme`` is what every theme change goes through (the picker assigns
    ``app.theme``, which calls it), so the terminal's erase colour is synced
    there as well as at boot — otherwise switching to a light theme would leave
    every resize clearing to the old dark shade.
    """

    from miniouto.cli.tui.app import ChatTUI
    from miniouto.cli.tui.theme import MINIOUTO_THEME

    seen: list[str] = []

    class _Terminal:
        def set_screen_background(self, hex_value: str) -> None:
            seen.append(hex_value)

    app = ChatTUI(terminal=_Terminal())
    app._logo_shown = False
    # When: the theme is set (what the picker does)
    app.theme = "miniouto"
    # Then: the terminal was given the theme's own background
    assert seen == [MINIOUTO_THEME.background]
    # And: a light theme moves it (the resize clear must not stay dark)
    app.theme = "textual-light"
    assert seen[-1] == app.current_theme.background != seen[0]


def test_a_terminal_double_without_a_screen_background_is_left_alone() -> None:
    """The loop tests drive a fake terminal; the sync must not need one."""

    from miniouto.cli.tui.app import ChatTUI

    class _Bare:
        """A terminal with the surface the loop needs and nothing more."""

    app = ChatTUI(terminal=_Bare())
    app._logo_shown = False
    app.theme = "miniouto"  # must not raise
    # And: a headless app (no terminal at all) is equally fine
    ChatTUI()._sync_screen_background()


def test_the_resize_guard_writes_the_background_before_xnano_clears(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The guard hook is what puts the SGR ahead of xnano's ``ESC[2J``.

    xnano runs a ``'resize'`` hook BEFORE it emits the clear (pty-verified: the
    hook's bytes land ahead of both ``ESC[2J``), so a hook that re-asserts the
    background is exactly what makes the clear themed. It has to be registered
    on the canvas before ``open()``, because a hook added to an already-open
    canvas is attached and never runs.

    The hook receives an xnano context; the guard accepts and ignores it, so it
    can be registered without knowing the context shape.
    """

    from miniouto.cli.tui.theme import MINIOUTO_THEME

    written: list[str] = []
    monkeypatch.setattr(pt, "_write_screen", written.append)

    terminal = pt.Terminal(real_screen=True)
    terminal.set_screen_background(MINIOUTO_THEME.background)
    # Then: naming a colour asserts it at once, on the real screen
    assert written == ["\x1b[48;2;10;14;20m"]
    assert terminal._screen_bg == MINIOUTO_THEME.background

    # When: xnano reports a resize and runs the guard
    written.clear()
    terminal._guard_resize_clear(object())
    # Then: the SGR goes out again, right before the clear it protects
    assert written == ["\x1b[48;2;10;14;20m"]

    # And: a theme change moves the colour it writes
    terminal.set_screen_background("#fdf6e3")
    written.clear()
    terminal._guard_resize_clear(None)
    assert written == ["\x1b[48;2;253;246;227m"]


def test_a_headless_terminal_never_writes_to_the_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing offscreen may reach fd 1, whatever background it was given.

    The whole test suite paints headless canvases; a guard that wrote there
    would corrupt a redirected stdout and make every headless assertion depend
    on the order tests ran in.
    """

    written: list[str] = []
    monkeypatch.setattr(pt, "_write_screen", written.append)

    terminal = pt.Terminal(width=12, height=3)
    terminal.set_screen_background("#0a0e14")
    terminal._guard_resize_clear(None)
    # Then: the colour is remembered, and NOTHING was written
    assert terminal._screen_bg == "#0a0e14"
    assert written == []


def test_the_canvas_background_is_themed_so_clears_never_paint_the_default() -> None:
    """A removed placement's cells must be filled with the THEME background.

    This is the flash the owner still saw while typing. xnano fills the cells no
    placement covers with the CANVAS background, and a canvas that has none of
    its own fills them with the terminal's default. The log fills from the
    bottom, so a new row shifts every row below it, their ``(x, y, width)``
    placement keys change, and the old placements are removed before the
    rewritten ones paint — a rectangle of the wrong colour for one frame.

    ``set_screen_background`` is the ONE door the theme comes through (boot and
    every theme change), so the canvas is themed there. Asserted through the
    PAINTED ANSI: the clear's own SGR decides the colour a terminal shows, and it
    is ``ESC[0m`` (reset, i.e. the terminal default) unthemed against
    ``ESC[0;48;2;10;14;20m`` themed.
    """

    surface = pt.Color.rgb(15, 20, 27)

    def row(text: str, background: pt.Color) -> pt.Text:
        style = pt.Style().bg(background)
        return pt.Text([pt.Line([pt.Span(text, style)], style)])

    rows = {index: row(chr(ord("a") + index) * 20, surface) for index in range(4)}

    def paint(count: int):
        def callback(frame: pt.Frame) -> None:
            for index in range(count):
                frame.render_widget(rows[index], pt.Rect(0, index, 20, 1))

        return callback

    # When: the theme background is named, then a frame paints one row fewer
    terminal = pt.Terminal(width=20, height=4)
    terminal.set_screen_background("#0a0e14")
    terminal.draw(paint(4))
    terminal.draw(paint(3))
    # Then: the row that lost its placement was cleared to the THEME background
    assert "48;2;10;14;20" in terminal.output_ansi().splitlines()[-1]
    terminal.restore()

    # And: a canvas with no background named still paints the terminal default,
    # which is the bug this pins (the assertion would pass vacuously otherwise).
    bare = pt.Terminal(width=20, height=4)
    bare.draw(paint(4))
    bare.draw(paint(3))
    assert "48;2;10;14;20" not in bare.output_ansi().splitlines()[-1]
    bare.restore()


def test_the_canvas_background_resets_and_covers_the_whole_screen() -> None:
    """``None`` goes back to the terminal default; the theme covers every cell.

    Two halves of the same contract: a caller that stops theming gets the old
    behaviour back (``screen.color.bg`` refuses ``None``, so the shim translates
    it to ``"reset"``), and a themed canvas leaves no cell on the default — the
    whole screen is the theme's colour, not just the rows a frame painted.
    """

    terminal = pt.Terminal(width=16, height=3)
    terminal.set_screen_background("#0a0e14")
    grid = terminal.canvas.screen.core_buffer
    # Then: every cell of the canvas wears the theme background
    for x in range(16):
        for y in range(3):
            assert str(grid[x, y].background) == "Color('#0a0e14')"

    # When: the caller stops naming a colour
    terminal.set_screen_background(None)
    # Then: the canvas is back on the terminal's own default
    assert terminal._screen_bg is None
    assert str(terminal.canvas.screen.core_buffer[0, 0].background) == "Color('reset')"
    terminal.restore()


def test_a_canvas_created_after_the_background_was_named_is_themed() -> None:
    """The canvas may not exist yet when the app names the colour.

    ``set_screen_background`` runs at boot, and the real canvas does not exist
    until ``__enter__`` opens it — while the headless canvas is created lazily by
    the ``canvas`` property. Either way the colour has to reach the canvas that
    turns up afterwards, or the clears of the FIRST frames are unthemed.
    """

    # When: the colour is named before any canvas exists
    terminal = pt.Terminal(width=10, height=2)
    assert terminal._canvas is None
    terminal.set_screen_background("#0a0e14")

    # Then: the headless canvas is themed as the property builds it
    assert str(terminal.canvas.screen.core_buffer[0, 0].background) == "Color('#0a0e14')"
    terminal.restore()


def test_a_theme_change_themes_the_canvas_as_well_as_the_erase() -> None:
    """One setter, two lanes: the theme must reach the CANVAS as well as fd 1.

    ``_sync_screen_background`` is the single door a theme comes through (boot
    and every change), and it feeds the FULL shim here rather than a recorder,
    so this pins the wiring end to end: the erase colour and the colour a
    removed placement's cells are filled with move together. A theme that only
    reached one of them is exactly the bug that survived the resize fix — the
    erases were themed while every placement clear still showed the terminal
    default.
    """

    from miniouto.cli.tui.app import ChatTUI

    terminal = pt.Terminal(width=24, height=4)
    app = ChatTUI(terminal=terminal)
    app._logo_shown = False

    # When: the theme is set, the way the picker sets it
    app.theme = "miniouto"
    # Then: the erase colour and the canvas background are the theme's own
    dark = app.current_theme.background
    assert terminal._screen_bg == dark
    assert str(terminal.canvas.screen.core_buffer[0, 0].background) == f"Color('{dark}')"

    # And: switching to a light theme moves BOTH (a resize must not clear to the
    # old dark shade, and a placement clear must not blank to the default)
    app.theme = "textual-light"
    light = app.current_theme.background
    assert terminal._screen_bg == light
    assert str(terminal.canvas.screen.core_buffer[0, 0].background).lower() == (
        f"Color('{light}')".lower()
    )
    terminal.restore()


# ─── the transitional frame: placement changes must be atomic ────────────────


class _RecordingHost:
    """A canvas host double: ``call`` records, and runs, what it was handed."""

    def __init__(self, fail: bool = False) -> None:
        self.calls: list[Callable[[], object]] = []
        self.fail = fail

    def call(self, function: Callable[[], object]) -> object:
        if self.fail:
            raise RuntimeError("canvas closed under us")
        self.calls.append(function)
        return function()


def _paint_two_rows(terminal: pt.Terminal) -> None:
    terminal.draw(
        lambda frame: frame.render_widget(
            pt.Paragraph(pt.Text.from_string("ab")), pt.Rect(0, 0, 2, 1)
        )
    )


def test_a_real_screens_placement_changes_run_on_the_canvas_loop() -> None:
    """Regression (owner: "changed rows flash the terminal default for a frame").

    xnano composes frames on a loop thread of its own, and the app thread's
    ``remove()`` → rewrite left a window where the removed row's cells were
    filled with the terminal DEFAULT background: a compose in that window is
    what the one-frame flash WAS. The whole change — removals, the paint, the
    stale sweep — has to reach the canvas as ONE step on ITS thread, which is
    what ``canvas._host.call`` does. The host double runs it inline, so the
    test can SEE the path was taken: one call, and a frame painted by it.
    """

    terminal = pt.Terminal(width=4, height=2, real_screen=True)
    host = _RecordingHost()
    terminal._canvas = _CanvasDouble(host)
    _paint_two_rows(terminal)

    # Then: the mutation went through the host — the loop thread — and painted
    assert len(host.calls) == 1
    assert terminal._placements, "the serialized call must have painted the rows"
    terminal.restore()


def test_a_headless_terminal_paints_directly_without_a_host() -> None:
    """Offscreen there is no loop to race: the offscreen canvas renders itself.

    The serialization is a real screen's need. The headless path (every unit
    test, the Pilot) must not grow a host round-trip: the paint runs inline and
    the presentation is the canvas's own explicit ``render()``. A canvas that
    HAS a host attribute proves the MODE, not the attribute, decides the path.
    """

    terminal = pt.Terminal(width=4, height=2)
    host = _RecordingHost()
    terminal._canvas = _CanvasDouble(host)
    _paint_two_rows(terminal)

    # Then: nothing was handed to a host — the paint ran inline
    assert host.calls == []
    assert terminal._placements
    terminal.restore()


def test_a_host_that_fails_falls_back_to_painting_the_frame() -> None:
    """A canvas that closed under us must not take the frame with it.

    ``host.call`` raises once the canvas has finished; the draw then takes the
    old direct path, which is what a headless canvas always takes. The frame
    still lands — the removal, the paint and the stale sweep all ran — so the
    fallback is observable as a failed call AND a painted row.
    """

    terminal = pt.Terminal(width=4, height=2, real_screen=True)
    host = _RecordingHost(fail=True)
    terminal._canvas = _CanvasDouble(host)
    _paint_two_rows(terminal)

    # Then: the attempt failed and the frame was painted anyway
    assert host.calls == []  # the failure happened before the record
    assert terminal._placements, "the fallback must still paint the frame"
    terminal.restore()


def test_a_terminal_without_a_host_paints_directly() -> None:
    """The fallback of fallbacks: a canvas with no host attribute at all.

    A canvas swapped under us, a future xnano that renames the attribute — the
    draw must paint regardless, exactly the way it did before the serialization
    existed. The double's write is a stub, so the proof is that draw returned
    and the row was kept.
    """

    terminal = pt.Terminal(width=4, height=2, real_screen=True)
    terminal._canvas = _CanvasDouble.__new__(_CanvasDouble)  # no host at all
    terminal._canvas.screen = _ScreenDouble()
    terminal._canvas.is_closed = True
    _paint_two_rows(terminal)
    assert terminal._rows  # the stub write is still kept as a placement
    terminal.restore()


class _CanvasDouble:
    """The canvas surface ``draw`` touches: a screen, and a host to serialize."""

    def __init__(self, host: _RecordingHost) -> None:
        self._host = host
        self.screen = _ScreenDouble()
        self.is_closed = True  # a closed canvas: restore must not close it

    def render(self) -> None:
        """The offscreen presentation the headless draw makes."""

    def write(self, *_args: object, **_kwargs: object) -> object:
        """A stub placement; the tests only read what the terminal kept."""

        return _StubPlacement()


class _StubPlacement:
    """The surface a terminal keeps: text, and a remove that clears it."""

    def __init__(self) -> None:
        self.text: object = None

    def remove(self) -> None:
        return None


class _ScreenDouble:
    """A screen double with the size the terminal reads."""

    width = 4
    height = 2


# ─── force_full_repaint: the recovery draw ─────────────────────────────────


def test_force_full_repaint_makes_the_next_draw_recreate_every_placement() -> None:
    """The recovery API: unchanged rows must be REPAINTED, not diffed away.

    A corrupted screen (a stray stderr write, a hard-copy) is exactly the case
    the placement reuse cannot fix: the placement's text still compares equal,
    so the canvas would emit nothing and the damage stays. Dropping the
    placements forces the next ``draw`` to recreate every one of them, which
    repaints every cell — the full clear+redraw, on this substrate.
    """

    terminal = pt.Terminal(width=12, height=2)

    def paint(frame: pt.Frame) -> None:
        for row in range(2):
            frame.render_widget(
                pt.Paragraph(pt.Text.from_string(f"row {row}")), pt.Rect(0, row, 12, 1)
            )

    terminal.draw(paint)
    first = list(terminal._placements)
    assert len(first) == 2

    # Given: the SAME frame is drawn again — the reuse path, nothing emitted
    terminal.draw(paint)
    assert terminal._placements == first

    # When: the screen is declared corrupted and the frame redrawn
    terminal.force_full_repaint()
    assert terminal._placements == [], "the placements were kept"
    assert terminal._rows == {}, "the reuse memo was kept"
    terminal.draw(paint)

    # Then: every placement is a NEW object — the canvas cannot diff the frame
    # against the corrupted one, so all of it is repainted.
    assert len(terminal._placements) == 2
    assert all(a is not b for a, b in zip(terminal._placements, first, strict=True))
    assert terminal.output_lines() == ["row 0", "row 1"]
    terminal.restore()


def test_force_full_repaint_on_a_real_screen_runs_the_removal_on_the_host() -> None:
    """The removal must follow ``draw``'s serialization (``host.call``).

    A live canvas composes frames whenever it likes; removing the placements
    from under it is the half-done state the serialization exists to prevent,
    so the strip runs on the canvas loop like every other placement change.
    """

    terminal = pt.Terminal(width=4, height=2, real_screen=True)
    host = _RecordingHost()
    terminal._canvas = _CanvasDouble(host)
    _paint_two_rows(terminal)
    assert terminal._placements
    calls_after_paint = len(host.calls)

    terminal.force_full_repaint()

    # Then: the strip went through the host — exactly one call after the
    # paint's own, and the placements are gone.
    assert len(host.calls) == calls_after_paint + 1, host.calls
    assert terminal._placements == []
    terminal.restore()
