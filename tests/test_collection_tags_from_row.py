"""The migration that rebuilds collection tags from the collection each row shows.

Real Database on a file. The library holds the old wording ("Ar-Sub", "Series")
plus a user-made link, and one exclusion keyed on an old tag; after the run every
row's tag is its chip's collection, the user link is still there, and the
exclusion hides the same channels under the new name.
"""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import text

from streamselect.core.database import ChannelDB, Database
from streamselect.core.migrations.collection_tags_from_row import (
    CURRENT_VERSION, CollectionTagsFromRowTask)


def _library(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lib.db'}")
    db.create_tables()
    with db.session_scope() as session:
        for cid, key, pid, coll in [("a", 1, "p1", "AMAZON PRIME"), ("b", 2, "p1", "Amazon Prime"),
                                    ("c", 3, "p1", None), ("d", 4, "p2", "APPLE TV+")]:
            session.add(ChannelDB(id=cid, channel_key=key, provider_id=pid, name=cid,
                                  source_id=cid, media_type="movie", detected_collection=coll))
    with db.engine.begin() as conn:
        conn.execute(text("INSERT INTO tags (id, type, value) VALUES "
                          "(10, 'collection', 'Ar-Sub'), (11, 'collection', 'Series'), "
                          "(12, 'collection', 'My Picks'), (13, 'genre', 'Drama')"))
        conn.execute(text("INSERT INTO content_tags (channel_key, tag_id, source, feeders) VALUES "
                          "(1, 10, 0, '1'), (2, 10, 0, '1'), (3, 11, 0, '6'), "
                          "(1, 12, 1, '13'), (1, 13, 0, '5')"))
    return db


def _collections(db):
    with db.engine.connect() as conn:
        return sorted(conn.execute(text(
            "SELECT ct.channel_key, t.value, ct.source FROM content_tags ct "
            "JOIN tags t ON t.id = ct.tag_id WHERE t.type = 'collection'")).all())


def test_tags_become_the_rows_collection(tmp_path):
    db = _library(tmp_path)
    config = SimpleNamespace(global_filter_excluded_collections=[["p1", "Ar-Sub"]],
                             collection_tags_version=0, save=lambda: None)
    task = CollectionTagsFromRowTask(db, config=config)
    assert task.needs_run(config)

    task.run(lambda *_: None, lambda: False)
    task.on_completed(config)

    # One tag per collection whatever the case (the most common spelling wins a
    # tie by name), the user's own link kept, the generic "Series" gone.
    assert _collections(db) == [(1, "AMAZON PRIME", 0), (1, "My Picks", 1),
                                (2, "AMAZON PRIME", 0), (4, "APPLE TV+", 0)]
    assert config.global_filter_excluded_collections == [["p1", "AMAZON PRIME"]]
    assert config.collection_tags_version == CURRENT_VERSION
    assert not task.needs_run(config)
    with db.engine.connect() as conn:   # other facets untouched
        assert conn.execute(text("SELECT COUNT(*) FROM content_tags WHERE tag_id = 13")).scalar() == 1


def test_an_exclusion_with_no_channels_left_is_kept_as_it_was(tmp_path):
    db = _library(tmp_path)
    config = SimpleNamespace(global_filter_excluded_collections=[["p9", "Gone"]],
                             collection_tags_version=0, save=lambda: None)
    task = CollectionTagsFromRowTask(db, config=config)
    task.run(lambda *_: None, lambda: False)
    task.on_completed(config)
    assert config.global_filter_excluded_collections == [["p9", "Gone"]]
