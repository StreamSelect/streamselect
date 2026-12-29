"""Your marks on a title, read for its posters: liked, disliked, not interested,
favourite, in the queue, watched, part-watched.

Owner: "content that I've rated should show my rating on it, so I know what I've
already seen", and (2026-12-29) a poster shows every mark whichever version has it.
Marks are stored per ROW but a poster is the TITLE, so they are collapsed at read
on the stored ``content_key`` (CLAUDE.md "Judgment applies to the title").
"""

from __future__ import annotations

from sqlalchemy import or_

from streamselect.core.content_identity import title_key
from streamselect.core.title_marks import TitleMarks, with_marks


def title_marks(session, titles) -> "dict[str, TitleMarks]":
    """Marks for each ``(channel_id, content_key)`` of *titles*, by ``title_key``.
    Every title asked about is in the answer."""
    from streamselect.core.database import ChannelDB, WatchQueueDB
    from streamselect.core.user_state import UserChannelStateDB

    titles = list(titles)
    if not titles:
        return {}
    asked = or_(ChannelDB.content_key.in_({key for _, key in titles if key}),
                ChannelDB.id.in_({cid for cid, _ in titles}))
    found: dict[str, dict] = {title_key(key, cid): {} for cid, key in titles}

    def of(key, cid) -> dict:
        return found.setdefault(title_key(key, cid), {})

    s = UserChannelStateDB
    for cid, key, rating, suppressed, favorite, watched, position, percent in (
            session.query(ChannelDB.id, ChannelDB.content_key, s.user_rating, s.is_rec_suppressed,
                          s.is_favorite, s.watch_completed, s.watch_progress, s.watch_percent)
            .join(s, s.channel_id == ChannelDB.id).filter(asked)):
        m = of(key, cid)
        if rating:
            m["rating"] = min(m.get("rating", 1), rating)
        for name, on in (("is_rec_suppressed", suppressed), ("is_favorite", favorite), ("watched", watched)):
            if on:
                m[name] = True
        if position:
            m["progress"] = max(m.get("progress", 0.0), (percent or 0) / 100)
    for cid, key in (session.query(ChannelDB.id, ChannelDB.content_key)
                     .join(WatchQueueDB, WatchQueueDB.channel_id == ChannelDB.id)
                     .filter(WatchQueueDB.episode_id.is_(None), asked)):
        of(key, cid)["in_queue"] = True
    return {k: TitleMarks(**m) for k, m in found.items()}


def with_judgments(session, cards: list) -> list:
    """*cards* showing your marks on their titles. One read for a page of cards."""
    return with_marks(cards, title_marks(session, [(c.channel_id, c.content_key) for c in cards]))


def version_ids(session, channel_id: str) -> list[str]:
    """*channel_id* and every other version of its title."""
    from streamselect.core.database import ChannelDB

    key = session.query(ChannelDB.content_key).filter(ChannelDB.id == channel_id).scalar()
    if not key:
        return [channel_id]
    return [cid for (cid,) in session.query(ChannelDB.id).filter(ChannelDB.content_key == key)]
