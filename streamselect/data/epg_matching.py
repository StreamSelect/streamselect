"""Matching an XMLTV feed's channels to the channels in the library.

Extracted from ``EpgManager``: a distinct, independently testable
concern, and the manager was 269 lines past the project's file-size rule before
the shutdown fix needed room. ``EpgManager._build_match_map`` stays as a thin
delegate — a good deal of the suite drives it by that name, and it remains the
one place the manager reaches matching from.

Takes ``config`` explicitly rather than a manager: the two blocklist reads were
the method's only tie to ``self``.
"""

from __future__ import annotations
from streamselect.data.conditions.user_state import not_hidden

import re
from typing import NamedTuple

from loguru import logger

from streamselect.core.epg_channel_classify import REGION_TLD_COMPATIBILITY, epg_tld_compatible
from streamselect.core.channel_name_utils import parse_channel_name
from streamselect.core.database import ChannelDB
from streamselect.core.quality_vocab import QUALITY_TOKENS
from streamselect.core.region_codes import is_country_code, one_code_per_place
from streamselect.core.repositories import RepositoryFactory
from streamselect.core.xmltv_parser import normalize_channel_name


# The trailing dot-suffix some feeds use as a language/region TLD idiom on an
# epg_id ("UandEden.uk" -> "uk"); only a 2-3 letter alpha suffix counts — anything
# else is not a TLD and the region gate abstains (epg_channel_classify.epg_tld_compatible).
_EPG_ID_TLD_RE = re.compile(r"\.([A-Za-z]{2,3})$")


def _epg_id_tld(epg_id: str) -> str | None:
    """Extract the lowercase TLD suffix from an XMLTV epg_id, or None if absent."""
    if not epg_id:
        return None
    m = _EPG_ID_TLD_RE.search(epg_id)
    return m.group(1).lower() if m else None


#: (channel id, detected_prefix, detected_region) of a channel with the feed's name.
_Candidate = tuple[str, "str | None", "str | None"]

_WRONG_COUNTRY, _NOT_KNOWN, _SAME_LANGUAGE, _FEED_ID_COUNTRY, _FEED_NAME_COUNTRY = range(-1, 4)
#: The "is" of a feed id is Iceland; as a prefix the same letters are read as Israel.
_NOT_AS_PREFIX = frozenset({"is"})


def _country(code: str | None) -> str | None:
    """The one code of the country *code* names ("DNK" and "DEN" are "DK"); None when it
    names a language, a package or nothing known."""
    return one_code_per_place(code) if code and is_country_code(code) else None


def _fit(candidate: _Candidate, named: str | None, tld: str | None) -> int:
    """How well a same-named channel fits a feed channel whose name says it is from the
    country *named* and whose id ends in *tld*."""
    codes = candidate[1:]
    if not epg_tld_compatible(codes, tld):
        return _WRONG_COUNTRY
    of_feed = [c for c in (named, _country(tld) if tld not in _NOT_AS_PREFIX else None) if c]
    of_channel = {c for c in map(_country, codes) if c}
    if not of_feed or not of_channel:
        return _NOT_KNOWN
    if named in of_channel:
        return _FEED_NAME_COUNTRY
    if of_channel & set(of_feed):
        return _FEED_ID_COUNTRY
    mapped = any((c or "").strip().upper() in REGION_TLD_COMPATIBILITY for c in codes)
    return _SAME_LANGUAGE if mapped and any(epg_tld_compatible(codes, c.lower()) for c in of_feed) else _WRONG_COUNTRY


def _best_fit(candidates: list[_Candidate], xch) -> str | None:
    """The channel that fits best, the last listed among equals; None when each is from
    another country."""
    if not candidates:
        return None
    named, tld = _country(parse_channel_name(xch.display_name).region), _epg_id_tld(xch.epg_id)
    fit, _place, cid = max((_fit(c, named, tld), i, c[0]) for i, c in enumerate(candidates))
    return None if fit == _WRONG_COUNTRY else cid


class GuideLinks(NamedTuple):
    """Where a feed's guide goes: the channel each feed channel is listed for, and the
    other copies of it, ``{feed id: {channel id: unsure}}``."""

    main: dict[str, str]
    copies: dict[str, dict[str, bool]]

    def of(self, epg_id: str) -> dict[str, bool]:
        """Every channel to list *epg_id* on, the main one first: ``{channel id: unsure}``."""
        main = self.main.get(epg_id)
        return {main: False, **self.copies.get(epg_id, {})} if main else {}


def _spelled(name: str) -> str:
    """*name* as copies of one channel share it: "24 KITCHEN HD" and "24Kitchen" are one
    spelling, "ITV" and "ITV +1" two."""
    words = normalize_channel_name(name).replace("&", " and ").split()
    while len(words) > 1 and words[-1].strip("+").upper() in QUALITY_TOKENS:   # "PL-VIP| TVP 2 RAW"
        words.pop()
    return re.sub(r"[^\w+]|_", "", "".join(words))


def _same_station(xch, carrying: list[tuple]) -> tuple[str, dict[str, bool]]:
    """``(main channel, {other channel: unsure})`` among the channels of one source
    *carrying* this feed channel's id, as ``(id, name, prefix, region)``.

    The station is the one the id spells ("StarUtsav.in"), else the channel listed first. The
    feed's display name does not decide: a source often fills it in from any channel with
    the id. A channel with the station's name, and not from another country, is a copy; any
    other is unsure.
    """
    if len(carrying) == 1:
        return carrying[0][0], {}
    names = {cid: _spelled(name) for cid, name, *_ in carrying}
    station = _spelled(_EPG_ID_TLD_RE.sub("", xch.epg_id))
    if station not in names.values():
        station = names[carrying[0][0]]
    named, tld = _country(parse_channel_name(xch.display_name).region), _epg_id_tld(xch.epg_id)
    unsure = {cid: not station or names[cid] != station or _fit((cid, prefix, region), named, tld) == _WRONG_COUNTRY
              for cid, _name, prefix, region in carrying}
    main = min(unsure, key=unsure.get)              # the first that is sure, else the first
    return main, {cid: doubt for cid, doubt in unsure.items() if cid != main}


def build_match_map(session, xmltv_channels, provider_id: str, config) -> dict[str, str]:
    """:func:`guide_links`' main channels alone: feed channel id -> channel id."""
    return guide_links(session, xmltv_channels, provider_id, config).main


def guide_links(session, xmltv_channels, provider_id: str, config) -> GuideLinks:
    """Which channels each feed channel's programmes belong to.

    Resolution order (first match wins):
    1. Exact ``epg_channel_id`` match — highest confidence; the feed's own
       source wins over another source carrying the same id. Its other channels with
       the id are copies (:func:`_same_station`), the unsure ones only with
       ``config.epg_unsure_guides``.
    2. Same-provider fuzzy name match — normalized channel name from the feed's
       own provider wins over any cross-source match.
    3. Cross-provider fuzzy name match — fills gaps when the feed's own provider
       has no matching channel (e.g. a bare XMLTV feed covering multiple sources).

    Channels belonging to hidden (inactive or expired) providers are excluded from
    every tier, so guide data never attaches to a disabled/expired source.

    Two persistent config-driven guards, both consulted here so they can never
    be bypassed by ``relink_all()`` (which re-runs this on every EPG view
    activation) or by a provider re-ingestion rewriting ``ChannelDB.epg_channel_id``:

    * ``config.epg_link_blocklist`` — channel_db_ids the user manually cleared
      ("Clear EPG link"). Excluded from ALL tiers (1/2/3).
    * ``config.epg_fuzzy_prefix_blocklist`` — ``detected_prefix`` values (e.g.
      "24/7") that denote show-loop/rotation feeds, not real broadcasts.
      Excluded from tiers 2/3 only; tier-1 exact ids still apply.

    In tiers 2/3 the country decides between channels of one name (:func:`_fit`): the
    country the feed's name or id gives, then one that shares its language, then a channel
    whose country is not known. One from another country is never matched.
    """
    repos = RepositoryFactory(session)
    hidden_ids: set[str] = set(repos.providers.get_hidden_provider_ids())
    blocked_ids: set[str] = set(config.epg_link_blocklist or [])
    fuzzy_prefix_blocklist: set[str] = {
        p.strip().upper() for p in (config.epg_fuzzy_prefix_blocklist or []) if p
    }

    # ── Tier 1: exact epg_channel_id match ──────────────────────────────
    # Select only the scalar columns needed — avoids loading raw_data
    # (potentially large JSON) for every channel in a 1M+ library.
    #
    # The feed's own source wins over another source carrying the same id,
    # and a hidden (disabled/expired) source never gets the link — the same
    # two rules tiers 2/3 already apply. Before, the last row SQLite returned
    # won: on a large library one source's feed linked 55 ids to an
    # expired source instead of its own channels (ledger F63).
    db_channels_with_id = session.query(
        ChannelDB.id, ChannelDB.epg_channel_id, ChannelDB.provider_id,
        ChannelDB.name, ChannelDB.detected_prefix, ChannelDB.detected_region,
    ).filter(
        ChannelDB.epg_channel_id.isnot(None),
        not_hidden(ChannelDB),
    ).all()
    exact: dict[str, str] = {}
    carrying: dict[str, list[tuple]] = {}           # the feed's own source, by guide id
    for cid, epg_id, prov_id, *said in db_channels_with_id:
        if not epg_id or cid in blocked_ids or prov_id in hidden_ids:
            continue
        if prov_id == provider_id:
            carrying.setdefault(epg_id, []).append((cid, *said))
        else:
            exact.setdefault(epg_id, cid)
    copies: dict[str, dict[str, bool]] = {}
    for xch in xmltv_channels:
        if xch.epg_id in carrying:
            exact[xch.epg_id], others_of = _same_station(xch, carrying[xch.epg_id])
            copies[xch.epg_id] = {c: doubt for c, doubt in others_of.items()
                                  if config.epg_unsure_guides or not doubt}

    # ── Tiers 2 & 3: same-named channels, excluding hidden sources ──────
    # A name like "Animal Planet" is carried once per country, so every one of them is a
    # candidate and the best fit is picked below. Only names the feed asks for are held.
    by_name = {xch.epg_id: normalize_channel_name(xch.display_name)
               for xch in xmltv_channels if xch.epg_id not in exact}
    asked = set(by_name.values()) - {""}      # placeholders ('HD', blanks) would all share ""
    own: dict[str, list[_Candidate]] = {}
    others: dict[str, list[_Candidate]] = {}
    # yield_per streams results in fixed-size buffers to avoid materialising
    # the full channel table (240k–1M rows) into memory at once.
    all_live = session.query(
        ChannelDB.id, ChannelDB.name, ChannelDB.provider_id,
        ChannelDB.detected_prefix, ChannelDB.detected_region,
    ).filter(
        ChannelDB.media_type == "live",
        not_hidden(ChannelDB),
    ).yield_per(10000)
    for cid, name, prov_id, prefix, region in all_live:
        if prov_id in hidden_ids:
            continue  # never attach guide data to a disabled/expired source
        if cid in blocked_ids:
            continue  # manually cleared — never re-enter fuzzy matching
        if prefix and prefix.strip().upper() in fuzzy_prefix_blocklist:
            continue  # show-loop/rotation feed — fuzzy name matching is unreliable
        norm = normalize_channel_name(name)
        if norm in asked:
            pool = own if prov_id == provider_id else others
            pool.setdefault(norm, []).append((cid, prefix, region))

    result: dict[str, str] = {}
    for xch in xmltv_channels:
        if xch.epg_id in exact:
            # Tier 1 — exact epg_channel_id (never region-gated)
            result[xch.epg_id] = exact[xch.epg_id]
            continue
        norm = by_name[xch.epg_id]
        named = own.get(norm, []) + others.get(norm, [])
        if not named:
            continue
        # Tier 2, the feed's own source, before tier 3, any other.
        cid = _best_fit(own.get(norm, []), xch) or _best_fit(others.get(norm, []), xch)
        if cid:
            result[xch.epg_id] = cid
        else:
            logger.debug(
                f"EPG region gate: rejected {len(named)} fuzzy match(es) for "
                f"{xch.display_name!r} (epg_id={xch.epg_id!r}): from other countries"
            )

    matched = len(result)
    logger.info(
        f"EPG channel matching: {matched}/{len(xmltv_channels)} XMLTV channels "
        f"matched to playable streams, {sum(map(len, copies.values()))} more copies (provider={provider_id})"
    )
    return GuideLinks(result, {epg_id: found for epg_id, found in copies.items() if found})

# ------------------------------------------------------------------
# Relink — DB-only re-match (no network fetch)
# ------------------------------------------------------------------

