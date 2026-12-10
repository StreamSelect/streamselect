"""After a refresh, put the user's state back where it belongs (phase 3).

The state tables (:mod:`streamselect.core.user_state`) are the record; the
columns on ``channels``/``episodes`` are what every reader still reads. A refresh
can leave the two apart in three ways, settled here:

- **Listed again.** A channel the source stopped listing and later lists again
  comes back as a fresh row: a new id, default columns. Identity is (source,
  type, stream number), never the id text (``channel_identity``), so the state
  row is matched on those, re-keyed to the row's id, and copied back onto it.
- **Reused id.** The source now lists a different movie or series under the
  number (owner, 2026-12-09: "the user row lets go instead of following it").
  The channel's columns are cleared so the new title inherits nothing. The state
  moves to the same title under another number on the same source when exactly
  one row has its name, else it is kept aside under a released key. A live
  channel keeps its state whatever its title says: an event slot ("NHL | 01 -
  …") carries a different game every day and is still the same channel.
- **State lost on the row** with the same id (an older build wrote while the
  triggers were absent, or a re-insert kept the id): copied back.

Episodes keep their ids for good (``{provider_id}_{episode_id}``), so only the
last case applies to them.
"""

from __future__ import annotations

import time

from loguru import logger
from sqlalchemy import text

from streamselect.core.repositories.queue import is_rename
from streamselect.core.user_state import CHANNEL_FIELDS, EPISODE_FIELDS, NOT_NULL_FIELDS

#: A title check applies to these; any other type follows its number.
_TITLED = ("movie", "series")
#: Marks a state row no channel holds any more.
RELEASED = "#released-"

_CH = [f for f, _ in CHANNEL_FIELDS]
_EP = [f for f, _ in EPISODE_FIELDS]


def same_title(a: str, b: str) -> bool:
    """One title re-listed with more or less detail, either way round."""
    return is_rename(a, b) or is_rename(b, a)


def _differs(fields: list[str], row: str) -> str:
    return " OR ".join(f"COALESCE({row}.{f}, 0) IS NOT u.{f}" if f in NOT_NULL_FIELDS
                       else f"{row}.{f} IS NOT u.{f}" for f in fields)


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
# The trigger stays quiet: every column at its default and no state row on the id.
_CLEAR = text("UPDATE channels SET " + ", ".join(
    f"{f} = {'0' if f in NOT_NULL_FIELDS else 'NULL'}" for f in _CH) + " WHERE id = :id")
_HOME = text("SELECT c.id FROM channels c WHERE c.provider_id = :pid AND c.media_type = :mt "
             "AND c.name = :title AND c.id <> :id AND NOT EXISTS "
             "(SELECT 1 FROM user_channel_state o WHERE o.channel_id = c.id) LIMIT 2")
_COPY_BACK = text(
    "UPDATE channels SET " + ", ".join(f"{f} = u.{f}" for f in _CH)
    + " FROM user_channel_state u WHERE u.channel_id = channels.id AND u.provider_id = :pid "
    "AND (" + _differs(_CH, "channels") + ")")
_COPY_BACK_EPISODES = text(
    "UPDATE episodes SET " + ", ".join(f"{f} = u.{f}" for f in _EP)
    + " FROM user_episode_state u WHERE u.episode_id = episodes.id AND u.provider_id = :pid "
    "AND u.series_id = :sid AND (" + _differs(_EP, "episodes") + ")")


def settle_after_refresh(session, provider_id: str) -> dict[str, int]:
    """Settle one source's channel state after its catalog was stored; commits.

    Bounded by how many channels the user has touched on the source (thousands
    at most), never by the catalog: the identity join is on the unique index.

    Returns:
        Counts: ``rekeyed`` (listed again under a new id), ``released`` (reused
        number, kept aside), ``moved`` (reused number, state followed the title to
        its new number), ``restored`` (rows whose columns were copied back).
    """
    counts = {"rekeyed": 0, "released": 0, "moved": 0, "restored": 0}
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
        # The state has left old_id: what is on that row now inherits none of it.
        session.execute(_CLEAR, {"id": old_id})
    counts["restored"] = session.execute(_COPY_BACK, {"pid": provider_id}).rowcount or 0
    session.commit()
    if any(counts.values()):
        logger.info("User state settled for one source: {}", counts)
    return counts


def settle_episodes(session, provider_id: str, series_id: str) -> int:
    """Copy episode state back onto a series' stored episodes; commits.

    Returns:
        How many episode rows got their state back.
    """
    restored = session.execute(_COPY_BACK_EPISODES,
                               {"pid": provider_id, "sid": series_id}).rowcount or 0
    session.commit()
    return restored
