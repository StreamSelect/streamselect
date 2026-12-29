"""The user's own state on channels and episodes: watched, hidden, Not Interested,
history, categories, favourites."""

from __future__ import annotations

from datetime import datetime

from streamselect.core.database import ChannelDB, EpisodeDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.conditions.user_state import finished


class UserStateArea:
    def __init__(self, db) -> None:
        self._db = db

    def set_not_interested(self, channel_id: str, suppressed: bool) -> None:
        """Keep a title out of recommendations (or let it back). Turning it on clears a
        like/dislike, so the two never disagree."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            repos.channels.set_rec_suppressed(channel_id, suppressed)
            if suppressed:
                repos.ratings.clear(channel_id)

    def not_interested_versions(self, channel_id: str) -> list[str]:
        """The versions of the title that are marked Not interested."""
        from streamselect.data.card_judgments import version_ids
        from streamselect.data.conditions.user_state import rec_suppressed
        with self._db.session_scope(commit=False) as session:
            return [cid for (cid,) in session.query(ChannelDB.id).filter(
                ChannelDB.id.in_(version_ids(session, channel_id)), rec_suppressed(ChannelDB))]

    def toggle_rating(self, channel_id: str, rating: int) -> int:
        """Set a like (1) or dislike (-1); the rating already set clears it. Returns the
        rating now stored (0 = none). A rating clears Not Interested."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            if repos.ratings.get(channel_id) == rating:
                repos.ratings.clear(channel_id)
                return 0
            repos.ratings.set(channel_id, rating)
            repos.channels.set_rec_suppressed(channel_id, False)
            return rating

    def set_favorite(self, channel_id: str, favorite: bool) -> bool:
        """Favourite (or unfavourite) one channel; False when it does not exist."""
        return bool(self.set_favorite_many([channel_id], favorite))

    def set_favorite_many(self, channel_ids, favorite: bool) -> list:
        """Favourite (or unfavourite) each channel in one transaction; returns the ids found."""
        found = []
        with self._db.session_scope() as session:
            channels = RepositoryFactory(session).channels
            for cid in channel_ids:
                ch = channels.get_by_id(cid)
                if ch:
                    ch.is_favorite = favorite
                    found.append(cid)
        return found

    def toggle_favorite(self, channel_id: str) -> "tuple[str, bool] | None":
        """Flip a channel's favourite; ``(name, now_favorite)``, or None when it does not exist."""
        with self._db.session_scope() as session:
            channels = RepositoryFactory(session).channels
            channel = channels.get_by_id(channel_id)
            if not channel:
                return None
            return channel.name, channels.toggle_favorite(channel_id)

    def all_watched(self, channel_ids) -> bool:
        """True when every one of *channel_ids* is marked watched (and there is one)."""
        ids = list(channel_ids)
        if not ids:
            return False
        with self._db.session_scope(commit=False) as session:
            done = session.query(ChannelDB).filter(ChannelDB.id.in_(ids),
                                                   finished(ChannelDB)).count()
        return done == len(ids)

    def mark_watched(self, channel_ids, watched: bool) -> None:
        ids = list(channel_ids)
        with self._db.session_scope() as session:
            channels = RepositoryFactory(session).channels
            if len(ids) == 1:
                channels.mark_watched(ids[0], watched=watched)
            else:
                channels.mark_watched_bulk(ids, watched=watched)

    def set_hidden(self, channel_id: str, hidden: bool) -> None:
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.set_hidden(channel_id, hidden)

    def set_hidden_many(self, channel_ids, hidden: bool) -> list:
        """Hide (or unhide) every channel in one transaction; returns the ids."""
        ids = list(channel_ids)
        with self._db.session_scope() as session:
            channels = RepositoryFactory(session).channels
            for cid in ids:
                channels.set_hidden(cid, hidden)
        return ids

    def delete_category(self, name: str):
        """Delete one of the user's own lists (its titles stay in the library)."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.delete_user_category(name)

    def reconnect(self, orphan_id: str, live_id: str) -> None:
        """Move what the user did with a title on a hidden source onto its live copy,
        in one transaction."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.reconnect_engaged_content(orphan_id, live_id)

    def remove_from_history(self, channel_id: str) -> "str | None":
        """Take a channel out of History; its name, or None when it does not exist."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            channel = repos.channels.get_by_id(channel_id)
            if not channel:
                return None
            name = channel.name
            repos.channels.remove_from_history(channel_id)
            return name

    def assign_category(self, channel_ids, category: str, mood: "str | None") -> int:
        """Put the channels in one of the user's own lists; how many were updated."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.assign_user_category(
                list(channel_ids), category, mood)

    def categories(self) -> list:
        """The user's own lists (``get_all_user_categories``)."""
        with self._db.session_scope(commit=False) as session:
            return RepositoryFactory(session).channels.get_all_user_categories()

    def category_members(self, name: str) -> list:
        """The channels in one of the user's own lists, as plain rows."""
        from streamselect.data.plain import plain_row
        with self._db.session_scope(commit=False) as session:
            return [plain_row(ch) for ch in
                    RepositoryFactory(session).channels.get_by_user_category(name)]

    def remove_from_category(self, channel_ids) -> None:
        """Take channels out of whichever of the user's lists they are in."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.remove_user_category(list(channel_ids))

    def toggle_episode_favorite(self, episode_id: str) -> "tuple[bool, str] | None":
        """Flip one episode's favourite; ``(now_favourite, title)``, None when it is gone."""
        with self._db.session_scope() as session:
            ep = session.get(EpisodeDB, episode_id)
            if ep is None:
                return None
            ep.is_favorite = not bool(ep.is_favorite)
            return bool(ep.is_favorite), ep.title or "Episode"

    def unavailable_favorites_count(self) -> int:
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            hidden = set(repos.providers.get_hidden_provider_ids())
            return sum(1 for d in repos.channels.get_favorites_dto(hidden_provider_ids=hidden)
                       if not d.available)

    def clear_unavailable_favorites(self) -> None:
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            repos.channels.clear_unavailable_favorites(set(repos.providers.get_hidden_provider_ids()))

    def favorites(self, adult_mode: str = "all") -> tuple[list, list]:
        """``(channel DTOs, episode DTOs)`` for Favorites; a hidden source's are
        kept and marked unavailable (a record view, DR-0007)."""
        from streamselect.core.repositories.dtos import FavoriteDTO
        from streamselect.data.conditions.user_state import released_rows
        with self._db.session_scope(commit=False) as session:
            repos = RepositoryFactory(session)
            hidden = set(repos.providers.get_hidden_provider_ids())
            released = [FavoriteDTO(id=r.channel_id, name=r.title, media_type=r.media_type,
                                    last_played=r.last_played, provider_id=r.provider_id,
                                    available=False, search_title=_saved_title(r.title))
                        for r in released_rows(session, favorites=True)]
            return (repos.channels.get_favorites_dto(adult_mode=adult_mode,
                                                     hidden_provider_ids=hidden) + released,
                    repos.episodes.get_favorites_dto(hidden_provider_ids=hidden))

    def history(self, *, limit: int, adult_mode: str, min_seconds: int) -> list:
        """History's rows, newest first (``build_history_dtos``)."""
        from streamselect.core.repositories import dtos
        from streamselect.data.conditions.user_state import released_rows
        with self._db.session_scope(commit=False) as session:
            rows = dtos.build_history_dtos(RepositoryFactory(session), limit=limit,
                                           adult_mode=adult_mode, min_seconds=min_seconds)
            rows += [dtos.HistoryDTO(id=r.channel_id, name=r.title, media_type=r.media_type,
                                     episode_code=None, last_played=r.last_played,
                                     detected_title=_saved_title(r.title), available=False,
                                     search_title=_saved_title(r.title))
                     for r in released_rows(session, favorites=False)]
        rows.sort(key=lambda d: d.last_played or datetime.min, reverse=True)
        return rows[:limit]

    def record_play(self, channel_id: str):
        """Bump the play count and last-played; the channel's media type (None when gone)."""
        with self._db.session_scope() as session:
            channels = RepositoryFactory(session).channels
            channels.mark_played(channel_id)
            ch = channels.get_by_id(channel_id)
            return ch.media_type if ch is not None else None

    def episode_position(self, episode_id: str) -> int:
        """An episode's saved resume point in seconds (0 when it is gone)."""
        with self._db.session_scope(commit=False) as session:
            ep = RepositoryFactory(session).episodes.get_by_id(episode_id)
            return int(ep.watch_progress or 0) if ep is not None else 0

    def clear_history(self, *, forget_plays_recorded: bool = False) -> int:
        """Forget all History; with *forget_plays_recorded*, also what source analytics
        recorded the user playing (one transaction)."""
        with self._db.session_scope() as session:
            repos = RepositoryFactory(session)
            count = repos.channels.clear_history()
            if forget_plays_recorded:
                repos.playback_events.forget_what_was_played()
            return count

    def clear_history_older_than(self, days: int) -> int:
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.clear_history_older_than(days)

    def clear_history_in_range(self, not_before, not_after) -> tuple:
        """Forget History played inside the window; ``(count, snapshot)`` for Undo."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.clear_history_in_range(not_before, not_after)

    def restore_history(self, snapshot) -> int:
        """Undo :meth:`clear_history_in_range`; rows played since keep their newer state."""
        with self._db.session_scope() as session:
            return RepositoryFactory(session).channels.restore_history_snapshot(snapshot)


def _saved_title(raw: str) -> str:
    """The title a parked state row was saved under, without the source's prefix,
    quality or year: what its row shows and what the recovery search looks for.
    Parsed here because a parked row has no channel to carry the stored fields."""
    from streamselect.core.channel_name_utils import parse_channel_name
    return parse_channel_name(raw or "").bare_name or raw or ""
