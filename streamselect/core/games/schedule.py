"""Games side by side on one clock: which row each goes on."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Iterable, TypeVar

T = TypeVar("T")


def in_rows(games: Iterable[T], span_of: Callable[[T], tuple[datetime, datetime]]) -> list[list[T]]:
    """*games*, each on the first row that is free when it starts, so they take as few
    rows as can be. They come soonest first; of those that start together, the first
    given is the highest."""
    rows: list[list[T]] = []
    free_at: list[datetime] = []
    for game in sorted(games, key=lambda g: span_of(g)[0]):
        start, stop = span_of(game)
        i = next((i for i, free in enumerate(free_at) if free <= start), None)
        if i is None:
            rows.append([game])
            free_at.append(stop)
        else:
            rows[i].append(game)
            free_at[i] = stop
    return rows
