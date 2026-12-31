"""Games: what the game finder reads and stores (``data/games_store.py``).

The finder's run (``core/games/store.py``) has three database phases, each its
own method here: the reads before any league runs (``start``, ``listings``), each
league's memory, and one gated write per league (``replace_league``).
The finder itself runs between them and never touches the database.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select

from streamselect.core.games.models import GameBroadcastDB, GameDB, GameFeedDB, GameFinderMemoryDB, SportTeamDB
from streamselect.core.repositories.provider import ProviderRepository
from streamselect.data import games_store as store


class GamesArea:
    def __init__(self, db) -> None:
        self._db = db

    def start(self, leagues, now: datetime, play_days: int) -> tuple[list, list, set, set]:
        """``(every league's stored memory JSON, recent plays, the leagues some
        listing names, the leagues with stored games)``: what the run decides
        from before it reads any league."""
        with self._db.session_scope(commit=False) as session:
            memories = [row.memory for row in session.query(GameFinderMemoryDB).all()]
            plays = store._recent_plays(session, now, play_days)
            named = store._leagues_named(session, leagues, now, plays)
            stored = {f"{sport}/{league}" for sport, league in
                      session.execute(select(GameDB.sport, GameDB.league).distinct())}
            return memories, plays, named, stored

    def listings(self, leagues, now: datetime) -> store.Listings:
        """What the run reads for every league, in one read."""
        with self._db.session_scope(commit=False) as session:
            return store.Listings(session, leagues, now,
                                  set(ProviderRepository(session).get_hidden_provider_ids()))

    def memory(self, key: str) -> dict | None:
        """The league's stored memory JSON."""
        with self._db.session_scope(commit=False) as session:
            row = session.get(GameFinderMemoryDB, key)
            return row.memory if row else None

    def replace_league(self, settings, key: str, games, broadcasts, memory: dict,
                       now: datetime, team_names: list[str], former: frozenset[str],
                       league_pattern) -> None:
        """Replace the league's games, feeds and broadcasts with this run's,
        store its memory, and add its team book, in one write."""
        with self._db.session_scope(background=True) as session:
            old = select(GameDB.id).where(GameDB.sport == settings.sport,
                                          GameDB.league == settings.league)
            session.execute(delete(GameFeedDB).where(GameFeedDB.game_id.in_(old)))
            session.execute(delete(GameDB).where(GameDB.sport == settings.sport,
                                                 GameDB.league == settings.league))
            for g in games:
                row = GameDB(sport=g.sport, league=g.league, team_a=g.team_a, team_b=g.team_b,
                             start_utc=g.start_utc, level=g.level, replay=g.replay,
                             collections=g.collections, found_at=now, home_team=g.home or None)
                row.feeds = [GameFeedDB(channel_id=f.channel_id, source=f.source,
                                        collection=f.collection, name=f.name,
                                        from_guide=f.from_guide, time_from=f.time_from,
                                        start_utc=f.start_utc, counts=f.counts) for f in g.feeds]
                session.add(row)
            store._keep_broadcasts(session, settings, broadcasts, now)
            session.merge(GameFinderMemoryDB(finder=key, memory=memory, updated_at=now))
            store._keep_teams(session, key, team_names, games, now, former, league_pattern)

    def forget_league(self, key: str) -> None:
        """Delete everything the finder stored for one league (the user removed it)."""
        sport, league = key.split("/", 1)
        with self._db.session_scope(background=True) as session:
            games = select(GameDB.id).where(GameDB.sport == sport, GameDB.league == league)
            session.execute(delete(GameFeedDB).where(GameFeedDB.game_id.in_(games)))
            session.execute(delete(GameDB).where(GameDB.sport == sport, GameDB.league == league))
            session.execute(delete(GameBroadcastDB).where(GameBroadcastDB.sport == sport,
                                                         GameBroadcastDB.league == league))
            session.execute(delete(GameFinderMemoryDB).where(GameFinderMemoryDB.finder == key))
            session.execute(delete(SportTeamDB).where(SportTeamDB.league_key == key))

    def settle_events(self) -> None:
        """What one name alone could not say: a group's clock and what it calls football
        (``event_evidence``), then the games nothing identified, by the teams the book
        holds (``games_identify``)."""
        from streamselect.data.event_evidence import apply_clocks, read_football_labels
        from streamselect.data.games_identify import identify_by_teams

        with self._db.session_scope(background=True) as session:
            apply_clocks(session)
            read_football_labels(session)
            identify_by_teams(session)

