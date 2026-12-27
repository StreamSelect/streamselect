"""The one place a query asks about the user's own state on a channel or episode.

Every filter, sort and reset on favorites, hidden, history, progress and the
user's categories is built here (ledger D80). The state lives in its own tables
(``user_channel_state`` / ``user_episode_state``, core/user_state.py), so each
condition is ``id IN`` (or ``NOT IN``) the small set of state rows that match:
SQLite reads that set once, from a table of thousands of rows at most, and the
catalog query keeps its own indexes. ``model`` is ``ChannelDB`` or ``EpisodeDB``
(or an alias of either).
"""

from __future__ import annotations

from sqlalchemy import and_, exists, or_, select

from streamselect.core.database import ChannelDB, EpisodeDB, WatchQueueDB
from streamselect.core.user_state import UserChannelStateDB

# noqa: E712 throughout: "== True" is the SQL comparison, not a Python truth test.


def state_of(model):
    """``(state table, its key column)`` for a channel or episode model.

    A subquery's columns (``inner.c`` in the collapsed channel list) carry no
    model, and are channel rows.
    """
    try:
        state = model._state_cls
    except (AttributeError, KeyError):
        state = UserChannelStateDB
    return state, (state.channel_id if state is UserChannelStateDB else state.episode_id)


def _rated_where(sign: int):
    rating = UserChannelStateDB.user_rating
    return rating > 0 if sign > 0 else rating < 0 if sign < 0 else rating.isnot(None)


def rated(model, sign: int = 0):
    """Channels the user liked (*sign* > 0), disliked (< 0) or either (0)."""
    return model.id.in_(select(UserChannelStateDB.channel_id).where(_rated_where(sign)))


def rating_rows(session, sign: int = 0) -> list:
    """``(channel_id, rating, rated_at)`` rows of the user's likes/dislikes (see :func:`rated`)."""
    s = UserChannelStateDB
    return (session.query(s.channel_id, s.user_rating.label("rating"), s.rated_at)
            .filter(_rated_where(sign)).all())


def ratings_map(session, sign: int = 0) -> dict[str, int]:
    """``{channel_id: +1/-1}`` for the user's likes/dislikes (see :func:`rated`)."""
    return {r.channel_id: r.rating for r in rating_rows(session, sign)}


def rating_marks(session) -> tuple:
    """``(count, last rated)``: moves whenever a like/dislike is set or cleared."""
    from sqlalchemy import func
    s = UserChannelStateDB
    return tuple(session.query(func.count(s.channel_id), func.max(s.rated_at))
                 .filter(s.user_rating.isnot(None)).one())


def _with(model, where):
    state, key = state_of(model)
    return model.id.in_(select(key).where(*where(state)))


def _without(model, where):
    state, key = state_of(model)
    return model.id.notin_(select(key).where(*where(state)))


def not_hidden(model=ChannelDB):
    """Not hidden by the user (the visibility gate)."""
    return _without(model, lambda s: (s.is_hidden == True,))  # noqa: E712


def hidden(model=ChannelDB):
    return _with(model, lambda s: (s.is_hidden == True,))  # noqa: E712


def favorite(model=ChannelDB):
    return _with(model, lambda s: (s.is_favorite == True,))  # noqa: E712


def rec_suppressed(model=ChannelDB):
    """Kept out of recommendations only (still listed everywhere else)."""
    return _with(model, lambda s: (s.is_rec_suppressed == True,))  # noqa: E712


def not_rec_suppressed(model=ChannelDB):
    return _without(model, lambda s: (s.is_rec_suppressed == True,))  # noqa: E712


def played(model=ChannelDB):
    """Ever played: in History."""
    return _with(model, lambda s: (s.last_played.isnot(None),))


def finished(model=ChannelDB):
    return _with(model, lambda s: (s.watch_completed == True,))  # noqa: E712


def unfinished(model=ChannelDB):
    return _without(model, lambda s: (s.watch_completed == True,))  # noqa: E712


def in_progress(model=ChannelDB):
    """Started and not finished: Continue Watching."""
    return _with(model, lambda s: (s.watch_progress > 0, s.watch_completed == False))  # noqa: E712


def newest_played_first(model=ChannelDB):
    """History's order."""
    state, key = state_of(model)
    return (select(state.last_played).where(key == model.id)
            .correlate(model).scalar_subquery().desc())


def most_played_first(model=ChannelDB):
    state, key = state_of(model)
    return (select(state.play_count).where(key == model.id)
            .correlate(model).scalar_subquery().desc())


def forget_plays(model=ChannelDB) -> dict:
    """The ``update()`` values, on the STATE table, that take a row out of History."""
    state, _key = state_of(model)
    return {state.last_played: None, state.play_count: 0}


def never_played(model=ChannelDB):
    return _without(model, lambda s: (s.last_played.isnot(None),))


def played_before(when, model=ChannelDB):
    return _with(model, lambda s: (s.last_played < when,))


def played_since(when, model=ChannelDB):
    return _with(model, lambda s: (s.last_played >= when,))


def played_via(kind: str, model=ChannelDB):
    """How it was last played: ``manual`` | ``queue`` | ``alert``."""
    return _with(model, lambda s: (s.last_played_via == kind,))


def counts_in_history(model, min_seconds: int):
    """Whether a played movie or episode row was watched long enough for History:
    finished, or played at least ``min_seconds`` (Settings ▸ Sidebar "Show in History
    after"), judged by the FURTHEST point a play reached, so jumping back to rewatch
    the opening keeps it (owner, 2026-11-23). A finished one has its resume point
    cleared to 0, so ``watch_completed`` keeps it."""
    return _with(model, lambda s: (s.last_played.isnot(None),
                                   or_(s.watch_completed == True,  # noqa: E712
                                       s.watch_progress >= min_seconds,
                                       s.furthest_position >= min_seconds)))


def in_user_category(name: str, model=ChannelDB):
    return _with(model, lambda s: (s.user_category == name,))


def in_user_categories(names, model=ChannelDB):
    names = list(names)
    return _with(model, lambda s: (s.user_category.in_(names),))


def has_user_category(model=ChannelDB):
    return _with(model, lambda s: (s.user_category.isnot(None),))


def outside_user_categories(excluded, model=ChannelDB):
    """Not in any of the user's *excluded* categories (uncategorized passes)."""
    excluded = list(excluded)
    return _without(model, lambda s: (s.user_category.in_(excluded),))


def _engaged_episode_state(s):
    return (or_(s.is_favorite == True, s.is_watched == True,  # noqa: E712
                s.watch_completed == True, s.watch_progress > 0,  # noqa: E712
                s.last_played.isnot(None), s.play_count > 0),)


def engaged_episode(model=EpisodeDB):
    """An episode the user did something with: played, watched, started, favorited."""
    return _with(model, _engaged_episode_state)


def engaged_channel(model=ChannelDB):
    """A channel the user did something with, so it is never pruned with its source and
    a reused number is checked for it: anything the user set (not the impression
    count), queued or rated, or a series with an engaged episode.

    One definition since D80; the source-delete purge used to leave out hidden,
    recommendation-hidden, finished and started titles, and the reuse check left
    out progress and categories.
    """
    episode = exists().where(and_(EpisodeDB.provider_id == model.provider_id,
                                  EpisodeDB.series_id == model.source_id,
                                  engaged_episode(EpisodeDB)))
    own = _with(model, lambda s: (or_(
        s.is_favorite == True, s.is_hidden == True, s.is_rec_suppressed == True,  # noqa: E712
        s.last_played.isnot(None), s.play_count > 0, s.watch_completed == True,  # noqa: E712
        s.watch_progress > 0, s.user_category.isnot(None)),))
    return or_(
        own,
        model.id.in_(select(WatchQueueDB.channel_id)),
        rated(model),
        and_(model.media_type == "series", episode),
    )


def released_rows(session, *, favorites: bool) -> list:
    """State rows parked under a reused number, which no channel holds any more:
    the favorites (*favorites*) or the played ones. Favorites and History list
    them as unavailable under the title you saved, rather than not at all."""
    from streamselect.core.user_state import RELEASED
    q = session.query(UserChannelStateDB).filter(UserChannelStateDB.channel_id.contains(RELEASED))
    return q.filter(UserChannelStateDB.is_favorite.is_(True) if favorites
                    else UserChannelStateDB.last_played.isnot(None)).all()


def is_parked(channel_id: str | None) -> bool:
    """True for a state row kept under a reused stream number: no channel holds
    it any more, so a view must not open details or play it."""
    from streamselect.core.user_state import RELEASED
    return bool(channel_id) and RELEASED in channel_id
