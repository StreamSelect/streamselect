"""What you hid from the guide, and which region a channel is listed under.

One rule for every page of the guide: On Now and Browse leave out the same programmes,
and "Show hidden" brings back the same ones. Pure, so the data layer can page past what
is hidden and the view can say why a row is.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from streamselect.core.guide_shows import OTHER, show_key
from streamselect.core.region_codes import is_place_code, one_code_per_place
from streamselect.core.watchlist_matching import WatchRule, as_rules, matches_any

#: Why a programme is hidden: you hid the show, its channel or its region, or its title
#: has one of the phrases that mean nothing is on ("Off Air").
SHOW, CHANNEL, REGION, PHRASE = "show", "channel", "region", "phrase"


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
        """Every reason this programme is hidden; () when it is not."""
        out = []
        if self.shows and show_key(title) in self.shows:
            out.append(SHOW)
        if channel_id in self.channels:
            out.append(CHANNEL)
        if self.regions and ((self.mine.get(channel_id) or prefix) in self.regions
                             or self.region_of(channel_id, region, prefix) in self.regions):
            out.append(REGION)
        if self.phrases and matches_any(title or "", self.phrases):
            out.append(PHRASE)
        return tuple(out)
