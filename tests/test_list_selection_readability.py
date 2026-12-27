"""Selected-row text stays readable on the tinted selection, in every palette.

The bug (user screenshot, Gruvbox)
------------------------------------------------
``theme.apply_list_selection(view)`` appends ``LIST_SELECTION_QSS``: a
translucent ``OVERLAY_SELECTION`` tint + a 2px accent bar, deliberately with
NO ``color:`` rule (so per-item colours survive). With no ``color:`` in the
QSS, Qt still paints selected text with the palette's ``HighlightedText`` —
which ``qt_palette()`` sets to ``COLOR_ON_ACCENT``, correct for a SOLID accent
fill, wrong for a translucent tint. In Gruvbox the accent is pale (#83a598),
so ``COLOR_ON_ACCENT`` is near-black (#0d0e0f): near-black text over a 14.5%
tint on a near-black background measures ~1.22:1 (see
``test_old_on_accent_pairing_fails_in_gruvbox`` below, which is the pre-fix
proof). Second symptom: the tree's branch/indent strip, not covered by
``::item``, painted the raw OPAQUE ``Highlight`` fill instead of the tint.

The fix (``streamselect/gui/theme.py``, one chokepoint: ``apply_list_selection``)
pins the view's own QPalette — ``HighlightedText`` -> ``COLOR_TEXT_HI`` (the
surface's own bright-text ramp; a translucent tint OF the surface takes its
foreground from the surface, never ``on_fill``/``ON_ACCENT`` — the documented
exception in the design notes) and ``Highlight`` -> ``OVERLAY_SELECTION``
(so the branch/indent strip paints the tint too) — and re-registers through
``style_fn`` so a later ``apply_theme`` re-applies both.

Test 1 was run against the tree BEFORE this fix (theme.py's edit temporarily
reverted) and was RED: every palette but Graphite failed the palette-role
assertions (Graphite's ``COLOR_ON_ACCENT`` happens to equal its
``COLOR_TEXT_HI``, both ``#eeeeee`` — coincidence, not correctness). Restoring
the fix turns it GREEN. See the PR body for the exact before/after numbers.

F35 (ledger, the design notes): nine sidebar lists (History, Favorites,
Downloads, Alerts + its two sub-lists, Recordings, Queue, Recommended) went
through ``sidebar/base.py``'s ``make_seamless()``, which composed
``LIST_SELECTION_QSS`` DIRECTLY into its own stylesheet, bypassing
``apply_list_selection`` entirely — so they never got the QPalette pin above
and stayed near-invisible in Gruvbox exactly like the main list did before
SEL-1. ``make_seamless`` now calls ``apply_list_selection(view)`` after
applying its own seamless sheet, the SAME chokepoint the main channel list
uses. ``test_make_seamless_pins_text_hi_and_single_rule`` below was run
against the tree BEFORE that edit (``make_seamless`` temporarily reverted to
composing ``LIST_SELECTION_QSS`` inline) and was RED on the palette-pin
assertion for every palette except Graphite (same coincidence as test 1);
restoring the fix turns it GREEN.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QApplication, QListWidget, QTreeWidget

from streamselect.gui import theme as _theme
from streamselect.gui import theme_palettes as tp
from streamselect.gui.sidebar import base as _sidebar_base
from tests.test_widget_composed_contrast import _composite, _contrast, _rgba

FLOOR = 4.5


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _restore_theme():
    original = _theme.current_theme()
    yield
    _theme.apply_theme(original)


@pytest.mark.parametrize("palette_name", list(tp.PALETTES.keys()))
def test_view_palette_pins_text_hi_and_overlay_selection(qapp, palette_name):
    """The two roles apply_list_selection() must pin, in every palette."""
    _theme.apply_theme(palette_name)
    view = QTreeWidget()

    _theme.apply_list_selection(view)

    pal = view.palette()
    got_text = pal.color(QPalette.ColorRole.HighlightedText).name()
    want_text = _rgba(_theme.COLOR_TEXT_HI)
    assert got_text == "#" + "".join(f"{int(c):02x}" for c in want_text[:3]), (
        f"{palette_name}: HighlightedText is {got_text}, expected COLOR_TEXT_HI "
        f"{_theme.COLOR_TEXT_HI} — selected text will use the on-accent ramp "
        f"instead of the surface's own bright-text ramp"
    )
    got_hl = pal.color(QPalette.ColorRole.Highlight)
    want_hl = _rgba(_theme.OVERLAY_SELECTION)
    assert (got_hl.red(), got_hl.green(), got_hl.blue(), round(got_hl.alphaF(), 3)) == (
        int(want_hl[0]), int(want_hl[1]), int(want_hl[2]), round(want_hl[3], 3)
    ), (
        f"{palette_name}: Highlight is {got_hl.name()} alpha={got_hl.alphaF():.3f}, "
        f"expected OVERLAY_SELECTION {_theme.OVERLAY_SELECTION} — the branch/"
        f"indent strip will paint the opaque solid fill instead of the tint"
    )


@pytest.mark.parametrize("palette_name", list(tp.PALETTES.keys()))
def test_text_hi_on_composited_tint_clears_floor(qapp, palette_name):
    """Rendered-appearance half: composite the tint over the real resting
    surface (COLOR_BG_DEEP — the Base role qt_palette() gives every item
    view; there is no separate "COLOR_BG" token in this codebase) and
    measure contrast the same way test_widget_composed_contrast.py does.
    """
    _theme.apply_theme(palette_name)
    surface = _rgba(_theme.COLOR_BG_DEEP)
    composited = _composite(_rgba(_theme.OVERLAY_SELECTION), surface)

    ratio = _contrast(_rgba(_theme.COLOR_TEXT_HI), composited)

    assert ratio >= FLOOR, (
        f"{palette_name}: COLOR_TEXT_HI on the composited selection tint is "
        f"only {ratio:.2f}:1, below the {FLOOR}:1 floor"
    )


def test_old_on_accent_pairing_fails_in_gruvbox(qapp):
    """Pre-fix-behaviour proof: COLOR_ON_ACCENT (what HighlightedText used to
    resolve to, via qt_palette()'s app-wide QPalette, before this fix pinned
    the view's own palette instead) is why the bug shipped. This documents
    the failure so a revert to ON_ACCENT is caught here, not just visually.
    """
    _theme.apply_theme("Gruvbox")
    surface = _rgba(_theme.COLOR_BG_DEEP)
    composited = _composite(_rgba(_theme.OVERLAY_SELECTION), surface)

    old_ratio = _contrast(_rgba(_theme.COLOR_ON_ACCENT), composited)

    assert old_ratio < FLOOR, (
        f"expected the OLD COLOR_ON_ACCENT pairing to fail in Gruvbox (it "
        f"measured ~1.22:1 on the a user's screenshot); got {old_ratio:.2f}:1 "
        f"— if this now passes, the diagnosis needs re-checking"
    )


def test_theme_switch_repalettes_and_does_not_stack_the_rule(qapp):
    """Apply in palette A, switch to B: the view follows, and the appended
    selection QSS is never duplicated across the switch.
    """
    _theme.apply_theme("Midnight")
    view = QTreeWidget()
    _theme.apply_list_selection(view)

    _theme.apply_theme("Daylight")

    pal = view.palette()
    got_text = pal.color(QPalette.ColorRole.HighlightedText).name()
    want_text = _rgba(_theme.COLOR_TEXT_HI)
    assert got_text == "#" + "".join(f"{int(c):02x}" for c in want_text[:3]), (
        "the view kept Midnight's HighlightedText after switching to Daylight"
    )
    sheet = view.styleSheet()
    assert sheet.count("QAbstractItemView::item:selected") == 1, (
        f"selection rule appears {sheet.count('QAbstractItemView::item:selected')} "
        f"times after a theme switch — it must not stack:\n{sheet}"
    )


@pytest.mark.parametrize("palette_name", list(tp.PALETTES.keys()))
def test_make_seamless_pins_text_hi_and_single_rule(qapp, palette_name):
    """F35: the nine ``make_seamless()`` sidebar lists get the SAME palette
    pin as the main channel list, through the same ``apply_list_selection``
    chokepoint — not a second, bypassing composition of ``LIST_SELECTION_QSS``.

    Pre-fix (``make_seamless`` composing the QSS inline, no chokepoint call)
    this was RED on every palette but Graphite: ``HighlightedText`` stayed at
    whatever ``qt_palette()`` gives a fresh ``QListWidget`` — Qt's own default,
    not ``COLOR_TEXT_HI`` — because nothing ever pinned the view's palette.
    """
    _theme.apply_theme(palette_name)
    view = QListWidget()

    _sidebar_base.make_seamless(view)

    pal = view.palette()
    got_text = pal.color(QPalette.ColorRole.HighlightedText).name()
    want_text = _rgba(_theme.COLOR_TEXT_HI)
    assert got_text == "#" + "".join(f"{int(c):02x}" for c in want_text[:3]), (
        f"{palette_name}: make_seamless()'s view has HighlightedText {got_text}, "
        f"expected COLOR_TEXT_HI {_theme.COLOR_TEXT_HI} — this sidebar list never "
        f"got apply_list_selection's palette pin"
    )
    got_hl = pal.color(QPalette.ColorRole.Highlight)
    want_hl = _rgba(_theme.OVERLAY_SELECTION)
    assert (got_hl.red(), got_hl.green(), got_hl.blue(), round(got_hl.alphaF(), 3)) == (
        int(want_hl[0]), int(want_hl[1]), int(want_hl[2]), round(want_hl[3], 3)
    ), (
        f"{palette_name}: make_seamless()'s view has Highlight {got_hl.name()} "
        f"alpha={got_hl.alphaF():.3f}, expected OVERLAY_SELECTION "
        f"{_theme.OVERLAY_SELECTION}"
    )

    sheet = view.styleSheet()
    assert sheet.count("QAbstractItemView::item:selected") == 1, (
        f"{palette_name}: selection rule appears "
        f"{sheet.count('QAbstractItemView::item:selected')} times in a "
        f"make_seamless() sheet — it must appear exactly once:\n{sheet}"
    )


def test_make_seamless_survives_a_theme_switch_without_stacking(qapp):
    """Companion to ``test_theme_switch_repalettes_and_does_not_stack_the_rule``
    for the composed ``make_seamless`` case: the seamless sheet is registered
    FIRST and ``apply_list_selection`` re-reads it fresh on every switch
    (rather than freezing a "base" snapshot), so a second registration on the
    same view never leaves a stale copy or a stacked rule behind.
    """
    _theme.apply_theme("Midnight")
    view = QListWidget()
    _sidebar_base.make_seamless(view)

    _theme.apply_theme("Daylight")

    pal = view.palette()
    got_text = pal.color(QPalette.ColorRole.HighlightedText).name()
    want_text = _rgba(_theme.COLOR_TEXT_HI)
    assert got_text == "#" + "".join(f"{int(c):02x}" for c in want_text[:3]), (
        "make_seamless()'s view kept Midnight's HighlightedText after "
        "switching to Daylight"
    )
    sheet = view.styleSheet()
    assert sheet.count("QAbstractItemView::item:selected") == 1, (
        f"selection rule appears {sheet.count('QAbstractItemView::item:selected')} "
        f"times after a theme switch on a make_seamless() view — it must not "
        f"stack:\n{sheet}"
    )
    assert _theme.COLOR_TEXT_HI in sheet, (
        "make_seamless()'s own seamless-sheet colour went stale after a theme "
        "switch — apply_list_selection must re-read it fresh, not freeze it"
    )


@pytest.mark.parametrize("pin", [_theme.apply_list_selection, _sidebar_base.make_seamless])
def test_the_selected_rows_text_follows_every_theme_change(qapp, pin):
    """From the SECOND change on, Qt kept the first theme's near-white text: unreadable on
    Daylight's pale selection (ledger F36). Drawn text is measured, not just the palette."""
    from tests.conftest import destroy_widget
    _theme.apply_theme("Midnight")
    view = QListWidget()
    view.addItems(["one", "HHHHHH", "three"])
    pin(view)
    view.resize(200, 120)
    view.show()
    view.setCurrentItem(view.item(1))
    try:
        for name in ("Daylight", "Midnight", "Daylight"):
            _theme.apply_theme(name)
            qapp.processEvents()
            row = view.visualItemRect(view.item(1))
            image = view.viewport().grab().toImage()
            shades = [image.pixelColor(x, y).lightness() for x in range(row.left() + 4, row.left() + 70)
                      for y in range(row.top() + 2, row.bottom() - 2)]
            assert (min(shades) < 60) if name == "Daylight" else (max(shades) > 200), (name, min(shades), max(shades))
    finally:
        destroy_widget(view)
        _theme.apply_theme("Midnight")


def test_a_list_with_the_shared_selection_has_no_other_sheet():
    """A second sheet on the same list throws the selection colours away (ledger F6)."""
    pins, others = {"apply_list_selection", "make_seamless"}, {"style", "style_fn", "setStyleSheet"}
    found, pinned_lists = [], 0
    for path in sorted(Path("streamselect/gui").rglob("*.py")):
        pinned, styled = set(), {}
        for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            name = getattr(n.func, "attr", getattr(n.func, "id", ""))
            if name in pins and n.args:
                pinned.add(ast.unparse(n.args[0]))
            elif name == "setStyleSheet":
                styled[ast.unparse(n.func.value)] = n.lineno
            elif name in others and n.args:
                styled[ast.unparse(n.args[0])] = n.lineno
        pinned -= {"view", "target"}               # the shared routines themselves
        pinned_lists += len(pinned)
        found += [f"{path}:{styled[v]} {v}" for v in pinned & set(styled)]
    assert pinned_lists >= 8 and not found, found
