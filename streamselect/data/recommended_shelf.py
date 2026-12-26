"""The recommendations, worked out once and remembered: Discover's shelf and the sidebar.

Working them out takes seconds (8-13 s on a large library), and the answer rarely
changes between visits. So the last answer is kept
with the profile (``config.discover_recommended_cache``) beside a fingerprint of
everything the answer depends on: your likes and dislikes, favourites, what you
last played, the catalogue's size and newest addition, the exclusions and sources
in scope, the scoring and version settings, and the day (so a title shown many times
gives way to others). Same fingerprint: the kept titles are shown
and nothing is worked out. A different one: the kept titles still show at once
(``stale_cards``), and the fresh answer replaces them when it is ready.

Every exclusion axis comes from
:func:`~streamselect.core.preference_engine.recommendation_scope`, the one place
that knows what a recommendation may contain (the shelf assembles none itself).
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import asdict
from datetime import date

from sqlalchemy import or_, select

from streamselect.core.discovery_engine import ContentCard, _to_card
from streamselect.core.preference_engine import ScoredChannel
from streamselect.data.library_marks import library_marks

#: Titles kept per answer: more than any view shows, so taking a few away as they are
#: queued or turned down leaves the view full.
KEEP = 40

#: Held while an answer is worked out, so a second asker waits for it, not repeats it.
_working_out = threading.Lock()


def fingerprint(session, config) -> str:
    """A short digest of every input the recommendations depend on."""
    from streamselect.core.preference_engine import RecScoringSettings
    from streamselect.data.preference_scoring import recommendation_scope

    ratings_n, rated_at, channels_n, added, played_at, favourites = library_marks(session)
    ratings, channels = (ratings_n, rated_at), (channels_n, added, played_at)
    scope = sorted((k, repr(sorted(map(str, v)) if isinstance(v, (list, set, frozenset, tuple)) else v))
                   for k, v in recommendation_scope(session, config).items())
    raw = repr((tuple(map(str, ratings)), tuple(map(str, channels)), favourites, scope,
                repr(RecScoringSettings.from_config(config)), date.today().isoformat(),
                repr([getattr(config, f"preferred_version_{k}", None)
                      for k in ("prefixes", "provider_ids", "quality")])))
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _cards_in_order(session, ids: list[str]) -> list[ContentCard]:
    """Cards for *ids*, in that order (rows come back in id order otherwise)."""
    from streamselect.core.database import ChannelDB, MetadataDB

    order = {cid: n for n, cid in enumerate(ids)}
    rows = (session.query(ChannelDB, MetadataDB)
            .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
            .filter(ChannelDB.id.in_(list(order))).all())
    rows.sort(key=lambda pair: order.get(pair[0].id, len(order)))
    return [_to_card(ch, meta) for ch, meta in rows]


def stale_cards(session, config) -> list[ContentCard]:
    """The last recommendations kept, whatever has changed since (to show at once)."""
    return _cards_in_order(session, list((config.discover_recommended_cache or {}).get("ids") or []))


def is_current(session, config) -> bool:
    """True when the kept recommendations were worked out from today's inputs."""
    kept = config.discover_recommended_cache or {}
    return bool(kept.get("ids")) and kept.get("fp") == fingerprint(session, config)


def recommendations(session, config, limit: int, *, again: bool = False) -> list[ScoredChannel] | None:
    """The scored titles in order: the kept answer while it is current, else a fresh one.

    The sidebar and Discover both read this, so one change is worked out once however
    many of them ask. What you have queued, favorited, hidden or turned down since is
    left out as it is read, which needs no new answer.

    Args:
        session: An open session.
        config: The application ``Config``; a fresh answer is kept on it (in memory:
            the view that asked saves the profile).
        limit: Maximum titles to return.
        again: Work it out even when the kept answer is current.

    Returns:
        At most *limit* titles; None while there is no taste signal to go by.
    """
    asked_with = (config.discover_recommended_cache or {}).get("fp")
    with _working_out:
        kept = config.discover_recommended_cache or {}
        fp = fingerprint(session, config)
        # Whoever waited here for the same answer uses it, even when told "again".
        redo = again and kept.get("fp") == asked_with
        if redo or kept.get("fp") != fp or "rows" not in kept or kept.get("asked", 0) < limit:
            kept = _work_out(session, config, fp, max(limit, KEEP))
            config.discover_recommended_cache = kept
    if kept.get("no_taste"):
        return None
    rows = [ScoredChannel(**{**row, "score_people": tuple(row["score_people"])}) for row in kept["rows"]]
    gone = _acted_on_since(session, [r.channel_id for r in rows])
    return [r for r in rows if r.channel_id not in gone][:limit]


def _work_out(session, config, fp: str, limit: int) -> dict:
    """The answer as it is kept: plain values, since it is saved with the profile."""
    from streamselect.core.preference_engine import RecScoringSettings, version_score
    from streamselect.data.preference_scoring import compute_weights, recommendation_scope, score_candidates

    settings = RecScoringSettings.from_config(config)
    weights = compute_weights(session, settings=settings)
    if weights.is_empty():
        return {"fp": fp, "ids": [], "rows": [], "asked": limit, "no_taste": True}
    recs = score_candidates(
        session, weights, limit=limit,
        **recommendation_scope(session, config),
        version_scorer=lambda ch: version_score(ch, config),
        diversify_people=True,
        settings=settings,
    )
    return {"fp": fp, "ids": [r.channel_id for r in recs], "asked": limit,
            "rows": [{**asdict(r), "score_people": list(r.score_people)} for r in recs]}


def _acted_on_since(session, ids: list[str]) -> set[str]:
    """Which of *ids* the engine would no longer pick: a title queued or favorited in
    any copy, or this copy hidden or marked not interested."""
    from streamselect.core.database import ChannelDB, WatchQueueDB
    from streamselect.data.conditions.user_state import favorite, hidden, rec_suppressed

    if not ids:
        return set()
    picks = session.query(ChannelDB.id, ChannelDB.content_key).filter(ChannelDB.id.in_(ids)).all()
    gone = {cid for (cid,) in session.query(ChannelDB.id).filter(
        ChannelDB.id.in_(ids), or_(hidden(), rec_suppressed()))}
    taken = or_(ChannelDB.id.in_(select(WatchQueueDB.channel_id)), favorite())
    keys = [key for _cid, key in picks if key]
    taken_keys = {key for (key,) in session.query(ChannelDB.content_key).filter(
        ChannelDB.content_key.in_(keys), taken)}
    taken_ids = {cid for (cid,) in session.query(ChannelDB.id).filter(ChannelDB.id.in_(ids), taken)}
    listed = {cid for cid, _key in picks}
    return (gone | taken_ids | (set(ids) - listed)
            | {cid for cid, key in picks if key in taken_keys})


def get_recommended(session, config, limit: int = 30) -> list[ContentCard]:
    """The Recommended shelf, in score order; empty when there is no taste signal yet."""
    recs = recommendations(session, config, limit)
    return _cards_in_order(session, [r.channel_id for r in recs]) if recs else []
