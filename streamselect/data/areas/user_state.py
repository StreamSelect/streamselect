"""The user's own state on channels and episodes: watched, hidden, Not Interested,
history, categories, favourites."""

from __future__ import annotations

from streamselect.core.database import ChannelDB, EpisodeDB, UserRatingDB
from streamselect.core.repositories import RepositoryFactory
from streamselect.data.conditions.user_state import finished


class UserStateArea:
    def __init__(self, db) -> None:
        self._db = db

    def set_not_interested(self, channel_id: str, suppressed: bool) -> None:
        """Keep a title out of recommendations (or let it back). Turning it on clears a
        like/dislike, so the two never disagree."""
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.set_rec_suppressed(channel_id, suppressed)
            if suppressed:
                current = session.get(UserRatingDB, channel_id)
                if current:
                    session.delete(current)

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

    def assign_category(self, channel_ids, category: str, mood: "str | None") -> None:
        with self._db.session_scope() as session:
            RepositoryFactory(session).channels.assign_user_category(list(channel_ids), category, mood)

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
