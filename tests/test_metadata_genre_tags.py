"""Metadata genres live in the genre tags, the one place genre is read from.

On the owner's library 3,498 channels had metadata genres and no genre tag, and
"Star Trek: First Contact" was tagged Science Fiction without the Action and
Adventure its metadata listed.
"""
import json
import uuid

from sqlalchemy import text

from streamselect.core.database import ChannelDB, MetadataDB
from streamselect.core.migrations.metadata_genre_tags_backfill import MetadataGenreTagsBackfillTask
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
    with db.session_scope() as s:
        mid = str(uuid.uuid4())
        s.add(MetadataDB(id=mid, title="Star Trek: First Contact", genres=genres, source="provider"))
        ch = ChannelDB(id=str(uuid.uuid4()), source_id="1", provider_id="p", media_type="movie",
                       name="EN - Star Trek: First Contact (1996)", metadata_id=mid)
        s.add(ch)
        s.flush()
        if tagged:
            RepositoryFactory(s).tags.set_content_tags(ch.id, [("genre", g, "provider_category") for g in tagged])
        return ch.id


def test_metadata_genres_become_tags_in_listed_order_and_normalized():
    items = metadata_genre_tags(["Science Fiction", "Drame", "N/A", "Action, Adventure"])
    assert [(i[1], i[2], i[4]) for i in items] == [
        ("Science Fiction", "metadata", 0), ("Drama", "metadata", 1),
        ("Action", "metadata", 3), ("Adventure", "metadata", 3)]


def test_the_backfill_adds_the_missing_genres_and_keeps_the_existing_ones(db):
    cid = _film(db, ["Science Fiction", "Action", "Adventure"], tagged=("Science Fiction",))
    task = MetadataGenreTagsBackfillTask(db)
    from types import SimpleNamespace
    assert task.needs_run(SimpleNamespace(metadata_genre_tags_backfill_version=0))
    task.run(lambda *_: None, lambda: False)
    got = _genres(db, cid)
    assert set(got) == {"Science Fiction", "Action", "Adventure"}
    assert "provider_category" in got["Science Fiction"] and "metadata" in got["Science Fiction"], \
        "two sources agreeing are both recorded on the one tag"
    assert not task.needs_run(SimpleNamespace(metadata_genre_tags_backfill_version=1))


def test_a_retag_keeps_metadata_genres(db):
    cid = _film(db, json.loads('["Thriller"]'))
    MetadataGenreTagsBackfillTask(db).run(lambda *_: None, lambda: False)
    with db.session_scope() as s:
        RepositoryFactory(s).tags.delete_generated_for_channels([cid])
    assert set(_genres(db, cid)) == {"Thriller"}
