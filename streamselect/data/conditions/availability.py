"""Which of the titles you kept can still be played: ONE answer for Favorites,
History and the Watch Queue.

A record view keeps a title after its source stops offering it (DR-0007), so
each of those surfaces has to say which rows will not play. Unavailable is:

* **its source is hidden** — disabled, expired, or deleted
  (``ProviderRepository.get_hidden_provider_ids``, which already counts a
  deleted source's left-behind rows);
* **its source stopped listing it** — the source is fine, but its latest
  successful listing of that kind (live, film or series) did not include the
  title. Engaged rows survive the pruner on purpose, so without this they
  looked like any other row and failed when played (owner, 2026-12-13).

"Stopped listing" is read from two stamps the catalog writer already keeps:
every row a listing includes gets that listing's ``last_seen_at``, and the
source records when a listing SUCCEEDED. A row older than its kind's newest
stamp is gone only when the listing that set the newest stamp finished;
after a failed or partial listing, nothing is judged.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from streamselect.core.epg_utils import to_utc_naive

_VOD = ("movie", "series")


def _listed_at(session, pairs: set[tuple[str, str]]) -> dict[tuple[str, str], datetime]:
    """(provider_id, media_type) -> its newest listing stamp, for listings that
    finished. A pair missing from the result is not judged."""
    from sqlalchemy import func

    from streamselect.core.database import ChannelDB, ProviderDB

    providers = {p.id: p for p in session.query(
        ProviderDB.id, ProviderDB.last_catalog_refresh_at, ProviderDB.last_live_refresh_at
    ).filter(ProviderDB.id.in_({pid for pid, _ in pairs})).all()}
    out: dict[tuple[str, str], datetime] = {}
    for pid, media_type in pairs:
        p = providers.get(pid)
        if p is None:
            continue
        done = p.last_catalog_refresh_at
        if media_type not in _VOD and p.last_live_refresh_at:
            done = max(filter(None, (done, p.last_live_refresh_at)))
        if done is None:
            continue
        newest = (session.query(func.max(ChannelDB.last_seen_at))
                  .filter(ChannelDB.provider_id == pid, ChannelDB.media_type == media_type)
                  .scalar())
        # Success is stamped in local time when a listing ends; last_seen_at in
        # UTC when it starts, so a finished listing's end is never before it.
        if newest is not None and to_utc_naive(done) >= newest:
            out[(pid, media_type)] = newest
    return out


def delisted_ids(session, channels: Iterable) -> set[str]:
    """Ids of *channels* their (still present) source's latest finished listing
    left out. *channels* are rows with ``id``, ``provider_id``, ``media_type``
    and ``last_seen_at``; a row never stamped is never judged."""
    rows = [c for c in channels if c is not None and c.last_seen_at is not None]
    listed = _listed_at(session, {(c.provider_id, c.media_type) for c in rows})
    return {c.id for c in rows
            if (stamp := listed.get((c.provider_id, c.media_type))) and c.last_seen_at < stamp}


def unavailable_ids(session, channels: Iterable, hidden_provider_ids: set) -> set[str]:
    """Ids of *channels* that will not play: hidden source, or no longer listed."""
    rows = [c for c in channels if c is not None]
    return ({c.id for c in rows if c.provider_id in hidden_provider_ids}
            | delisted_ids(session, rows))
