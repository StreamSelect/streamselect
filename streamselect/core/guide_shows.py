"""The guide's programmes read as shows: which channel to watch one on, and when.

The guide lists one programme per channel, so a show on eight channels is eight
rows. Everything the Guide view draws (On Now's rows, the Watchlist cards) wants the
other reading: the show once, its channels ranked. That grouping is here, pure, so
the views only draw it.

A channel a show is watched on is picked the same way everywhere (:func:`ranked`):
the one you made preferred for that show, else the one you last played, else the
best picture, a measured one ahead of a claimed one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Callable, Iterable, Mapping, Optional

from streamselect.core.content_labels import GUIDE_PLACEHOLDER_TITLES
from streamselect.core.quality_vocab import QUALITY_TIER_RANK, QUALITY_TOOLTIPS, quality_display, quality_tier_rank

#: Frame rates worth a chip: the ones that change how motion looks. 24, 25 and 30 are
#: what every channel does, so saying so on every row says nothing.
SMOOTH_FPS = (50, 60)

#: The On Now section for channels no place or language is known for. Listed last.
OTHER = "OTHER"

_MARKS = re.compile(r"[ᴸᶦᵛᵉᴺʷ]+\s*$")
_LIVE_HEAD = re.compile(r"^live\s*:\s*", re.IGNORECASE)


@lru_cache(maxsize=1 << 16)             # a day of the guide is some 40,000 titles, asked often
def show_key(title: str) -> str:
    """What makes two programmes the same show: the title without case, spacing, a
    "Live:" in front or the guide's small live/new marks behind."""
    text = _LIVE_HEAD.sub("", _MARKS.sub("", title or "").strip())
    return " ".join(text.split()).casefold()


def says_nothing(title: str) -> bool:
    """Whether a guide title is a stand-in ("To Be Announced") rather than a show."""
    key = show_key(title).rstrip(".")
    return not key or key in GUIDE_PLACEHOLDER_TITLES


def unsure_text(station: str) -> str:
    """What to say of a channel listed with *station*'s programmes, which may not be its own."""
    return (f"Less sure: these listings are for “{station}”. If they don't match what plays, "
            "right-click the channel and choose Clear EPG link")


@dataclass(frozen=True)
class GuideChannel:
    """A channel as the guide draws it: its stored name, and what is known of its picture."""

    id: str
    title: str
    name: str = ""
    region: str = ""
    claimed: str = ""                     # the quality word in the name
    measured: str = ""                    # the tier playing it measured; "" = never measured
    height: int = 0
    frame_rate: int = 0
    play_count: int = 0
    last_played: Optional[datetime] = None
    listed_as: str = ""                   # the station its listings name, when that may be another

    @property
    def unsure_tip(self) -> str:
        """Why its listings may not be right; "" when nothing says so."""
        return unsure_text(self.listed_as) if self.listed_as else ""

    @property
    def quality(self) -> str:
        """What to show: what was measured, else what the name claims."""
        return self.measured or self.claimed

    @property
    def verified(self) -> bool:
        return bool(self.measured)

    @property
    def fps(self) -> str:
        """"50fps" / "60fps"; "" for the ordinary rates and when never measured."""
        return f"{self.frame_rate}fps" if self.frame_rate in SMOOTH_FPS else ""

    @property
    def quality_tip(self) -> str:
        """What the quality mark means on this channel, for its tooltip."""
        if not self.quality:
            return ""
        if not self.measured:
            means = QUALITY_TOOLTIPS.get(self.claimed)
            return (f"Labelled {quality_display(self.claimed)}; not played yet, so not measured"
                    + (f"\n{means}" if means else ""))
        plays = f"plays at {self.height}p" if self.height else f"plays in {self.measured}"
        if self.fps:
            plays += f", {self.frame_rate} frames a second"
        if mislabelled(self.claimed, self.measured):
            return f"Labelled {quality_display(self.claimed)}, {plays}"
        return plays[0].upper() + plays[1:]


def mislabelled(claimed: str, measured: str) -> int:
    """-1 when a channel plays below the picture its name claims, 1 when above, else 0.
    A word that claims no picture size (HEVC, RAW) cannot be wrong about one."""
    said = QUALITY_TIER_RANK.get((claimed or "").strip().upper())
    seen = QUALITY_TIER_RANK.get((measured or "").strip().upper())
    if said is None or seen is None or said == seen:
        return 0
    return -1 if seen < said else 1


def _rank(channel: GuideChannel, preferred: str) -> tuple:
    played = channel.last_played.timestamp() if channel.last_played else 0.0
    return (channel.id != preferred, bool(channel.listed_as), -played, -quality_tier_rank(channel.quality),
            not channel.verified, -channel.play_count, channel.title.casefold())


def ranked(channels: Iterable[GuideChannel], preferred: str = "") -> tuple[GuideChannel, ...]:
    """*channels* best first; see the module docstring for the order."""
    return tuple(sorted(channels, key=lambda c: _rank(c, preferred)))


def once(programmes: Iterable, within: timedelta) -> list:
    """*programmes* by start time, a listing repeated on one channel counted once.

    Some guides carry a show twice, a few minutes apart, on the same channel. Two
    starts of one show on one channel no more than *within* apart are one airing: the
    first, running until the later of the two ends.
    """
    out: list = []
    last: dict[tuple, int] = {}
    for p in sorted(programmes, key=lambda p: p.start_time):
        key = (p.channel_db_id, show_key(p.title))
        at = last.get(key)
        if at is not None and p.start_time - out[at].start_time <= within:
            if p.stop_time > out[at].stop_time:
                out[at] = _until(out[at], p.stop_time)
            continue
        last[key] = len(out)
        out.append(p)
    return out


def _until(programme, stop: datetime):
    return type(programme)(**{**vars(programme), "stop_time": stop})


@dataclass(frozen=True)
class Airing:
    """One show at one time, on every channel that has it then, best first."""

    title: str
    start: datetime
    stop: datetime
    channels: tuple[GuideChannel, ...]
    #: channel id -> (start, stop) of the show there; copies differ by minutes.
    times: Mapping[str, tuple[datetime, datetime]]
    description: str = ""
    wanted: bool = False                  # something you watch for

    @property
    def best(self) -> GuideChannel:
        return self.channels[0]

    @property
    def others(self) -> int:
        return len(self.channels) - 1

    @property
    def key(self) -> str:
        return show_key(self.title)


def airing_of(programmes: list, channel_of: Callable[[str], GuideChannel], preferred: str = "",
              *, wanted: bool = False) -> Airing:
    """The airing *programmes* make up: one show, on the channels they name."""
    by_channel = {}
    for p in programmes:
        by_channel.setdefault(p.channel_db_id, p)
    channels = ranked((channel_of(cid) for cid in by_channel), preferred)
    first = by_channel[channels[0].id]
    return Airing(first.title, first.start_time, first.stop_time, channels,
                  {cid: (p.start_time, p.stop_time) for cid, p in by_channel.items()},
                  getattr(first, "description", None) or "", wanted)


@dataclass(frozen=True)
class WatchedShow:
    """A show one watchlist item found: on now, or its next times, soonest first."""

    title: str
    on_now: Optional[Airing]
    later: tuple[Airing, ...]

    @property
    def key(self) -> str:
        return show_key(self.title)

    @property
    def first(self) -> Airing:
        return self.on_now or self.later[0]


def watched_shows(programmes: Iterable, now: datetime, within: timedelta,
                  channel_of: Callable[[str], GuideChannel],
                  preferred: Mapping[str, str]) -> list[WatchedShow]:
    """What one watchlist item found, a show at a time: on now first, then soonest."""
    by_show: dict[str, list] = {}
    for p in once((p for p in programmes if p.channel_db_id and p.stop_time > now), within):
        by_show.setdefault(show_key(p.title), []).append(p)
    out = []
    for key, progs in by_show.items():
        mine = preferred.get(key, "")
        live = [p for p in progs if p.start_time <= now]
        starts: dict[datetime, list] = {}
        for p in progs:
            if p.start_time > now:
                starts.setdefault(p.start_time, []).append(p)
        later = tuple(airing_of(starts[s], channel_of, mine) for s in sorted(starts))
        out.append(WatchedShow(progs[0].title, airing_of(live, channel_of, mine) if live else None, later))
    out.sort(key=lambda s: (s.on_now is None, s.first.start, s.title.casefold()))
    return out


@dataclass(frozen=True)
class Country:
    """One On Now section: a region's shows, then the listings that name none, then what
    you hid (only when asked for)."""

    code: str
    shows: tuple[Airing, ...]
    nameless: tuple[Airing, ...]
    hidden: tuple[Airing, ...] = ()

    @property
    def count(self) -> int:
        return len(self.shows) + len(self.nameless) + len(self.hidden)


#: How the guide can order the shows of a group: name -> what a show is ordered by.
SORTS: dict[str, Callable[[Airing], tuple]] = {
    "name": lambda a: (a.key,),
    "ending": lambda a: (a.stop, a.key),
    "started": lambda a: (-a.start.timestamp(), a.key),
    "channel": lambda a: (a.best.title.casefold(), a.key),
    "quality": lambda a: (-quality_tier_rank(a.best.quality), not a.best.verified, a.key),
    "watched": lambda a: (-max(c.play_count for c in a.channels), a.key),
}

#: :func:`by_start`'s group for what is on now; every other is its half hour's isoformat.
ON_NOW = ""
HALF_HOUR = timedelta(minutes=30)
#: Words of a description kept ahead of the one searched for, so it is in view.
_WORDS_BEFORE = 4


def half_hour_of(t: datetime) -> datetime:
    """The half hour *t* falls in."""
    return t.replace(minute=t.minute // 30 * 30, second=0, microsecond=0)


class WholeWords(str):
    """A search that counts only where it stands as words of its own: "news" is in "BBC News",
    not in "10News". It never equals the same letters searched for anywhere."""

    __slots__ = ()

    def __eq__(self, other: object) -> bool:
        return isinstance(other, WholeWords) and str.__eq__(self, other)

    def __ne__(self, other: object) -> bool:
        return not self == other

    __hash__ = str.__hash__


@lru_cache(maxsize=64)
def _finder(words: str) -> re.Pattern[str]:
    sought = re.escape(words.casefold())
    return re.compile(rf"(?<!\w){sought}(?!\w)" if isinstance(words, WholeWords) else sought)


def places(text: str, words: str) -> list[int]:
    """Where *text* says the *words* searched for, in its casefolded letters."""
    return [m.start() for m in _finder(words).finditer(text.casefold())] if words else []


def says(text: str, words: str) -> bool:
    """Whether *text* has the *words* searched for; as words of their own when they are
    :class:`WholeWords`."""
    return _finder(words).search(text.casefold()) is not None


#: How well a search fits a programme: not at all, only its description, part of its title, or all of it.
NO_MATCH, IN_ABOUT, IN_TITLE, EXACT = range(4)
_YEAR_TAIL = re.compile(r"\s*\((?:19|20)\d\d\)$")


def match_of(title: str, about: str, words: str) -> int:
    """How well *words* fit a programme. "Live: Hook" and "Hook (1991)" are both exactly "hook"."""
    if not words:
        return NO_MATCH
    key = show_key(title)
    if show_key(words) in (key, _YEAR_TAIL.sub("", key)):
        return EXACT
    return IN_TITLE if says(title, words) else IN_ABOUT if says(about, words) else NO_MATCH


def said_where(title: str, about: str, words: str) -> str:
    """The part of the description (*about*) a search found; "" when the title says it, or neither does
    (then the channel or its region was meant)."""
    text = " ".join(about.split())
    if not words or says(title, words) or not says(text, words):
        return ""
    start = places(text, words)[0]
    before = text[:start].split(" ")
    cut = len(before) > _WORDS_BEFORE + 1
    return ("…" if cut else "") + " ".join(before[-_WORDS_BEFORE - 1:]) + text[start:]


def by_start(programmes: Iterable, on_now_at: Optional[datetime], channel_of: Callable[[str], GuideChannel],
             preferred: Mapping[str, str], wanted: Callable[[object], bool],
             is_hidden: Callable[[object], bool] = lambda p: False, sort: str = "name", words: str = "") -> list[Country]:
    """*programmes* as one row per show in each half hour, soonest first, in the same
    groups :func:`by_country` makes. What started by *on_now_at* is one group ahead of them.
    Titles that are the *words* searched for lead their group, then those with the words in them."""
    def slot(p) -> str:
        if on_now_at is not None and p.start_time <= on_now_at:
            return ON_NOW
        return half_hour_of(p.start_time).isoformat()
    return sorted(by_country(programmes, slot, channel_of, preferred, wanted, {}, str, is_hidden, sort, words),
                  key=lambda c: c.code)


def by_country(programmes: Iterable, country_of: Callable[[object], str],
               channel_of: Callable[[str], GuideChannel], preferred: Mapping[str, str],
               wanted: Callable[[object], bool], plays: Mapping[str, int],
               name_of: Callable[[str], str],
               is_hidden: Callable[[object], bool] = lambda p: False, sort: str = "name",
               words: str = "") -> list[Country]:
    """On Now: *programmes* as one row per show in each region.

    The regions with the most *plays* come first, then the rest A to Z, :data:`OTHER` last; what
    you watch for leads its region, then the rest by *sort* (:data:`SORTS`). A show hidden on one channel and not on
    another is two rows, one among each.
    """
    found: dict[str, dict[tuple[str, bool], list]] = {}
    for p in programmes:
        if p.channel_db_id:
            found.setdefault(country_of(p), {}).setdefault((show_key(p.title), is_hidden(p)), []).append(p)
    out, order = [], SORTS.get(sort, SORTS["name"])
    for code, shows in found.items():
        rows = {gone: sorted((airing_of(progs, channel_of, preferred.get(key, ""), wanted=any(wanted(p) for p in progs))
                              for (key, hid), progs in shows.items() if hid is gone),
                             key=lambda a: (-match_of(a.title, "", words), not a.wanted, *order(a))) for gone in (False, True)}
        out.append(Country(code, tuple(a for a in rows[False] if not says_nothing(a.title)),
                           tuple(a for a in rows[False] if says_nothing(a.title)), tuple(rows[True])))
    out.sort(key=lambda c: (c.code == OTHER, -plays.get(c.code, 0), (name_of(c.code) or c.code).casefold()))
    return out
