"""The subtitles picked for a movie or an episode, ready for the player.

The picks are stored in the library (``data/areas/subtitles.py``); this is the copy in
memory that starting a stream reads, so pressing Play never waits on the database. Same
shape as ``core/app_tuning.py``: whoever reads the library hands the picks to :func:`use`.
Empty while the setting is off, so nothing picked earlier is played.
"""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class ChosenSubtitle:
    """One pick: for one copy of a title, or one episode."""

    content_id: str
    language: str
    label: str             # what kind of release it was made for: "Blu-ray"
    path: str
    delay_ms: int = 0      # shown this much later; negative = earlier


_chosen: dict[str, ChosenSubtitle] = {}


def use(picks) -> None:
    """Take every stored pick, replacing what was held."""
    global _chosen
    _chosen = {p.content_id: p for p in picks}


def keep(pick: ChosenSubtitle) -> None:
    _chosen[pick.content_id] = pick


def drop(content_id: str) -> None:
    _chosen.pop(content_id, None)


def for_content(content_id: str | None) -> ChosenSubtitle | None:
    return _chosen.get(content_id) if content_id else None


def for_path(path: str | None) -> ChosenSubtitle | None:
    """The pick a player window is showing, told by the file it loaded."""
    return next((p for p in list(_chosen.values()) if p.path == path), None) if path else None


def any_chosen() -> bool:
    return bool(_chosen)


def shifted(pick: ChosenSubtitle, delay_ms: int) -> ChosenSubtitle:
    return replace(pick, delay_ms=int(delay_ms))


def player_options(content_id: str | None) -> dict[str, str]:
    """mpv's per-stream options for *content_id*'s pick; ``{}`` without one.

    mpv shows a subtitle file given this way ahead of the stream's own tracks, and takes
    both options off again for the next stream (measured on mpv 0.42).
    """
    pick = for_content(content_id)
    if pick is None:
        return {}
    return {"sub-files-append": pick.path, "sub-delay": f"{pick.delay_ms / 1000:g}"}
