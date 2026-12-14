"""The shared test-data builder seeds rows the app itself can read back.

Each test reads through the app's own queries, not the builder's, so a builder
that pairs a key wrongly fails here before it misleads every test built on it.
"""

from __future__ import annotations

from datetime import datetime

from streamselect.core.database import ChannelDB, ProviderDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.user_state import UserChannelStateDB
from streamselect.data.layer import Data
from tests.library_builder import seed


def test_episodes_are_found_under_their_series(db):
    """Seasons and episodes key on the series' stream number (D52), so the app finds them."""
    with seed(db) as lib:
        show = lib.series("Dark", number="77")
        lib.episode(show, season=1, number=1)
        lib.episode(show, season=1, number=2)
        lib.episode(show, season=2, number=1)
    with db.session_scope(commit=False) as session:
        repos = RepositoryFactory(session)
        seasons = repos.seasons.get_seasons_dto("77", "p")
        assert [s.season_num for s in seasons] == [1, 2]
        assert len(repos.episodes.get_by_series("77", "p")) == 3


def test_a_channel_gets_its_source_and_user_state(db):
    with seed(db) as lib:
        lib.channel("Heat", source="other", is_favorite=True, last_played=datetime(2026, 1, 2))
    with db.session_scope(commit=False) as session:
        assert session.get(ProviderDB, "other").is_active
        (row,) = session.query(ChannelDB).all()
        assert (row.id, row.detected_title) == (f"other_{row.source_id}", "Heat")
        state = session.query(UserChannelStateDB).filter_by(channel_id=row.id).one()
        assert state.is_favorite and state.last_played == datetime(2026, 1, 2)
    favorites, _ = Data(db).user_state.favorites()
    assert [f.name for f in favorites] == ["Heat"]


def test_the_queue_keeps_the_order_titles_were_added(db):
    with seed(db) as lib:
        for title in ("A", "B", "C"):
            lib.queue(lib.channel(title))
    with db.session_scope(commit=False) as session:
        queue = RepositoryFactory(session).queue.get_all(hidden_provider_ids=set())
        assert [e.channel_name for e in queue] == ["A", "B", "C"]


def test_a_switched_off_source_hides_its_titles(db):
    with seed(db) as lib:
        lib.source("off", active=False)
        lib.channel("Gone", source="off", is_favorite=True)
    (fav,), _ = Data(db).user_state.favorites()
    assert not fav.available
