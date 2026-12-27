"""Behavioral tests for B10-2 — render-time parse_channel_name elimination.

Covers the two target surfaces:

1. ``details_sections._MetadataSection.load_basic``
   - Uses stored detected_* fields (title, prefix/region, quality, year) instead of
     parse_channel_name().
   - parse_channel_name must NOT be called at render time (monkeypatched to raise).

2. ``epg_view._ch_row`` / ``_up_row`` (watchlist/upcoming rows)
   - Uses pre-seeded _channel_{prefix,title,quality,region,year}_map maps.
   - parse_channel_name must NOT be called during row construction.

Design: both surfaces are tested by binding real methods onto minimal namespaces or
constructing the widget via __new__, avoiding the heavy full _setup_ui path.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest


# ---------------------------------------------------------------------------
# Qt fixture (module-scoped — one QApplication per process is sufficient)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------------------
# Helpers — details_sections
# ---------------------------------------------------------------------------

def _minimal_details_config() -> SimpleNamespace:
    """Config stub covering only what _MetadataSection.load_basic reads."""
    return SimpleNamespace(
        category_name_overrides={},
        preferred_version_prefixes=[],
        rating_star_icon="★",
        collapse_icon="▼",
        expand_icon="▶",
    )


def _fake_channel(
    *,
    name: str = "ES | Peliculas HD (2024)",
    media_type: str = "movie",
    detected_title: str | None = "Peliculas",
    detected_prefix: str | None = "ES",
    detected_quality: str | None = "HD",
    detected_region: str | None = None,
    detected_year: str | None = "2024",
    is_adult: bool = False,
    raw_data: dict | None = None,
    provider_id: str = "p1",
) -> SimpleNamespace:
    """Fake channel carrying the full set of stored detected_* fields."""
    return SimpleNamespace(
        id=str(uuid.uuid4()),
        name=name,
        media_type=media_type,
        detected_title=detected_title,
        detected_prefix=detected_prefix,
        detected_quality=detected_quality,
        detected_region=detected_region,
        detected_year=detected_year,
        is_adult=is_adult,
        raw_data=raw_data,
        provider_id=provider_id,
    )


# ---------------------------------------------------------------------------
# Test class — load_basic stored-field reads
# ---------------------------------------------------------------------------

class TestLoadBasicStoredFields:
    """_MetadataSection.load_basic must read stored detected_* fields, not re-parse."""

    def _make_section(self, qapp) -> object:
        from streamselect.gui.details_title import _MetadataSection
        return _MetadataSection(_minimal_details_config())

    def test_title_from_detected_title(self, qapp):
        """title_label must show detected_title, not the raw channel name."""
        section = self._make_section(qapp)
        channel = _fake_channel(
            name="ES | Peliculas HD (2024)",
            detected_title="Peliculas",
        )

        section.load_basic(channel)

        assert section.title_label.text() == "Peliculas", (
            f"Expected 'Peliculas' (detected_title), got '{section.title_label.text()}'"
        )

    def test_title_tooltip_is_raw_name(self, qapp):
        """title_label tooltip must always be the full raw channel name."""
        section = self._make_section(qapp)
        channel = _fake_channel(
            name="ES | Peliculas HD (2024)",
            detected_title="Peliculas",
        )

        section.load_basic(channel)

        assert section.title_label.toolTip() == "ES | Peliculas HD (2024)"

    def test_title_fallback_to_name_when_no_detected_title(self, qapp):
        """When detected_title is None/empty, title_label shows the raw name."""
        section = self._make_section(qapp)
        channel = _fake_channel(
            name="Raw Channel Name",
            detected_title=None,
        )

        section.load_basic(channel)

        assert section.title_label.text() == "Raw Channel Name"

    # Prefix/quality-chip coverage moved with the widgets themselves: DETAILS-3b
    # removed the boxed region/prefix chip and the quality chip from the title
    # block (quality now lives on the "Available in" copy chips, a parallel
    # slice) — there is nothing left to assert about them here.

    def test_the_byline_carries_detected_year(self, qapp):
        """The year reads in the byline under the title.

        It used to be its own right-aligned label INSIDE the title row, which
        is part of why a long title wrapped to four lines: the year, the prefix
        chip and the quality chip all took their width before the only child
        that could shrink. The stored field it reads is unchanged.
        """
        section = self._make_section(qapp)
        channel = _fake_channel(detected_year="2024", detected_title="Oppenheimer")

        section.load_basic(channel)

        assert not section._byline_lbl.isHidden()
        assert section._byline_lbl.text() == "MOVIE · 2024"

    def test_the_byline_drops_the_year_when_there_is_none(self, qapp):
        """No year → no dangling separator."""
        section = self._make_section(qapp)
        channel = _fake_channel(detected_year=None)

        section.load_basic(channel)

        assert section._byline_lbl.text() == "MOVIE"
        assert "·" not in section._byline_lbl.text()

    def test_parse_channel_name_not_called_in_load_basic(self, qapp):
        """load_basic must render from stored detected_* fields, never re-parse.

        details_sections must not even import parse_channel_name (render-time
        parsing is a B10-2 violation — the module now reads the stored detected_*
        fields).  This is a stronger guard than mocking the call: it fails the
        moment the import is reintroduced.
        """
        import streamselect.gui.details_sections as ds
        assert not hasattr(ds, "parse_channel_name"), (
            "details_sections must not import parse_channel_name — render must read "
            "stored detected_* fields, not parse at render time (B10-2)"
        )

        section = self._make_section(qapp)
        channel = _fake_channel(
            name="ES | Peliculas HD (2024)",
            detected_title="Peliculas",
            detected_prefix="ES",
            detected_quality="HD",
            detected_year="2024",
        )
        section.load_basic(channel)

        # The stored fields were used (regression guard)
        assert section.title_label.text() == "Peliculas"
        assert section._byline_lbl.text().endswith("2024")


# ---------------------------------------------------------------------------
# The guide's channels
# ---------------------------------------------------------------------------

def _guide_host() -> SimpleNamespace:
    from tests.conftest import wire_epg_channel_maps
    return wire_epg_channel_maps(SimpleNamespace())


def test_a_guide_channel_is_built_from_stored_fields(monkeypatch):
    """Every guide row, card and timeline line draws a GuideChannel: its name, region and
    quality come from the stored maps, never from parsing the name while drawing."""
    from streamselect.gui.epg_channel_maps import _EpgChannelMaps
    monkeypatch.setattr("streamselect.core.channel_name_utils.parse_channel_name",
                        lambda *a, **k: pytest.fail("the name was parsed while drawing"))
    host = _guide_host()
    _EpgChannelMaps._absorb_channel_fields(host, {"ch1": {
        "name": "US ★ CNN International", "provider_id": "p", "detected_quality": "4K", "detected_prefix": "US",
        "detected_title": "CNN International", "detected_region": "US", "measured": "", "height": 0,
        "frame_rate": 0, "play_count": 0, "last_played": None}})
    channel = host._guide_channel("ch1")
    assert (channel.title, channel.region, channel.quality) == ("CNN International", "US", "4K")
    host._channel_name_map["ch2"] = "Mystery Channel"
    assert host._guide_channel("ch2").title == "Mystery Channel", "no clean title: the raw name"


# ---------------------------------------------------------------------------
# Test class — _build_name_map populates the maps
# ---------------------------------------------------------------------------

class TestBuildNameMapMapsPopulated:
    """_build_name_map must populate prefix, title, region and quality maps (not just name/quality)."""

    def test_build_name_map_populates_prefix_and_title(self, tmp_path):
        """prefix_map and title_map must be updated alongside name_map."""
        from streamselect.core.database import Database, ChannelDB, ProviderDB
        from streamselect.gui.epg_view import EpgView

        db = Database(f"sqlite:///{tmp_path / 'test.db'}")
        db.create_tables()

        cid = "ch-build-1"
        with db.session_scope() as session:
            session.add(ProviderDB(
                id="p1", name="p1", type="xtream", url="http://e.com",
                username="u", password="p", is_active=True,
            ))
            session.add(ChannelDB(
                id=cid, source_id=cid, provider_id="p1",
                name="EN | BBC World", media_type="live",
                detected_prefix="EN",
                detected_title="BBC World",
                detected_quality="HD",
                detected_region="US",
                detected_year="2023",
            ))

        # Build a minimal host with the maps
        host = _guide_host()

        # _build_name_map is a real method — bind it
        session = db.get_session()
        try:
            from streamselect.data.guide_pages import channel_fields
            name_map = EpgView._absorb_channel_fields(host, channel_fields(session, [cid]))
        finally:
            session.close()
        db.close()

        assert name_map.get(cid) == "EN | BBC World", "name_map must be populated"
        assert host._channel_prefix_map.get(cid) == "EN", "prefix_map must be populated"
        assert host._channel_title_map.get(cid) == "BBC World", "title_map must be populated"
        assert host._channel_quality_map.get(cid) == "HD", "quality_map must be populated"
        assert host._channel_region_map.get(cid) == "US", "region_map must be populated"
