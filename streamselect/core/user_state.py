"""The user's own state for each channel and episode: its one home.

Favorites, hidden, watch progress, play counts, like/dislike and the user's categories live in
``user_channel_state`` / ``user_episode_state``, apart from the catalog, so a
catalog wipe or a source that reuses a stream id never takes them along. A row is
keyed by the channel's (episode's) id, with the title as it stood when the user
first acted, so a reused id can be told from the same title
(:mod:`streamselect.data.user_state_settle`).

``ChannelDB.is_favorite`` and the other field names still work on a channel or
episode row: :func:`wire_user_state` makes each one a property over the row's
state (loaded with the row), so reading gives the stored value or the default and
setting one creates the state row on first use. Queries filter through
``streamselect/data/conditions/user_state.py``, which asks the state table.

These fields used to be columns on ``channels``/``episodes``, kept in step with
the state tables by triggers (2026-12-10).
:mod:`streamselect.core.migrations.user_state_columns` carries an older library
over and drops those columns.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Column, DateTime, Integer, String, event, func, select
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Session, relationship

from streamselect.core.db_base import Base

#: Marks a state row (or queue row) no channel holds any more: its number now
#: lists a different title (``data/user_state_settle.py``).
RELEASED = "#released-"
#: The types a title check applies to; any other type follows its number.
TITLED = ("movie", "series")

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
    # Like (+1) / dislike (-1): the user's judgment, not the source's or TMDb's rating.
    ("user_rating", "NEW.user_rating IS NOT NULL"),
    ("rated_at", "NEW.rated_at IS NOT NULL"),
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
    user_rating = Column(Integer)
    rated_at = Column(DateTime)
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


#: The value a field reads as when the row has no state.
def default_of(field: str):
    if field in NOT_NULL_FIELDS:
        return False if field.startswith("is_") or field == "watch_completed" else 0
    return None


def _state_field(name: str, key: str):
    """A row attribute over its state row's *name*: read, write, and use in a query."""
    default = default_of(name)

    def fget(self):
        st = self.state
        return default if st is None else getattr(st, name)

    def fset(self, value):
        if value is None and default is not None:
            value = default
        st = self.state
        if st is None:
            if value == default:
                return               # nothing to record; no state row for a default
            st = self._state_cls()
            st._owner = self         # its identity is copied at first flush
            self.state = st
        setattr(st, name, value)

    def expr(cls):
        state = cls._state_cls
        value = (select(getattr(state, name)).where(getattr(state, key) == cls.id)
                 .correlate(cls).scalar_subquery())
        return value if default is None else func.coalesce(value, default)

    return hybrid_property(fget, fset, expr=expr)


def _fill_snapshot(state, row) -> None:
    """The identity and title a new state row records, from its channel or episode."""
    for col, attr in state._snapshot:
        if getattr(state, col) in (None, ""):
            setattr(state, col, getattr(row, attr) or ("" if col in ("source_id", "series_id",
                                                                       "title") else None))


def wire_user_state(channel_cls, episode_cls) -> None:
    """Give ``ChannelDB``/``EpisodeDB`` their ``state`` and the user-state fields.

    Called once from ``core/database.py`` after both models exist. The state is
    loaded with every channel or episode query (``selectin``: one extra ``IN``
    query per batch of rows), and a deleted channel leaves its state row behind
    on purpose (``passive_deletes``).
    """
    for row_cls, state_cls, key, fields in (
            (channel_cls, UserChannelStateDB, "channel_id", CHANNEL_FIELDS),
            (episode_cls, UserEpisodeStateDB, "episode_id", EPISODE_FIELDS)):
        row_cls._state_cls = state_cls
        join = (f"foreign({state_cls.__name__}.{key}) == {row_cls.__name__}.id")
        row_cls.state = relationship(state_cls, primaryjoin=join, uselist=False,
                                     lazy="selectin", passive_deletes="all")
        for name, _test in fields:
            setattr(row_cls, name, _state_field(name, key))


UserChannelStateDB._snapshot = (("provider_id", "provider_id"), ("source_id", "source_id"),
                                ("title", "name"), ("media_type", "media_type"),
                                ("content_key", "content_key"))
UserEpisodeStateDB._snapshot = (("provider_id", "provider_id"), ("series_id", "series_id"),
                                ("title", "title"), ("series_name", "series_name"),
                                ("season_num", "season_num"), ("episode_num", "episode_num"))


@event.listens_for(Session, "before_flush")
def _snapshot_new_state(session, _context, _instances) -> None:
    """A state row made by setting a field records its owner's identity at first flush."""
    for obj in session.new:
        owner = getattr(obj, "_owner", None)
        if owner is not None and isinstance(obj, (UserChannelStateDB, UserEpisodeStateDB)):
            _fill_snapshot(obj, owner)
