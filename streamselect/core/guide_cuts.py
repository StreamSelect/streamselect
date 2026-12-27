"""The hours a searched guide leaves out: those in which no channel has a match.

The guide draws its hours to scale. A search can find one film tonight and another
tomorrow evening, and the empty hours between them are scrolling for nothing, so they are
cut out and the break is shown (``gui/guide_timeline``).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable

from streamselect.core.guide_shows import HALF_HOUR, half_hour_of

#: A shorter stretch without a match stays: a break in its place would save nothing.
WORTH_CUTTING = timedelta(hours=1)

Stretch = tuple[datetime, datetime]


def cuts_around(times: Iterable[Stretch], first: datetime, last: datetime) -> tuple[Stretch, ...]:
    """The stretches from *first* to *last* that none of *times* is in, soonest first.
    What is kept starts and ends on a half hour, so the clock above it reads well."""
    cuts, reached = [], first
    for start, stop in sorted(t for t in times if t[1] > first and t[0] < last):
        start = half_hour_of(start)
        if start - reached >= WORTH_CUTTING:
            cuts.append((reached, start))
        whole = half_hour_of(stop)
        reached = max(reached, whole if whole == stop else whole + HALF_HOUR)
    if reached > first and last - reached >= WORTH_CUTTING:
        cuts.append((reached, last))
    return tuple(cuts)
