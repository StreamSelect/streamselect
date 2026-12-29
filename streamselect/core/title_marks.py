"""What you did with a title, whichever of its versions you did it on.

A poster stands for every version of a title, so it shows what any of them has.
The details pane shows one version at a time and never uses this.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from streamselect.core.content_identity import title_key


@dataclass(frozen=True)
class TitleMarks:
    """Your marks on a title. A dislike anywhere outweighs a like elsewhere."""

    rating: int = 0
    is_rec_suppressed: bool = False
    is_favorite: bool = False
    in_queue: bool = False
    watched: bool = False
    progress: float = 0.0       # how far in, 0-1, for the furthest version that can be resumed


def with_marks(cards: list, marks: "dict[str, TitleMarks]") -> list:
    """*cards* showing *marks* (by ``title_key``); a title *marks* does not name is unchanged."""
    out = []
    for c in cards:
        m = marks.get(title_key(c.content_key, c.channel_id))
        out.append(c if m is None else replace(
            c, user_rating=m.rating, is_liked=m.rating == 1, is_rec_suppressed=m.is_rec_suppressed,
            is_favorite=m.is_favorite, in_queue=m.in_queue, already_watched=m.watched,
            progress_fraction=0.0 if m.watched else m.progress))
    return out
