"""The small icons on a version's button in "Available in": what you did with THAT version.

One version's own marks, never the title's (posters combine those, see
``core/title_marks.py``). A button standing for several versions (a region, "×3",
"+2 filtered") shows each mark any of them has.
"""

from __future__ import annotations

from typing import NamedTuple

from streamselect.gui import icons
from streamselect.gui.details_actions import resume_state


class Mark(NamedTuple):
    """An icon, the ``theme`` colour it is drawn in, and the words for its tooltip."""

    role: str
    colour_token: str
    words: str


#: (what it is, the test, icon, colour): the colours these marks already have in
#: the details pane's Similar rows.
_FLAGS = (
    ("In Favorites", lambda v: v.is_favorite, "favorite", "COLOR_GOLD"),
    ("In Watch Later", lambda v: v.in_queue, "watch_later_on", "COLOR_ACCENT_BLUE"),
    ("You liked this", lambda v: v.user_rating == 1, "like", "COLOR_ACCENT"),
    ("You disliked this", lambda v: v.user_rating == -1, "dislike", "COLOR_ACCENT_ORANGE"),
    ("Not interested", lambda v: v.is_rec_suppressed, "not_interested", "COLOR_MUTED"),
)


def can_resume(v) -> bool:
    """The Resume button's own rule, for a version that can be played at all."""
    return not v.is_inactive and resume_state(v.media_type, v.watch_progress, v.watch_completed)[0]


def _watch_mark(versions: list) -> "Mark | None":
    """A pie for the furthest version that can be resumed, else a tick for a watched one."""
    started = [v for v in versions if can_resume(v)]
    if started:
        v = max(started, key=lambda v: v.watch_percent)
        minutes, seconds = divmod(v.watch_progress, 60)
        words = f"Can be resumed from {minutes}:{seconds:02d}"
        if v.watch_percent:
            words += f", {v.watch_percent}% in"
        role = icons.WATCH_GLYPH_ROLES[icons.watch_progress_glyph(v.watch_percent, False, 0)]
        return Mark(role, "COLOR_PLAYBACK_IN_PROGRESS", words)
    if any(v.watch_completed and v.media_type != "live" for v in versions):
        return Mark("watched", "COLOR_OK", "Watched")
    return None


def marks_for(versions: list) -> list[Mark]:
    """Every mark *versions* have, the watch mark first."""
    watch = _watch_mark(versions)
    return ([watch] if watch else []) + [
        Mark(role, token, words) for words, has, role, token in _FLAGS if any(has(v) for v in versions)]


def tooltip(versions: list, marks: list[Mark], rest: str) -> str:
    """*marks* in words, above *rest*."""
    if not marks:
        return rest
    head = ["Among these:"] if len(versions) > 1 else []
    return "\n".join([*head, *(m.words for m in marks), rest])
