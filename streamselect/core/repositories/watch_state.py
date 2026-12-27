"""What watching does to a row, said once for channels (movies, series) and episodes.

Both keep the same fields; an episode also has ``is_watched``. Each function changes the
row it is given: the caller finds it and commits.
"""

from __future__ import annotations

from datetime import datetime


#: Everything watching writes on a channel, and what "never watched" is for each. Read by
#: whatever moves or clears a history, so a new column is in all of them at once
#: (guard: tests/test_watch_state_is_listed_once.py).
WATCH_STATE = {"last_played": None, "last_played_via": None, "play_count": 0, "watch_progress": 0,
               "watch_percent": 0, "watch_completed": False, "furthest_position": 0}


def read_state(row) -> dict:
    """The row's watch state; an unset field reads as never watched."""
    return {f: getattr(row, f) or never for f, never in WATCH_STATE.items()}


def clear_state(row) -> None:
    """As if it had never been watched."""
    for f, never in WATCH_STATE.items():
        setattr(row, f, never)


def _finish(row, watched: bool) -> None:
    row.watch_completed = watched
    if hasattr(type(row), "is_watched"):
        row.is_watched = watched


def set_played(row) -> None:
    """One more play, now."""
    row.last_played = row.updated_at = datetime.now()
    row.play_count = (row.play_count or 0) + 1


def set_watched(row, watched: bool, *, forget_play: bool = False) -> None:
    """Marked by hand. Watched counts as chosen ("manual", drawn solid); unwatched forgets the
    resume point and how it was played, so it reads like a title never watched.
    *forget_play* (unwatching only) also takes it out of History: the answer "I didn't
    watch them" means it was never seen (owner, 2026-11-22)."""
    _finish(row, watched)
    row.watch_percent = 100 if watched else 0
    row.last_played_via = "manual" if watched else None
    if not watched:
        row.watch_progress = row.furthest_position = 0
        if forget_play:
            row.last_played = None
    row.updated_at = datetime.now()


def set_progress(row, position_s: float, duration_s: float, threshold: float, played_via: str) -> bool:
    """A play that stopped at *position_s*; True when that finished it. Finished clears the
    resume point. Short of *threshold* the point is kept, and a title already finished STAYS
    watched: a rewatch you stop halfway keeps its mark and its place in History (owner,
    2026-11-23). Only marking it unwatched takes the mark back."""
    part = position_s / duration_s if duration_s and duration_s > 0 else 0
    completed = bool(part) and part >= threshold
    row.last_played = row.updated_at = datetime.now()
    row.last_played_via = played_via
    row.furthest_position = max(int(row.furthest_position or 0), int(position_s))
    if completed:
        _finish(row, True)
    row.watch_percent = 100 if completed else min(100, max(0, round(part * 100)))
    row.watch_progress = 0 if completed else max(0, int(position_s))
    return completed
