"""What the status line calls "filtered out", and what hiding a channel does to the list."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from streamselect.core.database import Database
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.channel_list import query_channels
from streamselect.gui.channel_list_model import ChannelListModel
from streamselect.gui.main_window_channels import _ChannelListMixin
from streamselect.gui.main_window_favorites import _FavoritesMixin
from tests.conftest import channel_query_params
from tests.library_builder import seed


@pytest.fixture
def db(tmp_path):
    database = Database(f"sqlite:///{tmp_path / 't.db'}")
    database.create_tables()
    yield database
    database.engine.dispose()


def _load(db, **params):
    with db.session_scope(commit=False) as session:
        return query_channels(RepositoryFactory(session), channel_query_params(**params))


def _label(shown: int, total: int, params: dict) -> str:
    """The real label code over a list showing *shown* rows."""
    texts = []
    host = SimpleNamespace(
        channel_model=SimpleNamespace(loaded_count=lambda: shown),
        stats_label=SimpleNamespace(setText=texts.append),
        _stats_total_channels=total,
        _stats_filtered_out=(params["filtered_out_count"],
                             bool(params.get("hidden_by_search_is_floor"))))
    _ChannelListMixin._refresh_channel_stats_label(host)
    return texts[-1]


def test_a_clicked_set_longer_than_one_page_has_nothing_filtered_out(db):
    with seed(db) as lib:
        ids = {lib.channel(f"Film {i}").id for i in range(5)}
    rows, out = _load(db, context_id_filter=ids, id_filter_show_all=True, page_size=3)
    assert (len(rows), out["total_channels"], out["filtered_out_count"]) == (3, 5, 0)
    assert _label(3, 5, out) == "Showing 3 of 5 channels"


def test_a_filtered_set_longer_than_one_page_counts_only_what_the_filters_removed(db):
    with seed(db) as lib:
        ids = {lib.channel(f"Film {i}").id for i in range(5)}
        ids |= {lib.channel("Show", media_type="series").id}
    rows, out = _load(db, context_id_filter=ids, media_types=["movie"], page_size=3)
    assert (len(rows), out["filtered_out_count"]) == (3, 1)
    assert _label(3, 6, out) == "Showing 3 of 6 channels · 1 filtered out"


def test_the_total_leaves_out_a_disabled_source(db):
    with seed(db) as lib:
        lib.channel("Here")
        lib.source("off", active=False)
        lib.channel("Gone", source="off")
    _rows, out = _load(db)
    assert out["total_channels"] == 1


def test_favorites_leave_out_hidden_ones_and_keep_their_order(db):
    with seed(db) as lib:
        lib.channel("Zulu", is_favorite=True)
        lib.channel("Alpha", is_favorite=True)
        lib.channel("Hidden", is_favorite=True, is_hidden=True)
        lib.channel("Plain")
    with db.session_scope(commit=False) as session:
        names = [c.name for c in RepositoryFactory(session).channels.get_favorites()]
    assert names == ["Alpha", "Zulu"]


def _list_host(db, qapp, **params):
    rows, out = _load(db, page_size=3, **params)
    model = ChannelListModel()
    model.set_channels(rows, provider_icon_map={}, show_provider_icon=False, has_more=True,
                       next_offset=out["raw_fetched"], query_params=out)
    reloads, labels = [], []
    host = SimpleNamespace(channel_model=model, _stats_total_channels=out["total_channels"],
                           load_channels=lambda **kw: reloads.append(kw),
                           _refresh_channel_stats_label=lambda: labels.append(1))
    return host, model, rows, reloads


def test_hiding_takes_one_row_away_and_the_next_page_skips_nothing(db, qapp):
    with seed(db) as lib:
        for i in range(6):
            lib.channel(f"Film {i}")
    host, model, rows, reloads = _list_host(db, qapp)
    asked = []
    model.page_requested.connect(lambda _p, offset, _n: asked.append(offset))
    _FavoritesMixin._drop_hidden_rows(host, [rows[1].id])
    assert reloads == [] and model.loaded_count() == 2 and host._stats_total_channels == 5
    model.fetchMore()
    assert asked == [2]


def test_hiding_a_title_with_other_copies_asks_the_query_which_comes_next(db, qapp):
    with seed(db) as lib:
        for quality in ("HD", "4K"):
            lib.channel("Heat", detected_quality=quality, content_key="heat|movie")
    host, model, rows, reloads = _list_host(db, qapp, collapse_variants=True)
    assert rows[0].variant_count == 2
    _FavoritesMixin._drop_hidden_rows(host, [rows[0].id])
    assert reloads == [{"keep_rows": True}]


def test_a_channel_hidden_from_history_that_is_not_in_the_list_changes_nothing(db, qapp):
    with seed(db) as lib:
        lib.channel("Film")
    host, model, _rows, reloads = _list_host(db, qapp)
    _FavoritesMixin._drop_hidden_rows(host, ["elsewhere"])
    assert reloads == [] and model.loaded_count() == 1 and host._stats_total_channels == 1
