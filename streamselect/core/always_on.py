"""Channels that play one show, actor or theme all day: which they are, and how they read.

They have no programme times, so the guide lists them by what they play ("Always On"). A
source says so with "24/7" in the channel's name or in its collection's; that label, the
quality marks and a source's own "VIP" are left off, since the tab says it. Pure: the
rows come from ``data/guide_pages.always_on_page``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable

from streamselect.core.guide_shows import GuideChannel, says
from streamselect.core.region_codes import REGION_FULL_NAMES

#: The orders the list and its groups can have.
WATCHED, RECENT, NAME, SIZE, NOT_GROUPED = "watched", "recent", "name", "size", "none"
#: The one group of a list that is not grouped.
EVERY = "*"

_LABEL = re.compile(r"(?<!\d)24\s*[/x-]\s*7(?!\d)", re.IGNORECASE)
_LED_BY_LABEL = re.compile(r"^\W*247\s+(?=\D)")          # "247 SHIRLEY TEMPLE"
_MARKS = re.compile(r"\b(?:VIP|RAW|4K|8K|UHD|FHD|HD|HEVC|\d{4}P|\d{2}\s?FPS)\b", re.IGNORECASE)
#: A sports collection: a network that never stops ("UFC 24/7") is a sports channel, not a loop.
_SPORTS = re.compile(r"\b(?:SPORTS?|PPV|UFC)\b", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
#: Written in capitals although they are not a word without a vowel.
_INITIALS = frozenset({"TV", "NY", "FBI", "CSI", "NCIS", "UK", "US", "USA", "UFO", "II", "III", "IV", "VI", "VII", "VIII", "IX"})
#: ... and words without one that are no initials.
_WORDS = frozenset({"MR", "MRS", "MS", "DR", "ST", "VS", "JR", "SR", "BRB", "SHH", "PST", "RD", "ND", "TH"})


@dataclass(frozen=True)
class Loop:
    """One title and the channels that play it all day, the best one first."""

    title: str
    channels: tuple[GuideChannel, ...]

    @property
    def key(self) -> str:
        return self.title.casefold()

    @property
    def best(self) -> GuideChannel:
        return self.channels[0]

    @property
    def plays(self) -> int:
        return sum(c.play_count for c in self.channels)

    @property
    def last_played(self) -> float:
        """When one of them was last played, as a number to sort by; 0 = never."""
        return max((c.last_played.timestamp() for c in self.channels if c.last_played), default=0.0)


@dataclass(frozen=True)
class LoopGroup:
    code: str
    name: str
    loops: tuple[Loop, ...]

    @property
    def plays(self) -> int:
        return sum(loop.plays for loop in self.loops)

    @property
    def last_played(self) -> float:
        return max((loop.last_played for loop in self.loops), default=0.0)


def is_always_on(name: str, collection: str) -> bool:
    if _LABEL.search(collection or ""):
        return True
    return bool(_LABEL.search(name or "")) and not _SPORTS.search(collection or "")


def _cased(text: str) -> str:
    """Text a source wrote in capitals as it would normally read; other text as it is."""
    if text != text.upper():
        return text

    def one(match: re.Match) -> str:
        word = match.group()
        no_vowel = word.isascii() and word.isalpha() and 1 < len(word) <= 4 and not set(word) & set("AEIOUY")
        if word in _INITIALS or (no_vowel and word not in _WORDS):
            return word
        return word[:1] + word[1:].lower() if word[:1].isalpha() else word.lower()
    return _WORD.sub(one, text)


def loop_title(title: str) -> str:
    """What the channel plays: "24/7 STAR TREK LOWER DECKS" is "Star Trek Lower Decks"."""
    bare = " ".join(_LED_BY_LABEL.sub("", _LABEL.sub(" ", title or "")).split()).strip(" -|:.")
    return _cased(bare or (title or "").strip())


def group_name(collection: str) -> str:
    """The collection as a group's name: "24/7 COMEDY VIP" is "Comedy". A collection that
    only says "24/7" is named for its region ("EXYU| 24/7")."""
    head, bar, rest = (collection or "").strip().lstrip("|").rpartition("|")
    text = rest if bar else collection or ""
    # Raised letters are quality marks ("ᴿᴬᵂ ⁶⁰ᶠᵖˢ"): folded, _MARKS knows them.
    text = _MARKS.sub(" ", _LABEL.sub(" ", unicodedata.normalize("NFKC", text)))
    halves = dict.fromkeys(p.strip().casefold() for p in text.split("/") if p.strip())
    text = " & ".join(halves)
    text = " ".join(re.sub(r"[^\w&+'’ -]", " ", text).split()).strip(" -&").upper()
    if text:
        return _cased(text)
    code = head.strip().upper()
    return REGION_FULL_NAMES.get(code, code) or "Other"


def by_group(rows: Iterable[tuple[str, GuideChannel]]) -> list[LoopGroup]:
    """``(collection, channel)`` rows as groups; the same title in a group is one line."""
    groups: dict[str, dict[str, list[GuideChannel]]] = {}
    names: dict[str, str] = {}
    for collection, channel in rows:
        name = group_name(collection)
        code = name.casefold()
        names.setdefault(code, name)
        groups.setdefault(code, {}).setdefault(loop_title(channel.title or channel.name).casefold(), []).append(channel)

    def loop(channels: list[GuideChannel]) -> Loop:
        channels.sort(key=lambda c: (-c.play_count, not c.verified, c.name.casefold()))
        return Loop(loop_title(channels[0].title or channels[0].name), tuple(channels))
    return [LoopGroup(code, names[code], tuple(map(loop, found.values()))) for code, found in groups.items()]


def _sort_key(order: str):
    if order == WATCHED:
        return lambda x: (-x.plays, -x.last_played)
    return (lambda x: (-x.last_played,)) if order == RECENT else (lambda x: ())


def arrange(groups: Iterable[LoopGroup], *, order: str, groups_order: str, words: str = "",
            hidden: frozenset[str] = frozenset(), only: str = "") -> list[LoopGroup]:
    """What to list. *words* narrows to titles and channel names that say them; a group
    whose own name does is listed whole. *hidden* and *only* are group codes; *only*
    counts where nothing is grouped, and there the groups come as one, :data:`EVERY`."""
    key = _sort_key(order)

    def sort(loops) -> tuple[Loop, ...]:
        return tuple(sorted(loops, key=lambda x: (*key(x), x.key)))
    out = []
    for group in groups:
        if group.code in hidden:
            continue
        loops = group.loops
        if words and not says(group.name, words):
            loops = tuple(x for x in loops if says(x.title, words) or any(says(c.name, words) for c in x.channels))
        if loops:
            out.append(LoopGroup(group.code, group.name, sort(loops)))
    if groups_order == NOT_GROUPED:
        merged: dict[str, dict[str, GuideChannel]] = {}
        for group in out:
            if only in ("", group.code):
                for x in group.loops:
                    merged.setdefault(x.key, {}).update({c.id: c for c in x.channels})
        titles = {x.key: x.title for g in out for x in g.loops}
        loops = sort(Loop(titles[k], tuple(cs.values())) for k, cs in merged.items())
        return [LoopGroup(EVERY, "Always on", loops)] if loops else []
    if groups_order == NAME:
        return sorted(out, key=lambda g: g.name.casefold())
    lead = (lambda g: -g.plays) if groups_order == WATCHED else (lambda g: 0)
    return sorted(out, key=lambda g: (lead(g), -len(g.loops), g.name.casefold()))
