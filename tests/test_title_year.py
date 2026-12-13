"""Each title has ONE year: what Discover files it under, decade tags, and the
details, lightbox and Explore show.

Measured on a 499k-channel library: the name's year and the stored release year
disagreed on 487 titles, 367 by more than a year — the release year fell back to
the FIRST 4-digit run in the name, so "1962 Halloween Massacre (2023)" sat in
1962. Decade tags came from the other year, so Browse and Discover disagreed.
"""
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from streamselect.core.content_identity import title_year
from streamselect.core.database import ChannelDB, MetadataDB
from streamselect.core.migrations.title_year_backfill import TitleYearBackfillTask
from streamselect.core.repositories import RepositoryFactory


@pytest.mark.parametrize("raw, meta, name_year, name, want", [
    ({}, None, "2023", "EN - 1962 Halloween Massacre (2023)", 2023),     # a number in the title is not its year
    ({"releaseDate": "1964-05-17"}, None, "1954", "EN - Sherlock Holmes (1954)", 1964),   # a real date wins
    ({}, 2016, None, "|NL| An American Girl Story: Maryellen 1955", 2016),            # then the details' year
    ({}, None, None, "|ALB| Cinderella 1950 (SUB)", 1950),               # then the last year in the name
    ({}, None, None, "US| 24/7 KNIGHT RIDER 1982-1986", 1982),            # a range counts as its start
    ({}, None, None, "IR - Se Show 1394", None),                          # not a Gregorian year
    ({}, None, None, "EN - Plain", None),
])
def test_one_rule_decides_a_titles_year(raw, meta, name_year, name, want):
    assert title_year(raw, metadata_year=meta, name_year=name_year, name=name) == want


def _decade(db, cid):
    with db.engine.connect() as conn:
        return conn.execute(text(
            "SELECT t.value FROM content_tags ct JOIN tags t ON t.id = ct.tag_id "
            "JOIN channels c ON c.channel_key = ct.channel_key "
            "WHERE t.type = 'decade' AND c.id = :c"), {"c": cid}).scalars().all()


def test_an_existing_library_gets_one_year_and_decade_tags_from_it(db):
    with db.session_scope() as s:
        s.add(MetadataDB(id="m1", title="Maryellen", year=2016))
        s.add(ChannelDB(id="halloween", source_id="1", provider_id="p", media_type="movie",
                        name="EN - 1962 Halloween Massacre (2023)", detected_year="2023",
                        detected_release_year=1962))
        s.add(ChannelDB(id="maryellen", source_id="2", provider_id="p", media_type="movie",
                        name="|NL| An American Girl Story: Maryellen 1955", metadata_id="m1",
                        detected_year="2016", detected_release_year=1955))
        s.flush()
        RepositoryFactory(s).tags.set_content_tags("halloween", [("decade", "1960s", "name_parse")])
    task = TitleYearBackfillTask(db)
    assert task.needs_run(SimpleNamespace(title_year_backfill_version=0))
    task.run(lambda *_: None, lambda: False)
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "halloween").detected_release_year == 2023
        assert s.get(ChannelDB, "maryellen").detected_release_year == 2016
    assert _decade(db, "halloween") == ["2020s"], "the decade tag follows the one year"
    assert _decade(db, "maryellen") == ["2010s"]
    assert not task.needs_run(SimpleNamespace(title_year_backfill_version=3))


def test_ingestion_stores_the_one_year(db):
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", media_type="movie",
                        name="NF - Wonder Woman 1984  (2020)", raw_data={}))
    with db.session_scope() as s:
        RepositoryFactory(s).channels.update_detected_prefixes()
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "c1").detected_release_year == 2020


def test_a_metadata_save_gives_a_yearless_title_its_year(db):
    from streamselect.core.metadata_manager import MetadataManager, MetadataProviderRegistry
    from streamselect.metadata_providers.base import MetadataResult
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", media_type="movie",
                        name="EN - Maryellen", raw_data={}))
    mgr = MetadataManager(MetadataProviderRegistry(), db)
    with db.session_scope() as s:
        mgr._save_metadata_cache(s, s.get(ChannelDB, "c1"),
                                 MetadataResult(title="Maryellen", release_date="2016-12-02"))
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "c1").detected_release_year == 2016


# ── first and last year (owner 2026-12-02: "start year and end year") ────────

from collections import Counter  # noqa: E402

from streamselect.core import title_years as ty  # noqa: E402
from streamselect.data import title_years as ty_data  # noqa: E402


def test_a_span_reads_first_dash_last_and_a_running_show_first_dash():
    assert ty.year_label(1995, 1995, False) == "1995"
    assert ty.year_label(2004, 2012, False) == "2004–2012"
    assert ty.year_label(1989, 2024, True) == "1989–", "no 'present': the dash says ongoing"


def test_a_span_counts_in_every_decade_it_touches_with_no_floor():
    assert ty.decades(2004, 2012, False) == ["2000s", "2010s"]
    assert ty.decades(1913, 1947, False) == ["1910s", "1920s", "1930s", "1940s"]
    assert ty.decades(2019, 2019, True, now=2026) == ["2010s", "2020s"], "running counts through now"


def test_a_title_is_tagged_with_every_decade_and_year_it_covers():
    assert ty.year_tags(2018, 2020, False) == [("decade", "2010s"), ("decade", "2020s"),
                                                ("year", "2018"), ("year", "2019"), ("year", "2020")]


@pytest.mark.parametrize("mode, count, want", [
    ("decade", 3, {2020, 2021, 2022, 2023, 2024, 2025, 2026}),
    ("last", 3, {2024, 2025, 2026}),
    ("last", 1, {2026}),            # "show the current year individually"
    ("none", 3, set()),
])
def test_which_single_years_recipes_show_is_a_setting(mode, count, want):
    assert ty.single_years(mode, count, now=2026) == want


def test_a_range_is_stored_smaller_first_whatever_order_it_was_written():
    assert ty.name_range("SPT - Highlights (2025-2024)") == (2024, 2025)
    assert ty.name_range("EN - Friends 4K (1994–2004)") == (1994, 2004)


@pytest.mark.parametrize("source, want", [("episodes", (1973, 1974)), ("name", (1973, 1975)),
                                          ("widest", (1973, 1975))])
def test_which_source_wins_is_a_setting(source, want):
    assert ty.combine((1973, 1974), (1973, 1975), source) == want


def _series(db, *, name, key="k|series", detected_year=None, source="s1", provider="p"):
    with db.session_scope() as s:
        s.add(ChannelDB(id=f"{provider}_{source}", source_id=source, provider_id=provider,
                        media_type="series", name=name, content_key=key, detected_year=detected_year))


def _episodes(db, dates, source="s1", provider="p"):
    from streamselect.core.database import EpisodeDB
    with db.session_scope() as s:
        for i, d in enumerate(dates):
            s.add(EpisodeDB(id=f"e{source}{i}", season_id=f"{source}_s1", series_id=source,
                            provider_id=provider, episode_id=str(i),
                            episode_num=i + 1, season_num=1, title=f"E{i}", air_date=d))


@pytest.mark.parametrize("mode, running", [("running", True), ("ended", False)])
def test_opening_a_series_gives_it_its_episodes_span(db, mode, running):
    _series(db, name="EN - South Park (1997)", detected_year="1997")
    _series(db, name="EN - South Park 4K (1997)", detected_year="1997", source="s2")   # another copy
    _episodes(db, ["1997-08-13", "2026-02-04"])
    with db.session_scope() as s:
        assert ty_data.apply_episode_years(s, "p", "s1", mode, now=2026)
    with db.session_scope(commit=False) as s:
        for cid in ("p_s1", "p_s2"):
            ch = s.get(ChannelDB, cid)
            assert (ch.detected_release_year, ch.detected_last_year) == (1997, 2026)
            assert bool(ch.detected_still_running) is running


def test_the_backfill_shares_a_range_with_every_copy_and_tags_each_decade(db):
    _series(db, name="EN - Friends (1994) (US)", key="friends|series", detected_year="1994")
    _series(db, name="EN - Friends 4K (1994–2004)", key="friends|series",
            detected_year="1994–2004", source="s2")
    TitleYearBackfillTask(db).run(lambda *_: None, lambda: False)
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "p_s1").detected_last_year == 2004, "the plain copy learns the range"
    assert sorted(_decade(db, "p_s1")) == ["1990s", "2000s"]


def test_discover_counts_every_year_of_a_span_and_offers_every_decade_with_data(db):
    from streamselect.core.discovery_engine import time_shelf_keys
    from streamselect.data.discover_queries import get_year_counts
    with db.session_scope() as s:
        s.add(ChannelDB(id="house", source_id="1", provider_id="p", media_type="series", name="House",
                        detected_release_year=2004, detected_last_year=2012))
        s.add(ChannelDB(id="lloyd", source_id="2", provider_id="p", media_type="movie", name="Safety Last",
                        detected_release_year=1923, detected_last_year=1923))
    with db.session_scope(commit=False) as s:
        counts = get_year_counts(s)
    assert counts[2004] == counts[2012] == 1 and counts[2013] == 0
    keys = time_shelf_keys(Counter(counts), 2026)
    assert "decade:1920" in keys, "one 1920s film is enough: no minimum"
    assert "decade:2000" in keys and "decade:2010" in keys


def test_recipes_order_decades_then_this_decades_years():
    from streamselect.gui.recipe_widgets import _decade_sort_key
    values = ["2024", "2020s", "1990s", "2020", "2010s"]
    assert sorted(values, key=_decade_sort_key) == ["1990s", "2010s", "2020s", "2020", "2024"]


def test_the_recipe_decade_tile_shows_the_picked_years_after_the_decades(qapp):
    from types import SimpleNamespace as NS
    from streamselect.gui.recipe_widgets import _ClusterGrid
    from streamselect.gui.weighted_tag_cloud import _TagButton
    from tests.conftest import destroy_widget
    grid = _ClusterGrid()
    try:
        grid.single_years = {2025, 2026}
        data = {"decade": [NS(value="2020s", channel_count=9), NS(value="1990s", channel_count=4)],
                "year": [NS(value="2026", channel_count=3), NS(value="2025", channel_count=2),
                         NS(value="2019", channel_count=8)]}
        grid.set_clusters(data, {}, {})
        tile = next(t for t in grid.tiles() if t._facet == "decade")
        got = []
        tile.tag_clicked.connect(lambda facet, value: got.append((facet, value)))
        chips = tile.findChildren(_TagButton)
        assert [b._value for b in chips] == ["1990s", "2020s", "2025", "2026"], "2019 is not picked"
        next(b for b in chips if b._value == "2026").click()
        assert got == [("year", "2026")], "a year chip adds a year ingredient"
    finally:
        destroy_widget(grid)


def test_a_bare_future_number_is_a_title_not_a_year():
    assert title_year({}, name="NF - 2036 Origin Unknown") is None
    assert title_year({}, name="|NL| 2099: The Soldier Protocol") is None
    assert title_year({}, name_year="2027", name="NL - A QUIET PLACE PART 3 (2027)") == 2027, \
        "an announced year in brackets still counts"


def test_a_live_channel_has_no_title_year():
    assert ty.ingest_years({}, name="(Victory+ 002) | (2098-12-31 08:00:01)", media_type="live") == (None, None)


def test_a_wrong_stored_future_year_is_not_kept():
    assert ty.ingest_years({}, name="NF - 2036 Origin Unknown", known_last=2036) == (None, None)
    assert ty.ingest_years({}, name_year="1997", name="EN - South Park (1997)", known_last=2025) == (1997, 2025)


def test_a_title_number_beside_a_year_is_not_a_range():
    assert ty.name_range("|AR| LX 2048 - 2020") is None
    assert ty.ingest_years({}, name_year="2020", name="|AR| LX 2048 - 2020", known_last=2048) == (2020, 2020)
