"""Scrolling a collapsed list works out its order once, not once a page.

Every page grouped the whole library again: 0.89 s each on 139,000 titles.
"""

from __future__ import annotations

import pytest
from sqlalchemy import event

from streamselect.core.database import ChannelDB, ContentTagDB, Database, TagDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.repositories.list_order import ListOrder
from tests.library_builder import seed


@pytest.fixture
def library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'order.db'}")
    db.create_tables()
    with seed(db) as lib:
        lib.source("p1")
    with db.session_scope() as s:
        for i in range(23):
            for q in ("HD", "SD")[: 1 + i % 2]:
                s.add(ChannelDB(id=f"{q}{i:02d}", channel_key=f"{q}{i:02d}", source_id=f"{q}{i}", provider_id="p1",
                                name=f"Title {i:02d}", detected_title="T", media_type="movie", category="",
                                detected_quality=q, content_key=f"k{i:02d}"))
    with db.session_scope() as s:
        groupings = []
        event.listen(db.engine, "before_cursor_execute",
                     lambda *a: groupings.append(a[2]) if "GROUP BY" in a[2] else None)
        yield RepositoryFactory(s).channels, s, groupings
    db.close()


def _page(channels, offset, order):
    return [(c.id, c._variant_count) for c in
            channels.get_all(collapse_variants=True, limit=5, offset=offset, order=order)]


def test_pages_match_the_old_ones_and_the_library_is_grouped_once(library):
    channels, _s, groupings = library
    each = [_page(channels, off, None) for off in range(0, 25, 5)]
    groupings.clear()
    order = ListOrder()
    assert [_page(channels, off, order) for off in range(5, 25, 5)] == each[1:]
    assert len(groupings) == 1
    assert len(order.page(20, 5)) == 3          # the last page is short: the list ends there


def test_the_first_page_alone_reads_no_more_than_it_did(library):
    channels, _s, _g = library
    order = ListOrder()
    _page(channels, None, order)
    _page(channels, 0, order)
    assert not order.known


def test_a_row_hidden_or_gone_since_is_left_out_and_keeps_its_place(library):
    from streamselect.data.channel_list import query_channels_page

    channels, s, _g = library
    order = ListOrder()
    _page(channels, 5, order)
    channels.set_hidden("HD10", True)
    s.query(ChannelDB).filter_by(id="HD12").delete()
    s.flush()
    dtos, more, taken = query_channels_page(
        RepositoryFactory(s), {"collapse_variants": True, "adult_mode": "all", "list_order": order}, 10, 5)
    assert [d.id for d in dtos] == ["HD11", "HD13", "HD14"]
    assert taken == 5 and more                  # else the list would stop here, short of its end


def test_a_recipes_later_pages_match_the_old_ones_and_group_once(library):
    channels, s, _g = library
    tags = RepositoryFactory(s).tags
    drama = TagDB(type="genre", value="Drama")       # a recipe reads tagged titles
    s.add(drama)
    s.flush()
    s.add_all(ContentTagDB(channel_key=ch.channel_key, tag_id=drama.id, source="generated", feeders=["genre"])
              for ch in s.query(ChannelDB))
    s.flush()

    def page(offset, order=None):
        return [(c.channel_id, c.variant_count) for c in tags.sample_channels_by_tag_facets(
            {"genre": {"Drama"}}, {}, limit=5, offset=offset, collapse_variants=True, order=order)]
    each = [page(off) for off in range(5, 25, 5)]
    groupings = []                                   # it collapses with a window, not GROUP BY
    event.listen(s.get_bind(), "before_cursor_execute",
                 lambda *a: groupings.append(a[2]) if "PARTITION BY" in a[2] else None)
    order = ListOrder()
    assert [page(off, order) for off in range(5, 25, 5)] == each and each[0]
    assert len(groupings) == 1
