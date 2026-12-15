"""The watchlist-matching family: rule-driven EPG queries and the notification scan.

Settled in "Catch, Keep, Record" Q4 *one list, two surfaces* — a watch
rule is stored once and rendered by both the Watch Alerts sidebar and the EPG
Watchlist tab. The methods here are the read side of that rule: they promote raw
patterns to :class:`~streamselect.core.watchlist_matching.WatchRule` objects via
``as_rules``, prefilter in SQL via ``sql_prefilter``, and refine in Python via
``refine`` — the same three calls both surfaces render from. ``get_programs_starting_soon``
joins the family because it feeds ``EpgManager._watchlist_notification_worker``, the
desktop-toast path for the same watch list.

Extracted out of ``core/repositories/epg.py``, which sat at its 1066-line ratchet
ceiling after WL-1 (DEBT-7). Behaviour-preserving move — every method
below is verbatim from ``EpgRepository``.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from loguru import logger
from sqlalchemy import func, or_

from streamselect.core.database import EpgProgramDB, ChannelDB
from streamselect.core.repositories.guide_generation import guide_generation
from streamselect.core.epg_utils import now_utc as _now_utc
from streamselect.core.watchlist_matching import as_rules, refine
from streamselect.data.conditions.watch_rules import sql_prefilter
from streamselect.data.conditions.text import like_ci

#: Prefilter candidates pulled before whole-word refinement. The prefilter is
#: a superset, so the real 20-row limit is applied after matching; this bounds
#: the work between. The call site logs when it is hit — never a silent cut.
_WATCHLIST_PREFETCH = 400

#: How long one text search's answer is reused while the guide is unchanged.
_CANDIDATE_SLACK = timedelta(hours=1)
#: search key -> (guide mark, valid until, [(id, start, stop)]).
_CANDIDATES: dict[tuple, tuple[int, object, list]] = {}


def _scope_programmes(
    query,
    *,
    excluded_provider_ids: set[str] | list[str] | None = None,
    lang_code: str | None = None,
):
    """Apply the channel-side hidden-provider exclusion + language scoping.

    Ledger F33 (the design notes): this join/filter pair was pasted at
    eleven call sites across this file and ``epg.py`` — byte-identical at
    every one. This is the single chokepoint; every site routes through it
    instead of repasting. ``provider_ids`` (the FEED-side ``.in_()`` filter)
    is a separate, deliberately un-merged concern — not every caller applies
    it the same way (:meth:`EpgWatchlistMixin._scope_watchlist_query` layers
    it on top of this).

    Args:
        query: The SQLAlchemy query to scope. Must already select/filter on
            ``EpgProgramDB``.
        excluded_provider_ids: When truthy, joins to ``ChannelDB`` and drops
            programmes whose matched channel belongs to one of these provider
            IDs (hidden-provider channel-side scoping).
        lang_code: When truthy, restricts to channels whose ``channel_epg_id``
            ends ``.<lang_code>``.

    Returns:
        The query with both filters applied (whichever are truthy).
    """
    if excluded_provider_ids:
        query = (
            query
            .join(ChannelDB, EpgProgramDB.channel_db_id == ChannelDB.id)
            .filter(ChannelDB.provider_id.notin_(excluded_provider_ids))
        )
    if lang_code:
        query = query.filter(like_ci(EpgProgramDB.channel_epg_id, f"%.{lang_code}", escaped=False))
    return query


def _live(rules, rows, now) -> dict:
    """Per rule, its matches on air at *now* (rows already end after *now*)."""
    on_air = [p for p in rows if p.start_time <= now]
    return {r.key: refine(on_air, r) for r in rules}


def _upcoming(rules, rows, now, hours: int) -> dict:
    """Per rule, its first 20 matches starting in the next *hours*."""
    until = now + timedelta(hours=hours)
    soon = [p for p in rows if now <= p.start_time <= until]
    return {r.key: refine(soon, r, limit=20) for r in rules}


def _counts(rules, rows, now, hours: int, capped: bool) -> dict:
    """Per rule ``(matched, suppressed, capped, description_gain)`` over the next *hours*."""
    until = now + timedelta(hours=hours)
    ahead = [p for p in rows if now <= p.start_time <= until]
    out = {}
    for rule in rules:
        matched = len(refine(ahead, rule))
        without = len(refine(ahead, replace(rule, exclude=())))
        gain = 0 if rule.search_description else max(
            0, len(refine(ahead, replace(rule, search_description=True))) - matched)
        out[rule.key] = (matched, max(0, without - matched), capped, gain)
    return out


class EpgWatchlistMixin:
    """Watch-rule-driven programme queries, mixed into :class:`EpgRepository`.

    Expects ``self.session`` (a SQLAlchemy ``Session``), provided by the host class.
    """

    def _scope_watchlist_query(
        self,
        query,
        provider_ids: list[str] | None,
        lang_code: str,
        excluded_channel_provider_ids: set[str] | list[str] | None,
    ):
        """Apply the feed / hidden-source / language filters to a programme query.

        Layers the FEED-side ``provider_ids`` filter on top of the shared
        :func:`_scope_programmes` chokepoint (exclusion join + lang_code).
        """
        if provider_ids:
            query = query.filter(EpgProgramDB.provider_id.in_(provider_ids))
        return _scope_programmes(
            query,
            excluded_provider_ids=excluded_channel_provider_ids,
            lang_code=lang_code,
        )

    def _watch_candidates(self, rules, until, provider_ids, lang_code,
                          excluded_channel_provider_ids, *, descriptions: bool = False):
        """``(rows, capped)``: every programme any of *rules* could match, ONE query.

        Rows on now or starting by *until*, oldest start first. One scan of the
        guide for all rules: per rule it was one scan each, four per rule on the
        Watchlist tab (2.2 s for six rules on a 262k-programme guide). The
        prefilter is a superset, so :func:`refine` decides per rule afterwards.
        *descriptions* widens every rule to its description too, for the
        "Description would find N more" count. The cap is a ceiling on the
        work, never a silent cut: the caller is told and logs it.
        """
        if not rules:
            return [], False
        now = _now_utc()
        cap = _WATCHLIST_PREFETCH * len(rules)
        key = (tuple(rules), descriptions, round((until - now).total_seconds() / 60),
               tuple(sorted(provider_ids or ())), lang_code or "",
               tuple(sorted(excluded_channel_provider_ids or ())))
        # What the remembered answer is checked against: the store's change
        # counter (catches relinks) plus the table's size and latest start (any
        # insert or delete, whatever wrote it), and which database this is.
        mark = (str(self.session.get_bind().url), guide_generation(),
                tuple(self.session.query(func.count(EpgProgramDB.id),
                                         func.max(EpgProgramDB.start_time)).one()))
        hit = _CANDIDATES.get(key)
        if hit is not None and hit[0] == mark and now < hit[1]:
            # The text search ran already and the guide has not changed since:
            # the answer is the remembered rows still inside the window, read
            # back by id. 0.5-3.3 s per search, several a minute (owner's log,
            # 2026-12-15) -> a primary-key read.
            ids = [i for i, start, stop in hit[2] if stop > now and start <= until]
            if not ids:
                return [], False
            rows = (self.session.query(EpgProgramDB).filter(EpgProgramDB.id.in_(ids))
                    .order_by(EpgProgramDB.start_time).all())
            return rows, False
        # Searched a slack beyond *until*, so the same answer stays exact for
        # every later call within the slack: a programme that enters the window
        # in that time is already in it.
        rows = self._search_candidates(rules, now, until + _CANDIDATE_SLACK, provider_ids,
                                       lang_code, excluded_channel_provider_ids,
                                       descriptions, cap)
        if len(rows) < cap:
            _CANDIDATES[key] = (mark, now + _CANDIDATE_SLACK,
                                [(r.id, r.start_time, r.stop_time) for r in rows])
            rows = [r for r in rows if r.start_time <= until]
            return rows, False
        # The widened search hit the ceiling: answer exactly as asked, uncached.
        rows = self._search_candidates(rules, now, until, provider_ids, lang_code,
                                       excluded_channel_provider_ids, descriptions, cap)
        if len(rows) == cap:
            logger.debug("watchlist: prefetch cap hit ({} rows for {} rules)", cap, len(rules))
        return rows, len(rows) == cap

    def _search_candidates(self, rules, now, until, provider_ids, lang_code,
                           excluded_channel_provider_ids, descriptions, cap):
        """The text search itself: programmes on at *now* or starting by *until*."""
        widened = [replace(r, search_description=True) for r in rules] if descriptions else rules
        query = self.session.query(EpgProgramDB).filter(
            or_(*(sql_prefilter(r, EpgProgramDB.title, EpgProgramDB.description)
                  for r in widened)),
            EpgProgramDB.stop_time > now,
            EpgProgramDB.start_time <= until,
            EpgProgramDB.channel_db_id.isnot(None),
        )
        query = self._scope_watchlist_query(
            query, provider_ids, lang_code, excluded_channel_provider_ids)
        return query.order_by(EpgProgramDB.start_time).limit(cap).all()

    def watchlist_snapshot(
        self,
        patterns,
        upcoming_hours: int = 48,
        count_hours: int = 168,
        provider_ids: list[str] | None = None,
        lang_code: str = "",
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> "tuple[dict, dict, dict]":
        """``(upcoming, live, counts)`` for the Watchlist tab from one query.

        The same answers as :meth:`get_upcoming_for_watchlist`,
        :meth:`get_live_for_watchlist` and :meth:`count_for_watchlist`, which
        each read the guide again.
        """
        rules = as_rules(patterns)
        now = _now_utc()
        rows, capped = self._watch_candidates(
            rules, now + timedelta(hours=max(upcoming_hours, count_hours)),
            provider_ids, lang_code, excluded_channel_provider_ids, descriptions=True)
        return (_upcoming(rules, rows, now, upcoming_hours), _live(rules, rows, now),
                _counts(rules, rows, now, count_hours, capped))

    def get_upcoming_for_watchlist(
        self,
        patterns: list[str],
        hours_ahead: int = 48,
        provider_ids: list[str] | None = None,
        lang_code: str = "",
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> dict[str, list[EpgProgramDB]]:
        """Per rule, its next 20 programmes starting within *hours_ahead*, by start time.

        ``excluded_channel_provider_ids`` excludes programmes whose matched
        channel belongs to one of those sources.
        """
        rules = as_rules(patterns)
        now = _now_utc()
        rows, _capped = self._watch_candidates(
            rules, now + timedelta(hours=hours_ahead), provider_ids, lang_code,
            excluded_channel_provider_ids)
        return _upcoming(rules, rows, now, hours_ahead)

    def count_for_watchlist(
        self,
        patterns,
        hours_ahead: int = 168,
        provider_ids: list[str] | None = None,
        lang_code: str = "",
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> "dict[str, tuple[int, int, bool, int]]":
        """Per rule: ``(matched, suppressed, capped, description_gain)``.

        Feeds the rule row's summary line — the control that makes an exclude
        list trustworthy. ``suppressed`` re-runs the SAME rule with its excludes
        dropped, ``description_gain`` with ``search_description`` forced on (0
        once it already is), so neither can disagree with the matcher; ``capped``
        means the prefilter ceiling hit and the numbers are floors — say so.
        """
        rules = as_rules(patterns)
        now = _now_utc()
        rows, capped = self._watch_candidates(
            rules, now + timedelta(hours=hours_ahead), provider_ids, lang_code,
            excluded_channel_provider_ids, descriptions=True)
        return _counts(rules, rows, now, hours_ahead, capped)

    def get_live_for_watchlist(
        self,
        patterns: list[str],
        provider_ids: list[str] | None = None,
        lang_code: str = "",
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> dict[str, list[EpgProgramDB]]:
        """Programmes matching watchlist patterns that are airing RIGHT NOW (no limit)."""
        rules = as_rules(patterns)
        now = _now_utc()
        rows, _capped = self._watch_candidates(
            rules, now, provider_ids, lang_code, excluded_channel_provider_ids)
        return _live(rules, rows, now)

    def get_programs_starting_soon(
        self,
        within_minutes: int,
        provider_ids: list[str],
        excluded_channel_provider_ids: set[str] | list[str] | None = None,
    ) -> list[EpgProgramDB]:
        """Programmes starting within the next N minutes (for notifications).

        TWO independent scoping axes, and this is the function that only had
        one. ``provider_ids`` scopes the FEED — whose XMLTV supplied the
        programme. ``excluded_channel_provider_ids`` scopes the CHANNEL the
        programme was matched to, which can belong to a different provider
        entirely: ``epg_matching.build_match_map`` keeps a separate
        ``cross_provider`` candidate dict on purpose, so cross-provider matching
        is a working feature rather than an edge case.

        Without the second axis a programme from an ACTIVE feed, matched to a
        channel on a DISABLED source, passes the filter and fires a desktop
        toast for something the user cannot watch. On a large library that
        was 418 rows across 6 channels, 18 of them still in the future.

        ``has_future_programmes`` below already had this parameter and its
        docstring already called itself this function's sibling "with the same
        matched-channel and scoping rules" — a symmetry that did not exist until
        now. an earlier change fixed the feed axis at three call sites and left the channel
        axis to whoever rediscovered it; the sidebar did, the notification path
        did not.

        Args:
            within_minutes: How far ahead to look.
            provider_ids: Feed-provider IDs whose XMLTV supplies the programmes.
            excluded_channel_provider_ids: Channel-side scoping — drop
                programmes whose matched ChannelDB row belongs to a hidden
                provider.

        Returns:
            The in-scope programmes starting inside the window.
        """
        now = _now_utc()
        cutoff = now + timedelta(minutes=within_minutes)
        query = self.session.query(EpgProgramDB).filter(
            EpgProgramDB.provider_id.in_(provider_ids),
            EpgProgramDB.start_time > now,
            EpgProgramDB.start_time <= cutoff,
            EpgProgramDB.channel_db_id.isnot(None),
        )
        query = _scope_programmes(
            query, excluded_provider_ids=excluded_channel_provider_ids
        )
        return query.all()
