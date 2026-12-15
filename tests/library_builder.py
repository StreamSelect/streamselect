"""Seed a real test database with a small library: sources, titles, episodes, the queue.

One place that knows how the tables fit together, so a test says WHAT it needs
("a film on an active source, favourited") and a schema change is fixed here
once instead of in every test that built rows by hand (E7,
docs/DB_LAYER_EVALUATION.md). It fills every required column with a plain
default and takes any other column as a keyword, so nothing a test needs is
out of reach.

    with seed(db) as lib:
        lib.source("p", active=False)
        film = lib.channel("Heat", year=1995, is_favorite=True)
        show = lib.series("Dark")
        lib.episode(show, season=1, number=2)
        lib.queue(film)

User state (favourite, hidden, played, rating, progress) is set as ordinary
channel and episode fields: the models route those to the user-state tables.

Traps it settles so tests cannot get them wrong:
- An episode's and a season's ``series_id`` is the series row's ``source_id``,
  never its ``id`` (ledger D52).
- A channel needs its source row to exist for anything scoped by source
  (hidden-source checks, availability); ``channel`` creates a missing one.
- A parked state row (a reused stream number) has no channel; ``parked`` builds
  one the way the settle step does.
"""

from __future__ import annotations

import itertools
from contextlib import contextmanager
from datetime import datetime

from streamselect.core.database import ChannelDB, EpisodeDB, ProviderDB, SeasonDB, WatchQueueDB
from streamselect.core.user_state import RELEASED, UserChannelStateDB, UserEpisodeStateDB

_numbers = itertools.count(1)


class Library:
    """Adds rows to one open session. Get one from :func:`seed`."""

    def __init__(self, session):
        self.session = session

    def source(self, id: str = "p", *, name: str = "Source", active: bool = True,
               **fields) -> ProviderDB:
        """A source (provider). Returns the existing row if *id* is already there."""
        row = self.session.get(ProviderDB, id)
        if row is None:
            fields.setdefault("type", "xtream")
            fields.setdefault("url", "http://example.com")
            fields.setdefault("username", "u")
            fields.setdefault("password", "p")
            fields.setdefault("urls", [])
            row = ProviderDB(id=id, name=name, is_active=active, **fields)
            self.session.add(row)
            self.session.flush()
        return row

    def channel(self, title: str, *, source: str = "p", media_type: str = "movie",
                id: str | None = None, number: str | None = None, **fields) -> ChannelDB:
        """A title on *source*: a film by default, or any ``media_type``.

        *title* is both the name and the detected title unless ``name=`` or
        ``detected_title=`` says otherwise. *number* is the source's stream
        number (``source_id``); one is made up when omitted. *id* defaults to
        ``{source}_{number}``, the shape real rows have.
        """
        self.source(source)
        number = number or str(next(_numbers))
        fields.setdefault("name", title)
        fields.setdefault("detected_title", title)
        row = ChannelDB(id=id or f"{source}_{number}", source_id=number, provider_id=source,
                        media_type=media_type, **fields)
        self.session.add(row)
        self.session.flush()
        return row

    def series(self, title: str, **fields) -> ChannelDB:
        """A series row (its episodes come from :meth:`episode`)."""
        return self.channel(title, media_type="series", **fields)

    def episode(self, series: ChannelDB, *, season: int = 1, number: int = 1,
                title: str | None = None, **fields) -> EpisodeDB:
        """An episode of *series*, adding its season row the first time it is needed."""
        source, series_key = series.provider_id, series.source_id      # D52: source_id, not id
        season_id = f"{source}_{series_key}_s{season}"
        if self.session.get(SeasonDB, season_id) is None:
            self.session.add(SeasonDB(id=season_id, series_id=series_key, provider_id=source,
                                      season_number=season, series_name=series.name))
        episode_key = f"{series_key}s{season}e{number}"
        row = EpisodeDB(id=f"{source}_{episode_key}", episode_id=episode_key,
                        series_id=series_key, provider_id=source, season_id=season_id,
                        season_num=season, episode_num=number,
                        title=title or f"Episode {number}", **fields)
        self.session.add(row)
        self.session.flush()
        return row

    def queue(self, channel: ChannelDB, **fields) -> WatchQueueDB:
        """Put *channel* at the end of the Watch Queue."""
        fields.setdefault("position", self.session.query(WatchQueueDB).count())
        row = WatchQueueDB(channel_id=channel.id, channel_name=channel.name,
                           media_type=channel.media_type, source_id=channel.source_id, **fields)
        self.session.add(row)
        self.session.flush()
        return row

    def played(self, channel: ChannelDB, *, at: datetime, progress: int = 600,
               completed: bool = False) -> UserChannelStateDB:
        """Watch state for *channel*: last played *at*, stopped at *progress* seconds."""
        row = UserChannelStateDB(channel_id=channel.id, provider_id=channel.provider_id,
                                 source_id=channel.source_id, title=channel.name or "",
                                 media_type=channel.media_type, last_played=at,
                                 watch_progress=progress, watch_completed=completed)
        self.session.add(row)
        self.session.flush()
        return row

    def episode_played(self, episode: EpisodeDB, *, at: datetime) -> UserEpisodeStateDB:
        """Watch state for *episode*: played *at* (keyed like the app: source + series key)."""
        row = UserEpisodeStateDB(episode_id=episode.id, provider_id=episode.provider_id,
                                 series_id=episode.series_id, title=episode.title or "",
                                 season_num=episode.season_num, episode_num=episode.episode_num,
                                 last_played=at)
        self.session.add(row)
        self.session.flush()
        return row

    def parked(self, title: str, *, source: str = "p", number: str | None = None,
               media_type: str = "movie", **state) -> UserChannelStateDB:
        """State kept for a title whose stream number the source gave to another one."""
        self.source(source)
        number = number or str(next(_numbers))
        stamp = int(datetime(2026, 1, 1).timestamp())
        row = UserChannelStateDB(channel_id=f"{source}_{number}{RELEASED}{stamp}",
                                 provider_id=source, source_id=number, title=title,
                                 media_type=media_type, **state)
        self.session.add(row)
        self.session.flush()
        return row


@contextmanager
def seed(db):
    """Open a session on *db*, hand back a :class:`Library`, commit at the end."""
    with db.session_scope() as session:
        yield Library(session)
