"""The order of one loaded channel list, worked out once and then read page by page.

A collapsed list groups every copy of every title before it can say which row comes
first, so each page cost what the whole library costs: 0.89 s a page on 139,000 titles,
however far down. Reading the whole order takes 0.99 s once; a page of it by id 4 ms.
"""

from __future__ import annotations

from typing import Iterable


class ListOrder:
    """Belongs to one load (it travels in the load's params) and is dropped with it, so a
    new filter, search or refresh never reads an old one. Empty until a second page is
    asked for: a list nobody scrolls costs nothing more."""

    def __init__(self) -> None:
        self._ids: list[str] | None = None
        self._copies: list[int] = []

    @property
    def known(self) -> bool:
        return self._ids is not None

    def learn(self, rows: Iterable[tuple[str, int]]) -> None:
        """Take every ``(channel id, number of copies)``, in list order."""
        ids, copies = [], []
        for channel_id, count in rows:
            ids.append(channel_id)
            copies.append(count)
        self._ids, self._copies = ids, copies

    def read(self, query, offset: int, limit: int) -> list[tuple[str, int]]:
        """The page at *offset* of *query* (rows of ``(channel id, copies)``), which runs
        whole the first time and not again."""
        if not self.known:
            self.learn(query.all())
        return self.page(offset, limit)

    def page(self, offset: int, limit: int) -> list[tuple[str, int]]:
        end = offset + limit
        return list(zip((self._ids or [])[offset:end], self._copies[offset:end]))
