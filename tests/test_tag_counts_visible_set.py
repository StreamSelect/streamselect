"""Tag counts over every type check visibility once per channel (``wide=True``).

Joining channels per TAG LINK evaluated every visibility axis ~6 times per
channel (3M links): the Recipes overview took 6.0 s, now 3.25 s, with identical
counts on a 500k-channel library. Both forms must keep agreeing, so this checks
them against each other on a library with each axis in play, and that a tie at a
top-N cut always keeps the same value.
"""

from __future__ import annotations

from sqlalchemy import text

from streamselect.core.database import ChannelDB, Database, ProviderDB
from streamselect.core.repositories.tag import TagRepository


def _library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'tags.db'}")
    db.create_tables()
    with db.session_scope() as session:
        session.add_all([ProviderDB(id="p", name="Shown", type="xtream", url="http://example.com"),
                         ProviderDB(id="gone", name="Hidden", type="xtream", url="http://example.com")])
        rows = [("a", "p", "EN", False), ("b", "p", "EN", False), ("c", "p", "DE", False),
                ("d", "p", "EN", True), ("e", "gone", "EN", False), ("f", "p", "EN", False)]
        for cid, pid, prefix, hidden in rows:
            session.add(ChannelDB(id=cid, provider_id=pid, source_id=cid, name=cid.upper(),
                                  media_type="movie", detected_prefix=prefix, is_hidden=hidden))
    with db.session_scope() as session:
        tags = TagRepository(session)
        links = {"a": ["Drama", "Comedy"], "b": ["Drama"], "c": ["Drama"], "d": ["Drama"],
                 "e": ["Drama"], "f": ["Comedy", "Horror"]}
        for cid, genres in links.items():
            key = session.execute(text("SELECT channel_key FROM channels WHERE id = :i"),
                                  {"i": cid}).scalar()
            for g in genres:
                session.execute(text("INSERT INTO content_tags (channel_key, tag_id, source, feeders) "
                                     "VALUES (:k, :t, 0, '1')"),
                                {"k": key, "t": tags.get_or_create_tag_id("genre", g)})
    return db


SCOPE = {"excluded_provider_ids": ["gone"], "excluded_prefixes": {"DE"}}


def test_the_wide_and_narrow_forms_count_the_same(tmp_path):
    db = _library(tmp_path)
    with db.session_scope(commit=False) as session:
        tags = TagRepository(session)
        narrow = {d.value: d.channel_count for d in tags.get_tag_counts_for_facet("genre", **SCOPE)}
        wide = {d.value: d.channel_count
                for d in tags.get_top_tags_per_facet(["genre"], 10, **SCOPE)["genre"]}
    # Hidden (d), a hidden source (e) and an excluded language (c) never count.
    assert narrow == wide == {"Drama": 2, "Comedy": 2, "Horror": 1}


def test_a_tie_at_the_cut_keeps_the_same_value(tmp_path):
    db = _library(tmp_path)
    with db.session_scope(commit=False) as session:
        tags = TagRepository(session)
        top = tags.get_top_tags_per_facet(["genre"], 1, **SCOPE)["genre"]
        cloud = tags.get_tag_counts_for_facet("genre", limit=1, **SCOPE)
    assert [d.value for d in top] == [d.value for d in cloud] == ["Comedy"]   # 2 = 2: by name
