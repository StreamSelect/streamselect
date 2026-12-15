"""A counter that moves whenever the TV guide's programme rows change."""

from __future__ import annotations

__all__ = ["guide_changed", "guide_generation"]

_guide_generation = 0


def guide_changed() -> None:
    """Record that programme rows were added, removed or relinked.

    Every write to ``epg_programmes`` goes through :func:`delete_programmes_chunked`
    or the guide store (``data/areas/epg_store.py``), and both call this. The
    watch-alert search keeps its answer until this number moves.
    """
    global _guide_generation
    _guide_generation += 1


def guide_generation() -> int:
    return _guide_generation
