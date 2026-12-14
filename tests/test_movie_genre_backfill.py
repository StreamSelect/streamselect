"""Behavioral tests for the movie-genre backfill (recommendations fix).

Root cause: the Xtream VOD (movie) *list* raw_data is sparse — no genre — so every
movie's MetadataDB row shipped with empty ``genres``.  Recommendations score on
genres, so a genreless movie scored 0 and never surfaced.  The fix harvests genres
(plus plot/cast/director) from each movie's ``get_vod_info`` detail blob and fills
the empty metadata fields, going through the SAME single-writer enrichment path.

All provider HTTP is mocked (never a real provider); a file-backed (tmp_path)
SQLite DB is used per the project rules — real Database/Config, mock ONLY the network.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from streamselect.core.database import ChannelDB, Database, MetadataDB, ProviderDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.repositories.tag import _clear_tag_cache
from streamselect.data.genres import genres_of
from tests.conftest import tag_genres_like_ingestion, with_genres


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def db(tmp_path: Path):
    _clear_tag_cache()
    d = Database(f"sqlite:///{tmp_path / 'genre_backfill.db'}")
    d.create_tables()
    yield d
    d.close()


def _provider(session, pid: str = "p1", *, is_active: bool = True) -> str:
    session.add(
        ProviderDB(
            id=pid, name=f"Provider {pid}", type="xtream", url="http://example.com",
            username="u", password="p", is_active=is_active,
        )
    )
    session.flush()
    return pid


def _movie_with_metadata(
    session,
    *,
    provider_id: str = "p1",
    source_id: str = "100",
    genres=None,
    media_type: str = "movie",
    is_hidden: bool = False,
    genre_enrich_state: str | None = None,
    with_metadata: bool = True,
) -> tuple[str, str | None]:
    """Create a channel (+ optional linked metadata row); return (channel_id, meta_id)."""
    meta_id = None
    if with_metadata:
        meta_id = str(uuid.uuid4())
        session.add(with_genres(MetadataDB(id=meta_id, title="Title"), genres if genres is not None else []))
    cid = str(uuid.uuid4())
    session.add(
        ChannelDB(
            id=cid, source_id=source_id, provider_id=provider_id, name="A Movie",
            media_type=media_type, metadata_id=meta_id, is_hidden=is_hidden,
            genre_enrich_state=genre_enrich_state,
        )
    )
    tag_genres_like_ingestion(session)   # genres live in the tags (core.genres)
    return cid, meta_id


# ---------------------------------------------------------------------------
# 1. Repository: apply_metadata_harvest (fill-only-empty + marker)
# ---------------------------------------------------------------------------


def test_harvest_fills_empty_genres_and_marks_fetched(db):
    with db.session_scope() as session:
        _provider(session)
        cid, meta_id = _movie_with_metadata(session, genres=[])

    harvest = {cid: {"genres": ["Action", "Thriller"], "plot": "Boom.",
                     "cast": [{"name": "X", "character": None, "photo_url": None}],
                     "director": "Y"}}
    with db.session_scope() as session:
        filled = RepositoryFactory(session).channels.apply_metadata_harvest(harvest)
    assert filled == 1

    with db.session_scope(commit=False) as session:
        meta = session.query(MetadataDB).filter_by(id=meta_id).one()
        assert genres_of(session, cid) == ("Action", "Thriller"), "genres land as tags"
        assert meta.plot == "Boom."
        from streamselect.data.credits import credits_for
        assert credits_for(session, [cid])[cid].directors == ("Y",), "credits land as tags"
        state = session.query(ChannelDB.genre_enrich_state).filter_by(id=cid).scalar()
        assert state == "fetched"


def test_harvest_adds_genres_beside_existing_ones_never_removes_them(db):
    with db.session_scope() as session:
        _provider(session)
        cid, meta_id = _movie_with_metadata(session, genres=["Documentary"])

    with db.session_scope() as session:
        filled = RepositoryFactory(session).channels.apply_metadata_harvest(
            {cid: {"genres": ["Action"], "plot": None, "cast": [], "director": None}}
        )
    assert filled == 1

    with db.session_scope(commit=False) as session:
        # Tags capture every source's genres (capture generously, DR-0006).
        assert set(genres_of(session, cid)) == {"Documentary", "Action"}
        # attempted + genre present in blob → 'fetched' (never re-fetched)
        assert session.query(ChannelDB.genre_enrich_state).filter_by(id=cid).scalar() == "fetched"


def test_harvest_empty_blob_marks_none(db):
    with db.session_scope() as session:
        _provider(session)
        cid, meta_id = _movie_with_metadata(session, genres=[])

    with db.session_scope() as session:
        RepositoryFactory(session).channels.apply_metadata_harvest(
            {cid: {"genres": [], "plot": None, "cast": [], "director": None}}
        )
    with db.session_scope(commit=False) as session:
        assert genres_of(session, cid) == ()
        assert session.query(ChannelDB.genre_enrich_state).filter_by(id=cid).scalar() == "none"


# ---------------------------------------------------------------------------
# 2. Repository: select_genre_backfill_candidates predicate
# ---------------------------------------------------------------------------
