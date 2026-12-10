"""The one place a query asks about the user's own state on a channel or episode.

Every filter, sort and reset on favorites, hidden, history, progress and the
user's categories is built here (ledger D80): 131 queries in 29 files used to
write their own, in three spellings of "not hidden" that treated NULL and the
indexes differently (``IS NOT 1`` can't use ``ix_channels_hidden_name`` and
scans by name instead). Where the state lives is then decided in one file.

Each helper is written in the form its index needs: a partial index (``WHERE
is_favorite = 1``, ``WHERE last_played IS NOT NULL``) is only used when the query
carries that exact term, so ``== True`` and ``isnot(None)`` are deliberate.
``model`` is ``ChannelDB`` or ``EpisodeDB`` (or an alias of either).
"""

from __future__ import annotations

from sqlalchemy import and_, exists, or_, select

from streamselect.core.database import ChannelDB, EpisodeDB, UserRatingDB, WatchQueueDB

# noqa: E712 throughout: "== True/False" is the SQL the indexes are built for.


def not_hidden(model=ChannelDB):
    """Not hidden by the user (the visibility gate; ``ix_channels_hidden_*``)."""
    return model.is_hidden == False  # noqa: E712


def hidden(model=ChannelDB):
    return model.is_hidden == True  # noqa: E712


def favorite(model=ChannelDB):
    return model.is_favorite == True  # noqa: E712


def rec_suppressed(model=ChannelDB):
    """Kept out of recommendations only (still listed everywhere else)."""
    return model.is_rec_suppressed == True  # noqa: E712


def not_rec_suppressed(model=ChannelDB):
    return model.is_rec_suppressed == False  # noqa: E712


def played(model=ChannelDB):
    """Ever played: in History."""
    return model.last_played.isnot(None)


def finished(model=ChannelDB):
    return model.watch_completed == True  # noqa: E712


def unfinished(model=ChannelDB):
    return or_(model.watch_completed.is_(None), model.watch_completed == False)  # noqa: E712


def in_progress(model=ChannelDB):
    """Started and not finished: Continue Watching."""
    return and_(model.watch_progress > 0, model.watch_completed == False)  # noqa: E712


def newest_played_first(model=ChannelDB):
    """History's order."""
    return model.last_played.desc()


def forget_plays(model=ChannelDB) -> dict:
    """The ``update()`` values that take a row out of History."""
    return {model.last_played: None, model.play_count: 0}


def never_played(model=ChannelDB):
    return model.last_played.is_(None)


def played_before(when, model=ChannelDB):
    return model.last_played < when


def played_since(when, model=ChannelDB):
    return model.last_played >= when


def played_via(kind: str, model=ChannelDB):
    """How it was last played: ``manual`` | ``queue`` | ``alert``."""
    return model.last_played_via == kind


def counts_in_history(model, min_seconds: int):
    """Whether a played movie or episode row was watched long enough for History:
    finished, or played at least ``min_seconds`` (Settings ▸ Sidebar "Show in History
    after"), judged by the FURTHEST point a play reached, so jumping back to rewatch
    the opening keeps it (owner, 2026-11-23). A finished one has its resume point
    cleared to 0, so ``watch_completed`` keeps it."""
    return and_(played(model),
                or_(finished(model), model.watch_progress >= min_seconds,
                    model.furthest_position >= min_seconds))


def in_user_category(name: str, model=ChannelDB):
    return model.user_category == name


def in_user_categories(names, model=ChannelDB):
    return model.user_category.in_(list(names))


def has_user_category(model=ChannelDB):
    return model.user_category.isnot(None)


def outside_user_categories(excluded, model=ChannelDB):
    """Not in any of the user's *excluded* categories (uncategorized passes)."""
    return or_(model.user_category.is_(None), ~model.user_category.in_(list(excluded)))


def engaged_episode(model=EpisodeDB):
    """An episode the user did something with: played, watched, started, favorited."""
    return or_(model.is_favorite == True, model.is_watched == True,  # noqa: E712
               model.watch_completed == True, model.watch_progress > 0,  # noqa: E712
               model.last_played.isnot(None), model.play_count > 0)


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
    return or_(
        favorite(model), hidden(model), rec_suppressed(model), played(model),
        model.play_count > 0, finished(model), model.watch_progress > 0,
        has_user_category(model),
        model.id.in_(select(WatchQueueDB.channel_id)),
        model.id.in_(select(UserRatingDB.channel_id)),
        and_(model.media_type == "series", episode),
    )
