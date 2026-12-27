"""Behavioral tests for the quality-token DISPLAY translation (HEVC / RAW).

``HEVC`` and ``RAW`` are codec / bitrate descriptors a provider stamps on a channel
name — neither is a viewer-facing picture-quality tier, and a viewer has no way to
rank them against 4K/HD/SD.  The fix adds one display map in the lookup-table home
(``streamselect/core/channel_name_utils.py``) and routes every render site through it:

* ``RAW``  renders as "Uncompressed" (the stored token stays ``RAW``).
* ``HEVC`` keeps its short form but gains a tooltip saying it is a codec.
* Everything else (4K, FHD, HD, SD…) renders unchanged.

The DB value is NEVER renamed — these tests pin that identity (filter keys, stored
``detected_quality``) survives the translation, which is the thing that would break
if someone "fixed" this by rewriting the token at ingestion.
"""

from __future__ import annotations
from tests.conftest import with_programme_render_fields


import pytest
from tests.conftest import drain_chunked_build


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------------------
# The core lookup (single source of truth)
# ---------------------------------------------------------------------------

def test_raw_translates_to_uncompressed():
    from streamselect.core.quality_vocab import quality_display
    assert quality_display("RAW") == "Uncompressed"
    assert quality_display("raw") == "Uncompressed"   # case-insensitive lookup


def test_plain_tiers_pass_through_unchanged():
    from streamselect.core.quality_vocab import quality_display
    for tier in ("4K", "UHD", "FHD", "HD", "SD", "HQ", "LQ", "CAM"):
        assert quality_display(tier) == tier


def test_hevc_keeps_short_form_but_is_explained_by_tooltip():
    """HEVC stays "HEVC" (that IS its recognizable name) — the tooltip does the work."""
    from streamselect.core.quality_vocab import quality_display, quality_tooltip
    assert quality_display("HEVC") == "HEVC"
    tip = quality_tooltip("HEVC")
    assert "codec" in tip.lower()
    assert "not a picture-quality tier" in tip.lower()


def test_raw_tooltip_explains_uncompressed():
    from streamselect.core.quality_vocab import quality_tooltip
    tip = quality_tooltip("RAW")
    assert "uncompressed" in tip.lower()
    assert "not a resolution tier" in tip.lower()


def test_unknown_token_falls_back_to_generic_quality_tooltip():
    from streamselect.core.quality_vocab import quality_tooltip
    assert quality_tooltip("4K") == "4K quality"
    assert quality_tooltip("") == ""


def test_mixed_case_group_name_is_not_uppercased():
    """Filter GROUP names share the namespace — they must survive intact.

    ``quality_display`` deliberately does not uppercase unknown values, or the
    "CAM / Pre-release" filter group would render as "CAM / PRE-RELEASE".
    """
    from streamselect.core.quality_vocab import quality_display
    assert quality_display("CAM / Pre-release") == "CAM / Pre-release"
    assert quality_display("4K / UHD") == "4K / UHD"


def test_display_map_never_renames_the_stored_token():
    """Identity guard: the token set the DB/parser uses is untouched by display."""
    from streamselect.core.quality_vocab import QUALITY_TOKENS, quality_display
    assert "RAW" in QUALITY_TOKENS and "HEVC" in QUALITY_TOKENS
    # Translating is a pure read — the source set still holds the raw tokens.
    _ = [quality_display(t) for t in QUALITY_TOKENS]
    assert "RAW" in QUALITY_TOKENS and "HEVC" in QUALITY_TOKENS


# ---------------------------------------------------------------------------
# Render sites
# ---------------------------------------------------------------------------

def test_quality_badge_chip_renders_translated_label_and_tooltip(qapp):
    """badge_utils.make_quality_chip — the shared chip factory (watchlist rows)."""
    from streamselect.gui.badge_utils import make_quality_chip

    raw_chip = make_quality_chip("RAW")
    assert raw_chip.text() == "Uncompressed"
    assert "uncompressed" in raw_chip.toolTip().lower()

    hevc_chip = make_quality_chip("hevc")
    assert hevc_chip.text() == "HEVC"
    assert "codec" in hevc_chip.toolTip().lower()

    # A plain tier is still uppercased and unchanged
    assert make_quality_chip("4k").text() == "4K"


def test_sidebar_meta_line_renders_translated_quality(qapp):
    """The sidebar rows — Favorites / Queue / History / Recommended.

    V3 moved the quality out of a chip and into the row's meta line. The
    translation had to move with it: a meta line reading "RAW" tells the viewer
    the opposite of what the token means.
    """
    from streamselect.gui.chip_row import quality_word, row_meta_label, sidebar_meta_line, build_chip_row

    assert quality_word("RAW") == "Uncompressed"
    assert quality_word("4k") == "4K"
    assert quality_word("") == ""

    from streamselect.gui.chip_row import DENSITY_COMFORTABLE
    row = build_chip_row(
        title="Some Movie",
        meta=sidebar_meta_line("Movie", "1999", quality_word("RAW")),
        density=DENSITY_COMFORTABLE,
    )
    text = row_meta_label(row).text()
    assert "Uncompressed" in text, f"expected translated quality, got {text!r}"
    assert "RAW" not in text


@pytest.mark.parametrize("module", ["favorites", "queue", "recommended"])
def test_every_sidebar_section_translates_its_quality(module):
    """Wired at the call sites, not merely available — three sections, one helper."""
    import pathlib

    src = pathlib.Path(f"streamselect/gui/sidebar/{module}.py").read_text()
    assert "quality_word(" in src, (
        f"{module}.py puts a raw quality token on the meta line"
    )
    assert "detected_quality,\n" not in src


# The details-pane title-bar quality chip (``_quality_chip``) that used to live
# on ``_MetadataSection`` is removed as of DETAILS-3b — quality now lives on the
# "Available in" copy chips (``details_versions.py``, a parallel slice), which
# owns this translation coverage going forward.


def _list_dto(**overrides):
    """Build a ChannelListDTO with only the fields it actually declares."""
    import dataclasses
    from streamselect.core.repositories.dtos import ChannelListDTO

    base = {
        "id": "c1", "name": "Some Movie RAW", "media_type": "movie",
        "provider_id": "p1", "is_favorite": False, "category": None,
        "detected_prefix": None, "detected_region": None, "detected_year": None,
        "detected_title": "Some Movie", "detected_quality": "RAW",
    }
    base.update(overrides)
    fields = {f.name for f in dataclasses.fields(ChannelListDTO)}
    return ChannelListDTO(**{k: v for k, v in base.items() if k in fields})


def test_channel_list_row_renders_translated_quality(qapp):
    """The channel-list row text ("· RAW") is a render site too."""
    from streamselect.gui.channel_list_model import ChannelListModel

    model = ChannelListModel()
    text = model._compose_display_text(_list_dto())
    assert "Uncompressed" in text
    assert "· RAW" not in text


def test_channel_list_row_leaves_plain_tier_alone(qapp):
    from streamselect.gui.channel_list_model import ChannelListModel

    model = ChannelListModel()
    text = model._compose_display_text(_list_dto(detected_quality="4K"))
    assert "· 4K" in text


def test_filter_panel_quality_chip_label_translates_but_key_does_not(qapp):
    """Filter chips show "Uncompressed"; the selectable KEY stays "RAW".

    This is the identity guard for the filter axis — translating the key would
    silently break every saved filter/recipe that stores the group name.
    """
    from PyQt6.QtWidgets import QLabel
    from streamselect.core.config import Config
    from streamselect.gui.filter_panel import FilterPanel

    panel = FilterPanel(Config())
    panel.update_data({"quality": {"RAW": 12, "4K / UHD": 30, "CAM / Pre-release": 3}})
    drain_chunked_build(panel._update_handle)

    sec = panel._quality_sec
    labels = {lbl.text() for row in sec._rows for lbl in row.findChildren(QLabel)}

    assert "Uncompressed" in labels, f"expected translated label, got: {sorted(labels)}"
    assert "RAW" not in labels, "the misleading raw token must not reach the chip"
    assert "CAM / Pre-release" in labels, "mixed-case group name must not be uppercased"

    # The key the filter actually selects on is the UNtranslated group name —
    # translating it would break every saved filter/recipe storing that name.
    assert "RAW" in set(sec.get_all_keys())


# ---------------------------------------------------------------------------
# On Now quality column — the surface named in the bug report
# ---------------------------------------------------------------------------

def _on_now_quality(claimed: str) -> tuple[str, str]:
    """(chip text painted, its tooltip) of a channel labelled *claimed*, on the real On Now tab."""
    from datetime import timedelta

    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtWidgets import QStyleOptionViewItem

    from streamselect.core.epg_utils import now_utc
    from tests.conftest import add_guide_channel, destroy_widget, make_on_now_host

    @with_programme_render_fields
    class _Program:
        channel_db_id, channel_epg_id, title = "ch1", "epg1", "Test Show"
        is_live = is_new = False
        start_time, stop_time = now_utc() - timedelta(minutes=30), now_utc() + timedelta(minutes=30)

    host = make_on_now_host()
    try:
        add_guide_channel(host, "ch1", "Movie Channel", quality=claimed)
        host._render_on_now([_Program()])
        assert host._channel_quality_map["ch1"] == claimed, "the map still holds the stored token"
        view = host.on_now_list
        view.resize(900, 300)
        i, row = next((i, r) for i, r in enumerate(view.rows) if r.channel)
        cells, delegate = [], view.rows_delegate
        delegate._paint_cell = lambda p, rect, cell, font, *a, **k: cells.append(cell.text)
        option = QStyleOptionViewItem()
        option.initFrom(view)
        option.rect = view.visualRect(view.model().index(i))
        surface = QPixmap(view.size())
        painter = QPainter(surface)
        delegate.paint(painter, option, view.model().index(i))
        painter.end()
        assert len(cells) == 1
        return cells[0], view.tip(row, "quality")
    finally:
        destroy_widget(host)


def test_on_now_quality_chip_shows_translated_label(qapp):
    text, tip = _on_now_quality("RAW")
    assert text == "Uncompressed" and "uncompressed" in tip.lower()


def test_on_now_hevc_chip_keeps_short_form_with_tooltip(qapp):
    text, tip = _on_now_quality("HEVC")
    assert text == "HEVC" and "codec" in tip.lower()


def test_on_now_plain_tier_is_unchanged_and_says_it_is_only_a_label(qapp):
    assert _on_now_quality("4K") == ("4K", "Labelled 4K; not played yet, so not measured")


# ---------------------------------------------------------------------------
# quality_tier_rank — the single canonical sortable-rank lookup (Wave 3 slice
# 3A: used by the EPG watchlist to rank channels within a match group).
# ---------------------------------------------------------------------------

def test_quality_tier_rank_orders_resolution_tiers_descending():
    from streamselect.core.quality_vocab import quality_tier_rank

    assert quality_tier_rank("8K") > quality_tier_rank("4K")
    assert quality_tier_rank("4K") == quality_tier_rank("UHD")  # 4K/UHD synonyms
    assert quality_tier_rank("4K") > quality_tier_rank("FHD")
    assert quality_tier_rank("FHD") > quality_tier_rank("HD")
    assert quality_tier_rank("HD") > quality_tier_rank("SD")
    assert quality_tier_rank("SD") > quality_tier_rank("LQ")


def test_quality_tier_rank_is_case_insensitive():
    from streamselect.core.quality_vocab import quality_tier_rank
    assert quality_tier_rank("hd") == quality_tier_rank("HD")
    assert quality_tier_rank(" 4k ") == quality_tier_rank("4K")


def test_quality_tier_rank_unknown_and_missing_fall_to_default_between_sd_and_hd():
    from streamselect.core.quality_vocab import quality_tier_rank

    default = quality_tier_rank(None)
    assert default == quality_tier_rank("")
    assert default == quality_tier_rank("HEVC")   # codec, not a resolution tier
    assert default == quality_tier_rank("RAW")    # bitrate descriptor, not a tier
    assert quality_tier_rank("HD") > default > quality_tier_rank("SD")
