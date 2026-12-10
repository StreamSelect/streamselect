"""The user's own state for each channel and episode, kept apart from the catalog.

Favorites, hidden, watch progress, play counts and the user's categories live on
the source rows (``channels``, ``episodes``) today, so a catalog wipe or a source
that reuses a stream id takes them along. These tables are their future home
(ROADMAP, "Migrate only what can't be downloaded again"), keyed by the row id,
which is the source plus its stream id, with the title as it stood when the user
acted, so a reused id can be told from the same title.

Phase 1 (this module): the tables, kept in step with the source rows by SQLite
triggers, so every writer is covered without anyone having to call anything (the
same reason ``channels_assign_channel_key`` is a trigger). Nothing reads them
yet. :class:`~streamselect.core.migrations.user_state_seed.UserStateSeedTask`
copies the state that existed before the triggers did.

A trigger creates a row only when the source row carries some state; after that
it follows every change, back to all-defaults too, while the title snapshot stays
the one first recorded. A source row that is deleted leaves its state row behind
on purpose.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Column, DateTime, Integer, String, func

from streamselect.core.db_base import Base

#: (column, "has state" test on NEW) for the channel fields the user owns.
CHANNEL_FIELDS: tuple[tuple[str, str], ...] = (
    ("is_favorite", "COALESCE(NEW.is_favorite, 0) <> 0"),
    ("is_hidden", "COALESCE(NEW.is_hidden, 0) <> 0"),
    ("is_rec_suppressed", "COALESCE(NEW.is_rec_suppressed, 0) <> 0"),
    ("last_played", "NEW.last_played IS NOT NULL"),
    ("play_count", "COALESCE(NEW.play_count, 0) > 0"),
    ("watch_progress", "COALESCE(NEW.watch_progress, 0) > 0"),
    ("watch_completed", "COALESCE(NEW.watch_completed, 0) <> 0"),
    ("watch_percent", "COALESCE(NEW.watch_percent, 0) > 0"),
    ("furthest_position", "COALESCE(NEW.furthest_position, 0) > 0"),
    ("last_played_via", "NEW.last_played_via IS NOT NULL"),
    ("user_category", "NEW.user_category IS NOT NULL"),
    ("category_mood", "NEW.category_mood IS NOT NULL"),
    ("rec_shown_count", "COALESCE(NEW.rec_shown_count, 0) > 0"),
)

#: The same for episodes.
EPISODE_FIELDS: tuple[tuple[str, str], ...] = (
    ("is_favorite", "COALESCE(NEW.is_favorite, 0) <> 0"),
    ("is_watched", "COALESCE(NEW.is_watched, 0) <> 0"),
    ("last_played", "NEW.last_played IS NOT NULL"),
    ("play_count", "COALESCE(NEW.play_count, 0) > 0"),
    ("watch_progress", "COALESCE(NEW.watch_progress, 0) > 0"),
    ("watch_completed", "COALESCE(NEW.watch_completed, 0) <> 0"),
    ("watch_percent", "COALESCE(NEW.watch_percent, 0) > 0"),
    ("furthest_position", "COALESCE(NEW.furthest_position, 0) > 0"),
    ("last_played_via", "NEW.last_played_via IS NOT NULL"),
)


class UserChannelStateDB(Base):
    """One channel's user state, by ``channels.id`` ({provider_id}_{stream_id})."""

    __tablename__ = "user_channel_state"

    channel_id = Column(String, primary_key=True)
    provider_id = Column(String, nullable=False, index=True)
    source_id = Column(String, nullable=False)
    #: The channel's name and identity when last written: the title check and the
    #: display snapshot for a channel its source no longer lists.
    title = Column(String, nullable=False, default="")
    media_type = Column(String)
    content_key = Column(String)
    is_favorite = Column(Boolean, nullable=False, default=False)
    is_hidden = Column(Boolean, nullable=False, default=False)
    is_rec_suppressed = Column(Boolean, nullable=False, default=False)
    last_played = Column(DateTime)
    play_count = Column(Integer, nullable=False, default=0)
    watch_progress = Column(Integer, nullable=False, default=0)
    watch_completed = Column(Boolean, nullable=False, default=False)
    watch_percent = Column(Integer, nullable=False, default=0)
    furthest_position = Column(Integer, nullable=False, default=0)
    last_played_via = Column(String)
    user_category = Column(String)
    category_mood = Column(String)
    rec_shown_count = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, server_default=func.current_timestamp())


class UserEpisodeStateDB(Base):
    """One episode's user state, by ``episodes.id`` ({provider_id}_{episode_id})."""

    __tablename__ = "user_episode_state"

    episode_id = Column(String, primary_key=True)
    provider_id = Column(String, nullable=False, index=True)
    series_id = Column(String, nullable=False)
    title = Column(String, nullable=False, default="")
    series_name = Column(String)
    season_num = Column(Integer)
    episode_num = Column(Integer)
    is_favorite = Column(Boolean, nullable=False, default=False)
    is_watched = Column(Boolean, nullable=False, default=False)
    last_played = Column(DateTime)
    play_count = Column(Integer, nullable=False, default=0)
    watch_progress = Column(Integer, nullable=False, default=0)
    watch_completed = Column(Boolean, nullable=False, default=False)
    watch_percent = Column(Integer, nullable=False, default=0)
    furthest_position = Column(Integer, nullable=False, default=0)
    last_played_via = Column(String)
    updated_at = Column(DateTime, nullable=False, server_default=func.current_timestamp())


#: (state table, its key, source table, snapshot columns {state: source expr}, fields)
_MIRRORS = (
    ("user_channel_state", "channel_id", "channels",
     {"provider_id": "{r}.provider_id", "source_id": "{r}.source_id",
      "title": "COALESCE({r}.name, '')", "media_type": "{r}.media_type",
      "content_key": "{r}.content_key"},
     CHANNEL_FIELDS),
    ("user_episode_state", "episode_id", "episodes",
     {"provider_id": "{r}.provider_id", "series_id": "{r}.series_id",
      "title": "COALESCE({r}.title, '')", "series_name": "{r}.series_name",
      "season_num": "{r}.season_num", "episode_num": "{r}.episode_num"},
     EPISODE_FIELDS),
)

#: Fields whose state-table column is NOT NULL: a NULL on the source row is stored as 0.
NOT_NULL_FIELDS = {"is_favorite", "is_hidden", "is_rec_suppressed", "is_watched", "play_count",
             "watch_progress", "watch_completed", "watch_percent", "furthest_position",
             "rec_shown_count"}


def _row(key: str, snapshot: dict, fields, r: str) -> tuple[list[str], list[str]]:
    """The state table's columns and their values read from source row *r*."""
    cols = [key, *snapshot, *(f for f, _ in fields)]
    values = [f"{r}.id", *(e.format(r=r) for e in snapshot.values()),
              *(f"COALESCE({r}.{f}, 0)" if f in NOT_NULL_FIELDS else f"{r}.{f}" for f, _ in fields)]
    return cols, values


def trigger_sql() -> list[str]:
    """The CREATE TRIGGER statements that keep both state tables in step."""
    out = []
    for table, key, source, snapshot, fields in _MIRRORS:
        has_state = " OR ".join(test for _f, test in fields)
        cols, values = _row(key, snapshot, fields, "NEW")
        # The snapshot keeps the title first recorded: refreshing it on every write
        # (an impression count) would let a reused id overwrite the evidence.
        updates = ", ".join(f"{f} = excluded.{f}" for f, _ in fields)
        upsert = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(values)}) "
                  f"ON CONFLICT({key}) DO UPDATE SET {updates}, updated_at = CURRENT_TIMESTAMP")
        out.append(f"CREATE TRIGGER IF NOT EXISTS {table}_on_insert AFTER INSERT ON {source} "
                   f"WHEN {has_state} BEGIN {upsert}; END")
        out.append(f"CREATE TRIGGER IF NOT EXISTS {table}_on_update "
                   f"AFTER UPDATE OF {', '.join(f for f, _ in fields)} ON {source} "
                   f"WHEN {has_state} OR EXISTS (SELECT 1 FROM {table} WHERE {key} = NEW.id) "
                   f"BEGIN {upsert}; END")
    return out


def seed_sql() -> list[str]:
    """Copy every source row that carries state, keeping what a trigger already wrote."""
    out = []
    for table, key, source, snapshot, fields in _MIRRORS:
        has_state = " OR ".join(test for _f, test in fields).replace("NEW.", "s.")
        cols, values = _row(key, snapshot, fields, "s")
        out.append(f"INSERT OR IGNORE INTO {table} ({', '.join(cols)}) "
                   f"SELECT {', '.join(values)} FROM {source} s WHERE {has_state}")
    return out


def install_user_state_mirror(engine) -> None:
    """Create the triggers (idempotent; called from ``Database.create_tables``)."""
    with engine.begin() as conn:
        for sql in trigger_sql():
            conn.exec_driver_sql(sql)
