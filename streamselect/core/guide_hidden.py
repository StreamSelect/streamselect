"""What the guide leaves out, and which region a channel is listed under.

Two different things are left out. What you hid (a show, a channel, a region) comes back
with "Show hidden". A placeholder ("Off Air") is no programme at all: it is never listed,
and the words that make one are in Settings.

One rule for every page of the guide: On Now and Browse leave out the same programmes,
and "Show hidden" brings back the same ones. Pure, so the data layer can page past what
is hidden and the view can say why a row is.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Mapping

from streamselect.core.guide_shows import OTHER, show_key
from streamselect.core.region_codes import is_place_code, one_code_per_place
from streamselect.core.watchlist_matching import WatchRule, as_rules, matches_any

#: Why a programme is hidden: you hid the show, its channel or its region.
SHOW, CHANNEL, REGION = "show", "channel", "region"


@dataclass(frozen=True)
class GuideHidden:
    """Your choices, resolved once per read or redraw."""

    shows: frozenset[str] = frozenset()            # show_key
    channels: frozenset[str] = frozenset()         # channel ids
    regions: frozenset[str] = frozenset()          # region codes, or a channel's own prefix
    phrases: tuple[WatchRule, ...] = ()            # whole words: "TBA" is not in "Football"
    mine: Mapping[str, str] = field(default_factory=dict)   # channel id -> the category you gave it
    named: frozenset[str] = frozenset()            # codes you named yourself: places of your own

    @classmethod
    def of(cls, config) -> "GuideHidden":
        return cls(
            frozenset(show_key(t) for t in config.epg_hidden_titles or []),
            frozenset(config.epg_hidden_channels or []),
            # As stored, and as the place it names: hiding "SWE" hides Sweden.
            frozenset(c for raw in config.epg_hidden_prefixes or [] for c in (raw, one_code_per_place(raw))),
            as_rules(config.epg_filler_patterns or []),
            config.epg_category_overrides or {},
            frozenset(getattr(config, "category_name_overrides", None) or {}))

    def region_of(self, channel_id: str, region: str, prefix: str) -> str:
        """The region a channel is listed under: the category you gave it, else its stored
        region or prefix when that names a place or a language, else :data:`OTHER`."""
        mine = self.mine.get(channel_id)
        if mine:
            return mine
        raw = region or prefix
        code = one_code_per_place(raw)
        return code if code and (is_place_code(code) or raw in self.named or code in self.named) else OTHER

    def why(self, title: str, channel_id: str, region: str, prefix: str) -> tuple[str, ...]:
        """Which of your choices hide this programme; () when none does."""
        out = []
        if self.shows and show_key(title) in self.shows:
            out.append(SHOW)
        if channel_id in self.channels:
            out.append(CHANNEL)
        if self.regions and ((self.mine.get(channel_id) or prefix) in self.regions
                             or self.region_of(channel_id, region, prefix) in self.regions):
            out.append(REGION)
        return tuple(out)

    @property
    def chosen(self) -> bool:
        """Whether you hid anything at all."""
        return bool(self.shows or self.channels or self.regions)

    def placeholder(self, title: str) -> bool:
        """Whether *title* says nothing is on ("Off Air") rather than what is."""
        return bool(self.phrases) and matches_any(title or "", self.phrases)

    def placeholders_only(self) -> "GuideHidden":
        """The same without your choices: what is left out while "Show hidden" is on."""
        return replace(self, shows=frozenset(), channels=frozenset(), regions=frozenset())
