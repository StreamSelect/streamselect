"""The genre tags are the one place genre lives: complete, and in the source's order.

On the owner's library 3,498 channels had metadata genres and no genre tag, and
"Star Trek: First Contact" was tagged Science Fiction without the Action and
Adventure its metadata listed.
"""
import json
import uuid

from sqlalchemy import text

from streamselect.core.database import ChannelDB, MetadataDB
from streamselect.core.migrations.genre_tags_backfill import GenreTagsBackfillTask
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.tag_decomposer import metadata_genre_tags
from streamselect.core.tag_source import decode_feeders


def _genres(db, cid):
    with db.engine.connect() as conn:
        return {v: decode_feeders(f) for v, f in conn.execute(text(
            "SELECT t.value, ct.feeders FROM content_tags ct JOIN tags t ON t.id = ct.tag_id "
            "JOIN channels c ON c.channel_key = ct.channel_key "
            "WHERE t.type = 'genre' AND c.id = :c"), {"c": cid}).all()}


def _film(db, genres, tagged=()):
    """A title whose details were saved before genre moved to the tags: an
    upgraded library still has the ``metadata.genres`` column, holding them."""
    with db.engine.begin() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(metadata)"))}
        if "genres" not in cols:
            conn.execute(text("ALTER TABLE metadata ADD COLUMN genres TEXT"))
    with db.session_scope() as s:
        mid = str(uuid.uuid4())
        s.add(MetadataDB(id=mid, title="Star Trek: First Contact", source="provider"))
        ch = ChannelDB(id=str(uuid.uuid4()), source_id="1", provider_id="p", media_type="movie",
                       name="EN - Star Trek: First Contact (1996)", metadata_id=mid)
        s.add(ch)
        s.flush()
        if tagged:
            RepositoryFactory(s).tags.set_content_tags(ch.id, [("genre", g, "provider_category") for g in tagged])
        cid = ch.id
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE metadata SET genres = :g WHERE id = :m"), {"g": json.dumps(genres), "m": mid})
    return cid


def test_metadata_genres_become_tags_in_listed_order_and_normalized():
    items = metadata_genre_tags(["Science Fiction", "Drame", "N/A", "Action, Adventure"])
    assert items == [("genre", "Science Fiction", "metadata"), ("genre", "Drama", "metadata"),
                     ("genre", "Action", "metadata"), ("genre", "Adventure", "metadata")]


def test_the_backfill_adds_the_missing_genres_and_keeps_the_existing_ones(db):
    cid = _film(db, ["Science Fiction", "Action", "Adventure"], tagged=("Science Fiction",))
    task = GenreTagsBackfillTask(db)
    from types import SimpleNamespace
    assert task.needs_run(SimpleNamespace(genre_tags_backfill_version=0))
    task.run(lambda *_: None, lambda: False)
    got = _genres(db, cid)
    assert set(got) == {"Science Fiction", "Action", "Adventure"}
    assert "provider_category" in got["Science Fiction"] and "metadata" in got["Science Fiction"], \
        "two sources agreeing are both recorded on the one tag"
    assert not task.needs_run(SimpleNamespace(genre_tags_backfill_version=2))
    with db.engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM metadata WHERE genres IS NOT NULL")).scalar() == 0, \
            "the old column is emptied once its genres are tags"
    assert not task.needs_run(SimpleNamespace(genre_tags_backfill_version=1)), \
        "a library that ran version 1 has nothing left once the column is empty"


def test_a_fresh_database_has_nothing_to_convert(db):
    from types import SimpleNamespace
    assert not GenreTagsBackfillTask(db).needs_run(SimpleNamespace(genre_tags_backfill_version=0))


def test_a_retag_keeps_metadata_genres(db):
    cid = _film(db, json.loads('["Thriller"]'))
    GenreTagsBackfillTask(db).run(lambda *_: None, lambda: False)
    with db.session_scope() as s:
        RepositoryFactory(s).tags.delete_generated_for_channels([cid])
    assert set(_genres(db, cid)) == {"Thriller"}


def _old_columns(db):
    """An upgraded library: the two name-derived genre columns still exist."""
    with db.engine.begin() as conn:
        for col in ("detected_genre", "detected_genres"):
            conn.execute(text(f"ALTER TABLE channels ADD COLUMN {col} TEXT"))
        conn.execute(text("CREATE INDEX ix_channels_detected_genre ON channels (detected_genre)"))


def test_an_upgraded_library_keeps_its_genre_order_and_loses_the_old_columns(db):
    from streamselect.core.genres import genres_of
    _old_columns(db)
    with db.session_scope() as s:
        ch = ChannelDB(id=str(uuid.uuid4()), source_id="2", provider_id="p", media_type="series",
                       name="EN - Survivor")
        s.add(ch)
        s.flush()
        RepositoryFactory(s).tags.set_content_tags(
            ch.id, [("genre", "Reality", "genre"), ("genre", "Action & Adventure", "genre")])
        cid = ch.id
        # A genre only the old column has (measured: one channel in 499k).
        other = ChannelDB(id=str(uuid.uuid4()), source_id="3", provider_id="p", media_type="movie",
                          name="EN - Odd")
        s.add(other)
        s.flush()
        oid = other.id
    with db.engine.begin() as conn:
        conn.execute(text("UPDATE channels SET detected_genres = :g WHERE id = :c"),
                     {"g": '["Reality", "Action & Adventure"]', "c": cid})
        conn.execute(text("UPDATE channels SET detected_genres = :g WHERE id = :c"),
                     {"g": '["Western"]', "c": oid})
    with db.session_scope() as s:
        assert genres_of(s, cid) == ("Action & Adventure", "Reality"), "unordered links read alphabetically"
    task = GenreTagsBackfillTask(db)
    from types import SimpleNamespace
    assert task.needs_run(SimpleNamespace(genre_tags_backfill_version=0))
    task.run(lambda *_: None, lambda: False)
    with db.session_scope() as s:
        assert genres_of(s, cid) == ("Reality", "Action & Adventure")
        assert genres_of(s, oid) == ("Western",), "the old column's genre moved into the tags"
    with db.engine.connect() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(channels)"))}
    assert not cols & {"detected_genre", "detected_genres"}, "the old columns are gone"


def test_ingestion_gives_genres_the_source_order():
    from streamselect.core.migrations.tag_backfill import _collect_tags
    items = _collect_tags(config=None, category=None, source_category=None, detected_prefix=None,
                          detected_quality=None, detected_region=None, detected_year=None,
                          raw_data={"genre": "Reality, Action & Adventure"}, media_type="series")
    order = {i[1]: i[4] for i in items if i[0] == "genre"}
    assert order["Reality"] < order["Action & Adventure"]
