"""D5 — Discover genre unification: cross-language aliases collapse to one shelf.

Drame (fr) / Dramma (it) / Drama (en) must render as a single "Drama" shelf
(get_all_genres), and opening that shelf must pull in all three (get_by_genre) —
not just the English rows. This is
the DR-0005 canonicalization pilot, reusing filter_utils.normalize_genre.
"""

from __future__ import annotations

import uuid

import pytest
from tests.conftest import tag_genres_like_ingestion


@pytest.fixture()
def genre_db(tmp_path):
    from streamselect.core.database import Database, ChannelDB, ProviderDB
    from streamselect.core.repositories import RepositoryFactory

    db = Database(f"sqlite:///{tmp_path / 'genre.db'}")
    db.create_tables()
    session = db.get_session()
    try:
        session.add(ProviderDB(
            id="p1", name="P", type="xtream",
            url="http://x.example.com", is_active=True,
        ))
        # The same genre in three languages + Comedy in two.
        for label, n in [("Drama", 4), ("Drame", 3), ("Dramma", 2),
                         ("Comedy", 1), ("Comédie", 1)]:
            for i in range(n):
                session.add(ChannelDB(
                    id=str(uuid.uuid4()), source_id=f"{label}_{i}", provider_id="p1",
                    name=f"{label} {i}", media_type="movie",
                    raw_data={"genre": label, "rating": "7.0"},
                ))
        tag_genres_like_ingestion(session)
        session.commit()
    finally:
        session.close()

    # get_all_genres/get_by_genre now read the ingestion-computed
    # detected_genre(s) fields (#genre-perf) instead of parsing raw_data live —
    # run the real ingestion pass so the fixture mirrors what a provider
    # refresh actually does.
    with db.session_scope() as session:
        RepositoryFactory(session).channels.update_detected_prefixes(provider_id=None)

    yield db
    db.close()


def test_get_all_genres_collapses_language_aliases(genre_db):
    """Drama/Drame/Dramma → one 'Drama'; Comedy/Comédie → one 'Comedy'."""
    from streamselect.core.discovery_engine import get_all_genres
    session = genre_db.get_session()
    try:
        genres = get_all_genres(session, min_count=1)
    finally:
        session.close()

    assert "Drama" in genres
    assert "Drame" not in genres and "Dramma" not in genres, (
        f"foreign aliases must not appear as separate shelves; got {genres}"
    )
    assert "Comedy" in genres
    assert "Comédie" not in genres


def test_get_by_genre_matches_foreign_aliases(genre_db):
    """get_by_genre('Drama') pulls Drame + Dramma rows, not just English.

    Note: a plain LIKE '%drama%' would miss 'Dramma' ('dramm', not 'drama') and
    'Drame' — proving the alias OR-match is necessary, not incidental.
    """
    from streamselect.core.discovery_engine import get_by_genre
    session = genre_db.get_session()
    try:
        cards = get_by_genre(session, "Drama", limit=50)
    finally:
        session.close()

    titles = [c.title for c in cards]
    assert any(t.startswith("Drama") for t in titles), "English Drama rows missing"
    assert any(t.startswith("Drame") for t in titles), "French Drame rows must be matched"
    assert any(t.startswith("Dramma") for t in titles), "Italian Dramma rows must be matched"
    # No Comedy bleed-in.
    assert not any(t.startswith("Comed") for t in titles)
