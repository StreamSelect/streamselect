"""Rating, TMDb id and "restricted" each have one home on the channel.

Measured on a 499k-channel library: the details copy of the rating disagreed
with the channel's on 86 titles, the details copy of the TMDb id was the stale
one in all 10 disagreements, and two adult gates read only the provider's flag
(Favorites/Queue and History), so 254 name-detected titles slipped through.
"""
from types import SimpleNamespace

from sqlalchemy import text

from streamselect.core.database import ChannelDB
from streamselect.core.migrations.retired_columns import RetiredColumnsTask
from streamselect.metadata_providers.base import MetadataResult


def _save(db, cid, result):
    from streamselect.core.metadata_manager import MetadataManager, MetadataProviderRegistry
    mgr = MetadataManager(MetadataProviderRegistry(), db)
    with db.session_scope() as s:
        mgr._save_metadata_cache(s, s.get(ChannelDB, cid), result)


def test_the_details_rating_fills_in_only_when_the_list_gave_none(db):
    with db.session_scope() as s:
        s.add(ChannelDB(id="listed", source_id="1", provider_id="p", name="A", media_type="movie",
                        detected_rating=8.0))
        s.add(ChannelDB(id="bare", source_id="2", provider_id="p", name="B", media_type="movie"))
    _save(db, "listed", MetadataResult(title="A", rating=9.0))
    _save(db, "bare", MetadataResult(title="B", rating=6.5))
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "listed").detected_rating == 8.0, "the list's rating wins"
        assert s.get(ChannelDB, "bare").detected_rating == 6.5


def test_a_details_tmdb_id_fills_in_and_rekeys_the_title(db):
    with db.session_scope() as s:
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", name="EN - Inception (2010)",
                        detected_title="Inception", detected_year="2010", media_type="movie",
                        content_key="inception|movie|2010"))
    _save(db, "c1", MetadataResult(title="Inception", tmdb_id="27205"))
    with db.session_scope(commit=False) as s:
        ch = s.get(ChannelDB, "c1")
        assert ch.detected_tmdb_id == "27205"
        assert ch.content_key.startswith("tmdb:27205"), "the id changes the title's key"


def test_the_providers_flag_and_the_name_detection_are_one_restricted_value(db):
    from streamselect.core.repositories import RepositoryFactory
    with db.session_scope() as s:
        s.add(ChannelDB(id="flagged", source_id="1", provider_id="p", name="Plain Name",
                        media_type="live", raw_data={"is_adult": "1"}))
        s.add(ChannelDB(id="plain", source_id="2", provider_id="p", name="News", media_type="live",
                        raw_data={}))
    with db.session_scope() as s:
        RepositoryFactory(s).channels.update_detected_prefixes()
    with db.session_scope(commit=False) as s:
        assert s.get(ChannelDB, "flagged").detected_restricted is True
        assert s.get(ChannelDB, "plain").detected_restricted is False
        # Favorites/History's gate read the provider's flag alone; it reads the one value now.
        repo = RepositoryFactory(s).channels
        q = repo._apply_adult_filter(s.query(ChannelDB.id), "hide")
        assert {r[0] for r in q.all()} == {"plain"}


def test_an_upgraded_library_carries_what_only_the_retired_copies_knew(db):
    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE metadata ADD COLUMN rating FLOAT"))
        conn.execute(text("ALTER TABLE metadata ADD COLUMN tmdb_id TEXT"))
        conn.execute(text("ALTER TABLE channels ADD COLUMN is_adult INTEGER DEFAULT 0"))
    from streamselect.core.database import MetadataDB
    with db.session_scope() as s:
        s.add(MetadataDB(id="m1", title="T"))
        s.add(ChannelDB(id="c1", source_id="1", provider_id="p", name="X", media_type="movie",
                        metadata_id="m1"))
    with db.engine.begin() as conn:     # what the retired copies held
        conn.execute(text("UPDATE metadata SET rating = 7.5, tmdb_id = '603' WHERE id = 'm1'"))
        conn.execute(text("UPDATE channels SET is_adult = 1 WHERE id = 'c1'"))
    task = RetiredColumnsTask(db)
    assert task.needs_run(SimpleNamespace(retired_columns_version=1))
    task.run(lambda *_: None, lambda: False)
    with db.engine.connect() as conn:
        row = conn.execute(text("SELECT detected_rating, detected_tmdb_id, detected_restricted, is_adult "
                                "FROM channels WHERE id = 'c1'")).one()
        meta = conn.execute(text("SELECT rating, tmdb_id FROM metadata WHERE id = 'm1'")).one()
    assert row[:3] == (7.5, "603", 1), "carried into the one home"
    assert row[3] is None and meta == (None, None), "then the retired copies are emptied"
