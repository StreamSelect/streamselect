"""Which channels and titles are labelled with a picture quality they don't play at.

Only what has been played can be judged: the app measures the picture as it plays
(:func:`~streamselect.core.stream_info.measured_picture`), and the label is the quality
word in the name. One row per source, so a source whose labels promise more than it
sends stands out. Every enabled source, whatever your exclusions hide: this is a count of
the library, not a view of it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select

from streamselect.core.database import ChannelDB, ProviderDB
from streamselect.core.guide_shows import mislabelled
from streamselect.core.playback_models import StreamInfoDB
from streamselect.core.quality_vocab import QUALITY_TIER_RANK
from streamselect.core.repositories.stream_info import StreamInfoRepository
from streamselect.core.stream_info import measured_picture

BELOW, ABOVE, RIGHT, UNSAID = "below", "above", "right", "unsaid"


@dataclass(frozen=True)
class SourceLabels:
    provider_id: str
    name: str
    #: How many of its played channels and titles are BELOW, ABOVE, RIGHT or UNSAID.
    counts: dict

    @property
    def measured(self) -> int:
        return sum(self.counts.values())


def _verdict(claimed: Optional[str], measured: str) -> str:
    if (claimed or "").strip().upper() not in QUALITY_TIER_RANK:
        return UNSAID
    return {-1: BELOW, 1: ABOVE, 0: RIGHT}[mislabelled(claimed, measured)]


def _judged(session) -> list[tuple[str, str, str]]:
    """``(channel id, source id, verdict)`` of everything measured on an enabled source."""
    rows = session.execute(
        select(ChannelDB.id, ChannelDB.provider_id, ChannelDB.detected_quality)
        .join(ProviderDB, ProviderDB.id == ChannelDB.provider_id)
        .where(ProviderDB.is_active.is_(True), ChannelDB.id.in_(select(StreamInfoDB.channel_id)))).all()
    seen = StreamInfoRepository(session).get_many([cid for cid, _, _ in rows])
    out = []
    for cid, provider_id, claimed in rows:
        if measured := measured_picture(seen.get(cid))["measured"]:
            out.append((cid, provider_id, _verdict(claimed, measured)))
    return out


def quality_labels(session) -> tuple[SourceLabels, ...]:
    """Every source with something measured, the most labels that promise too much first."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for _, provider_id, verdict in _judged(session):
        counts[provider_id][verdict] += 1
    names = dict(session.execute(select(ProviderDB.id, ProviderDB.name)).all())
    return tuple(sorted((SourceLabels(pid, names.get(pid) or "", dict(n)) for pid, n in counts.items()),
                        key=lambda s: (-s.counts.get(BELOW, 0), s.name.casefold())))


def quality_label_ids(session, *, provider_id: str, verdict: Optional[str] = None) -> list[str]:
    """The channels and titles behind one count (*verdict* None: all that were measured)."""
    return [cid for cid, pid, v in _judged(session) if pid == provider_id and verdict in (None, v)]
