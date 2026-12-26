"""Library Breakdown's Genres, Languages, Kinds, Copies and Exclusions tabs (LB-Q1-Q10).

Real file database and the real widget. The rule that matters most: a count opens
exactly the titles it counted, excluded ones included ("it's analytics", owner).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from streamselect.core.config import Config
from streamselect.core.repositories.tag import TagRepository
from streamselect.data import library_copies as lc
from streamselect.data import library_exclusions as lx
from streamselect.data import library_facets as lf
from streamselect.gui.analytics_parts import LinkLabel
from tests.conftest import attach_data, inline_run_data
from tests.library_builder import seed
from tests.test_library_breakdown import _click, _labels, _open, _read


@pytest.fixture
def library(db):
    with seed(db) as lib:
        lib.source("p")
        lib.source("off", active=False)
        tags = TagRepository(lib.session)

        def add(cid, title, *links, **fields):
            fields.setdefault("category", "C")
            row = lib.channel(title, id=cid, **fields)
            tags.set_content_tags(row.id, list(links))

        add("m1", "Heat", ("genre", "Crime", "metadata"), ("genre", "Crime", "provider_category"),
            ("language", "English", "name_parse"), content_key="tmdb:1|movie", detected_prefix="EN")
        add("m2", "Heat", ("genre", "Crime", "provider_category"), ("language", "French", "region_inference"),
            content_key="tmdb:1|movie", detected_prefix="FR", category="FR")
        add("m3", "HEAT 4K", ("language", "French", "region_inference"), content_key="tmdb:1|movie",
            detected_prefix="FR", category="FR")
        add("m4", "Alien", ("genre", "Horror", "name_parse"), content_key="alien|movie|1979")
        for n in (1, 2, 3):
            add(f"e{n}", "Show", content_key="show|movie|", detected_episode=str(n), detected_prefix="FR")
        add("l1", "Kids One", ("category", "Kids", "header"), media_type="live", content_key="kids one|live")
        add("gone", "Heat", ("genre", "Crime", "metadata"), source="off", content_key="tmdb:1|movie")
    return db


def _config(tmp_path):
    return Config(config_dir=tmp_path, global_filter_excluded_prefixes=["FR", "ZZ"],
                  global_filter_excluded_channel_categories=["Kids"], show_ended_events=True,
                  hide_upcoming_events=False)


def test_a_tag_counts_once_under_its_strongest_evidence_on_enabled_sources(library):
    genres = _read(library, lf.facet, kind="genre", media=lf.TITLES)
    assert (genres.total, genres.missing) == (7, 4)
    assert [(r.value, r.channels, dict(r.decided_by)) for r in genres.rows] == [
        ("Crime", 2, {lf.INFO: 1, lf.COLLECTION: 1}), ("Horror", 1, {lf.NAME: 1})]
    assert genres.decided == {lf.INFO: 1, lf.COLLECTION: 1, lf.NAME: 1}
    assert _read(library, lf.collections, kind="language", value="French") == (("FR", 2),)


def test_every_feeder_the_app_stores_has_words():
    from streamselect.core.tag_source import FEEDER_CODES
    assert {f for _, _, feeders in lf.EVIDENCE for f in feeders} == set(FEEDER_CODES)


def test_copies_share_a_key_and_episodes_filed_as_movies_are_not_copies(library):
    data = _read(library, lc.copies, shown=60)
    assert (data.listings, data.titles, data.by_number) == (5, 3, 3)
    assert [(t.name, t.copies, t.by_number) for t in data.most_copied["movie"]] == [("Heat", 3, True)]
    assert data.episodes == (("show|movie|", "Show", 3),)
    assert sum(b.listings for b in data.bands) == data.listings
    assert sorted(_read(library, lc.copy_ids, media="movie", fewest=3, most=4)) == ["m1", "m2", "m3"]


def test_each_exclusion_is_counted_alone_and_adds_up_to_what_the_lists_hide(library, tmp_path):
    from streamselect.core.database import ChannelDB
    from streamselect.core.visibility_resolver import resolve_scope
    from streamselect.data.conditions.channel_visibility import apply
    cfg = _config(tmp_path)
    data = _read(library, lx.exclusions, config=cfg)
    assert {r.key: (r.hides, r.only) for r in data.rules} == {
        "codes": (5, 5), "categories": (1, 1), "adult": (0, 0), "you": (0, 0)}
    with library.session_scope(commit=False) as s:
        shown = apply(s.query(ChannelDB.id), resolve_scope(s, cfg, excluded_provider_ids=["off"])).count()
    assert data.total - data.hidden == shown == 2
    parts = _read(library, lx.rule_parts, config=cfg, key="codes")
    assert ([(value, n) for _, value, n in parts.parts], parts.chosen) == ([("FR", 5)], 3), "FR also covers FRA"
    assert sorted(_read(library, lx.exclusion_ids, config=cfg, which="shown")) == ["m1", "m4"]


@pytest.fixture
def view(library, qapp, owned_widgets, tmp_path):
    from streamselect.gui.library_breakdown_view import LibraryBreakdownView
    v = owned_widgets.own(LibraryBreakdownView(attach_data(
        SimpleNamespace(config=_config(tmp_path), _run_data=inline_run_data(library)), library)))
    v.resize(1500, 1000)
    v.show()
    v.on_activate()
    qapp.processEvents()
    return v


@pytest.mark.parametrize("tab", ["Genres", "Languages and regions", "Kinds and formats", "Copies", "Exclusions"])
def test_every_count_opens_as_many_titles_as_it_says(view, qapp, tab):
    _open(view, tab, qapp)
    got = []
    view.browse_requested.connect(lambda label, ids: got.append((label, len(set(ids)))))
    links = [w for w in view.findChildren(LinkLabel) if w.isVisible() and w.text().isdigit()]
    assert links
    for link in links:
        _click(link)
        label, opened = got[-1]
        # a band counts titles; its click lists all their copies
        assert opened == int(link.text()) or (": " in label and opened >= int(link.text())), (label, link.text())


def test_a_tab_is_read_when_it_is_opened_and_only_once(view, qapp, monkeypatch):
    reads = []
    real = view.main_window._run_data
    monkeypatch.setattr(view.main_window, "_run_data", lambda *a, **k: (reads.append(1), real(*a, **k)))
    assert not _labels(view, "How many copies")
    _open(view, "Copies", qapp)
    assert _labels(view, "How many copies") and len(reads) == 1
    _open(view, "Sports", qapp)
    _open(view, "Copies", qapp)
    assert len(reads) == 1


def test_choosing_a_genre_moves_the_bold_name_and_the_card_beside_it(view, qapp):
    _open(view, "Genres", qapp)
    assert _labels(view, "Crime · where it is") and not isinstance(_labels(view, "Crime")[0], LinkLabel)
    _click(_labels(view, "Horror")[0])
    qapp.processEvents()
    assert _labels(view, "Horror · where it is") and not _labels(view, "Crime · where it is")
    assert isinstance(_labels(view, "Crime")[0], LinkLabel) and not isinstance(_labels(view, "Horror")[0], LinkLabel)


def test_the_bar_is_level_with_its_row(view, qapp):
    from streamselect.gui.progress_paint import ProgressBar
    _open(view, "Genres", qapp)
    middle = lambda w: w.mapTo(view, w.rect().center()).y()      # noqa: E731
    name = _labels(view, "Crime")[0]
    bar = min((b for b in view.findChildren(ProgressBar) if b.isVisible()), key=lambda b: abs(middle(b) - middle(name)))
    assert abs(middle(bar) - middle(name)) <= 2


def test_more_ids_than_sqlite_takes_as_values_still_filter(library, monkeypatch):
    from streamselect.core.database import ChannelDB
    from streamselect.data.conditions import identity
    monkeypatch.setattr(identity, "_ONE_VALUE_PAST", 2)
    ids = ["m1", "m2", "m3", "gone"]
    with library.session_scope(commit=False) as s:
        assert sorted(c for (c,) in s.query(ChannelDB.id).filter(identity.id_among(ChannelDB.id, ids))) == sorted(ids)


def test_the_list_shows_excluded_titles_and_never_calls_the_next_page_filtered(library):
    from streamselect.core.repositories import RepositoryFactory
    from streamselect.data.channel_list import query_channels
    params = {"provider_id": None, "media_types": ["live"], "force_adult_ids": None, "invert_prefix_filters": False,
              "include_untagged": True, "adult_mode": "all", "source_categories": None, "page_size": 2,
              "hide_watched": False, "excluded_prefixes": {"FR"}, "context_id_filter": {"m1", "m2", "m3"},
              "id_filter_show_all": True}
    with library.session_scope(commit=False) as s:
        rows, said = query_channels(RepositoryFactory(s), dict(params))
        assert len(rows) == 2 and said["filtered_out_count"] == 0
        rows, _ = query_channels(RepositoryFactory(s), {**params, "page_size": 100})
        assert {r.id for r in rows} == {"m1", "m2", "m3"}


def test_a_breakdown_click_lists_everything_and_the_next_chip_does_not():
    from streamselect.gui.main_window_nav import _NavMixin
    host = SimpleNamespace(_context_filter_label=SimpleNamespace(setText=lambda t: None),
                           _context_filter_chip=SimpleNamespace(show=lambda: None),
                           _save_search_state=lambda: None, switch_to_list_view=lambda: None, load_channels=lambda: None)
    host._reset_context_filters = lambda: _NavMixin._reset_context_filters(host)
    _NavMixin._activate_context_filter(host, "Comedy", _details_id_filter={"a"}, _id_filter_show_all=True)
    assert host._id_filter_show_all is True
    _NavMixin._activate_context_filter(host, "Genre: Drama", _details_genre_filter="Drama")
    assert host._id_filter_show_all is False
