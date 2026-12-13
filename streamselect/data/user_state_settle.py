"""After a refresh, keep the user's state on the right channel.

The state tables (:mod:`streamselect.core.user_state`) are the only record, keyed
by channel id. A refresh can move a title away from its id in two ways, settled
here:

- **Listed again.** A channel the source stopped listing and later lists again
  comes back as a fresh row with a new id. Identity is (source, type, stream
  number), never the id text (``channel_identity``), so the state row is matched
  on those and re-keyed to the row's id.
- **Reused id.** The source now lists a different movie or series under the
  number (owner, 2026-12-09: "the user row lets go instead of following it"). The
  state moves to the same title under another number on the same source when
  exactly one row has its name, else it is kept aside under a released key, so
  the new title inherits nothing. A live channel keeps its state whatever its
  title says: an event slot ("NHL | 01 - …") carries a different game every day
  and is still the same channel.

Episodes keep their ids for good (``{provider_id}_{episode_id}``), so nothing
needs settling for them.
"""

from __future__ import annotations

import time

from loguru import logger
from sqlalchemy import text

from streamselect.core.repositories.queue import is_rename

#: A title check applies to these; any other type follows its number.
_TITLED = ("movie", "series")
#: Marks a state row no channel holds any more.
RELEASED = "#released-"



def same_title(a: str, b: str) -> bool:
    """One title re-listed with more or less detail, either way round."""
    return is_rename(a, b) or is_rename(b, a)


_IDENTITY = text(
    "SELECT u.channel_id, u.title, u.media_type, c.id, c.name "
    "FROM user_channel_state u JOIN channels c ON c.provider_id = u.provider_id "
    "  AND c.media_type = u.media_type AND c.source_id = u.source_id "
    "WHERE u.provider_id = :pid AND instr(u.channel_id, '#') = 0 "
    "  AND (c.id <> u.channel_id OR c.name <> u.title)")
# Never onto a key another state row holds (two old ids of one channel, from
# before ids were typed): that row stays where it is.
_REKEY = text("UPDATE user_channel_state SET channel_id = :new, updated_at = CURRENT_TIMESTAMP "
              "WHERE channel_id = :old AND NOT EXISTS "
              "(SELECT 1 FROM user_channel_state o WHERE o.channel_id = :new)")
_HOME = text("SELECT c.id FROM channels c WHERE c.provider_id = :pid AND c.media_type = :mt "
             "AND c.name = :title AND c.id <> :id AND NOT EXISTS "
             "(SELECT 1 FROM user_channel_state o WHERE o.channel_id = c.id) LIMIT 2")
def settle_after_refresh(session, provider_id: str) -> dict[str, int]:
    """Settle one source's channel state after its catalog was stored; commits.

    Bounded by how many channels the user has touched on the source (thousands
    at most), never by the catalog: the identity join is on the unique index.

    Returns:
        Counts: ``rekeyed`` (listed again under a new id), ``released`` (reused
        number, kept aside), ``moved`` (reused number, state followed the title to
        its new number).
    """
    counts = {"rekeyed": 0, "released": 0, "moved": 0}
    for old_id, title, media_type, cid, name in session.execute(
            _IDENTITY, {"pid": provider_id}).all():
        if media_type in _TITLED and not same_title(title, name or ""):
            parked = f"{old_id}{RELEASED}{int(time.time())}"
            session.execute(_REKEY, {"new": parked, "old": old_id})
            homes = session.execute(_HOME, {"pid": provider_id, "mt": media_type,
                                            "title": title, "id": cid}).scalars().all()
            moved = len(homes) == 1 and session.execute(
                _REKEY, {"new": homes[0], "old": parked}).rowcount == 1
            counts["moved" if moved else "released"] += 1
            logger.info("User state let go of {} on a reused number: {!r} -> {!r}{}",
                        old_id, title, name, f" (followed to {homes[0]})" if moved else "")
        elif cid == old_id or session.execute(_REKEY, {"new": cid, "old": old_id}).rowcount != 1:
            continue        # same id, the title only re-listed; or the new key is taken
        else:
            counts["rekeyed"] += 1
    session.commit()
    if any(counts.values()):
        logger.info("User state settled for one source: {}", counts)
    return counts
