"""The searches you made, one list per place you search.

A list is kept newest first, each search once. The first few are "recent"; the rest
follow by age or by how often each was used. How many of either is the user's
(``app_tuning``: ``search_recent``, ``search_earlier``).

The lists live in ``Config.search_history``, ``{place: [{"words", "at", "uses"}]}``, apart
from each other, so a place can be shown another's searches later without losing any.
"""

from __future__ import annotations

from typing import Callable

from streamselect.core import app_tuning
from streamselect.core.epg_utils import now_utc
from streamselect.core.guide_shows import says

#: The places with a list of their own.
SEARCH, GUIDE, SPORTS = "search", "guide", "sports"
#: ``Config.search_history_order``: how the earlier searches are sorted.
NEWEST, MOST_USED = "newest", "most_used"


class SearchHistory:
    """One place's list. *save* is called after each change."""

    def __init__(self, config, place: str, save: Callable[[], None]) -> None:
        self._config, self._place, self._save = config, place, save

    @property
    def on(self) -> bool:
        return self._config.search_history_enabled is True

    @property
    def order(self) -> str:
        return MOST_USED if self._config.search_history_order == MOST_USED else NEWEST

    def set_order(self, order: str) -> None:
        self._config.search_history_order = order
        self._save()

    def _all(self) -> list[dict]:
        return self._kept(self._config.search_history.get(self._place, ()))

    @staticmethod
    def _kept(entries) -> list[dict]:
        """As many as are listed; the oldest make room."""
        return list(entries)[:app_tuning.value("search_recent") + app_tuning.value("search_earlier")]

    def _store(self, entries: list[dict]) -> None:
        self._config.search_history = {**self._config.search_history, self._place: self._kept(entries)}
        self._save()

    def used(self, words: str) -> None:
        """*words* were searched for and led somewhere: they go to the top."""
        words = " ".join(words.split())
        if not words or not self.on:
            return
        entries, same = self._all(), words.casefold()
        uses = sum(e["uses"] for e in entries if e["words"].casefold() == same)
        self._store([{"words": words, "at": now_utc().isoformat(timespec="seconds"), "uses": uses + 1},
                     *(e for e in entries if e["words"].casefold() != same)])

    def forget(self, words: str) -> None:
        self._store([e for e in self._all() if e["words"] != words])

    def clear(self) -> None:
        self._store([])

    def lists(self) -> tuple[list[dict], list[dict]]:
        """(the recent searches, the earlier ones in the order picked). None is in both."""
        entries, recent = self._all(), app_tuning.value("search_recent")
        rest = entries[recent:]
        if self.order == MOST_USED:
            rest.sort(key=lambda e: -e["uses"])   # newest first among equals
        return entries[:recent], rest

    def matching(self, typed: str) -> list[dict]:
        """The few to offer while *typed* is being typed."""
        recent, rest = self.lists()
        found = [e for e in recent + rest if says(e["words"], typed) and e["words"].casefold() != typed.casefold()]
        return found[:app_tuning.value("search_recent")]
