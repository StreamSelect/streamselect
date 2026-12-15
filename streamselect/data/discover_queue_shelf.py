"""Your lists' top rows on Discover: Watch Alerts, Continue Watching, Up Next.

Design "Opening on Your Lists" (HQ1-HQ13), which split the one Watch Queue shelf
of "Discover as Your Dashboard" (DQ4):

* Watch Alerts: series with new episodes, then films your alert words matched
  that you have not opened (HQ4). TV-guide alerts have no poster and stay in the
  sidebar (HQ5).
* Continue Watching: queued titles you have started, a film part-watched or a
  series with any episode played, most recently watched first (HQ6). A title
  showing in Watch Alerts is left out here (HQ8).
* Up Next: the queued titles you have not started, in queue order (HQ9).

Films and series only: a queued episode shows as its series, once; a queued
live channel stays in the sidebar queue. The queue is a record of what the user
chose, so the global exclusions do not thin it (DR-0007's record-view
exemption); only an entry that cannot play now is left out (HQ12).
"""

from __future__ import annotations

from streamselect.core.discovery_engine import ContentCard, _dedup_cards, _to_card

#: Shelf keys, in page order.
ALERTS, CONTINUE, UP_NEXT = "watch_alerts", "continue_watching", "up_next"
KEYS = (ALERTS, CONTINUE, UP_NEXT)


def _cards_for_ids(session, ids, limit, sk) -> list[ContentCard]:
    """Up to *limit* cards for *ids*, in that order, one per title."""
    from streamselect.core.database import ChannelDB, MetadataDB

    ids = list(dict.fromkeys(ids))
    raw: list[ContentCard] = []
    cards: list[ContentCard] = []
    for start in range(0, len(ids), 200):          # a few batches until *limit* distinct titles
        chunk = ids[start:start + 200]
        rows = {ch.id: (ch, meta) for ch, meta in session.query(ChannelDB, MetadataDB)
                .outerjoin(MetadataDB, ChannelDB.metadata_id == MetadataDB.id)
                .filter(ChannelDB.id.in_(chunk))}
        raw += [_to_card(*rows[i], **sk) for i in chunk if i in rows]
        cards = _dedup_cards(raw)
        if len(cards) >= limit:
            break
    return cards[:limit]


def alert_ids(session, config, excluded_provider_ids) -> list[str]:
    """Series with new episodes, then unopened film matches, that can play now."""
    from streamselect.core.database import ChannelDB

    series = [s.get("series_channel_id") for s in (config.get_monitored_series() or [])
              if (s.get("unseen_new") or 0) > 0 and s.get("series_channel_id")]
    films = sorted(config.get_unviewed_vod_match_ids())
    wanted = list(dict.fromkeys(series + films))
    if not wanted:
        return []
    hidden = set(excluded_provider_ids or ())
    playable = {cid for cid, pid in session.query(ChannelDB.id, ChannelDB.provider_id)
                .filter(ChannelDB.id.in_(wanted)) if pid not in hidden}
    return [cid for cid in wanted if cid in playable]


def split_queue(session, excluded_provider_ids) -> tuple[list[str], list[str]]:
    """``(started, not started)`` queued film/series ids: started most recent
    first, not started in queue order."""
    from sqlalchemy import func

    from streamselect.core.repositories.queue import WatchQueueRepository
    from streamselect.core.user_state import UserChannelStateDB, UserEpisodeStateDB

    channels = list({e.channel_id: e.channel for e in WatchQueueRepository(session).get_all(
        hidden_provider_ids=set(excluded_provider_ids or ()))
        if e.available and e.channel is not None and e.media_type in ("movie", "series")}.values())
    film_ids = [ch.id for ch in channels if ch.media_type == "movie"]
    film_played = dict(session.query(
        UserChannelStateDB.channel_id, UserChannelStateDB.last_played).filter(
        UserChannelStateDB.channel_id.in_(film_ids), UserChannelStateDB.watch_progress > 0,
        UserChannelStateDB.watch_completed.is_(False)).all()) if film_ids else {}
    series_played = {(pid, sid): when for pid, sid, when in session.query(
        UserEpisodeStateDB.provider_id, UserEpisodeStateDB.series_id,
        func.max(UserEpisodeStateDB.last_played)).filter(
        UserEpisodeStateDB.last_played.isnot(None)).group_by(
        UserEpisodeStateDB.provider_id, UserEpisodeStateDB.series_id)}
    started, fresh = [], []
    for ch in channels:
        when = (film_played.get(ch.id, False) if ch.media_type == "movie"
                else series_played.get((ch.provider_id, ch.source_id), False))
        (started if when is not False else fresh).append((when, ch.id))
    started.sort(key=lambda t: (t[0] is not None, t[0] or 0), reverse=True)
    return [cid for _w, cid in started], [cid for _w, cid in fresh]


def get_list_cards(session, config, shelf_key: str, limit: int, sk: dict,
                   excluded_provider_ids) -> list[ContentCard]:
    """The cards of one of :data:`KEYS`."""
    alerts = alert_ids(session, config, excluded_provider_ids)
    if shelf_key == ALERTS:
        return _cards_for_ids(session, alerts, limit, sk)
    started, fresh = split_queue(session, excluded_provider_ids)
    if shelf_key == CONTINUE:
        shown = set(alerts)
        return _cards_for_ids(session, [c for c in started if c not in shown], limit, sk)
    return _cards_for_ids(session, fresh, limit, sk)
