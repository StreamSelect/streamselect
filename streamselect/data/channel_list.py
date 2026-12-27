"""The channel list's own query: page 1 with what each filter layer hides, and
each later page (moved out of ``gui/main_window_channels.py``,
docs/DB_LAYER_EVALUATION.md slice 5).

Called by :class:`streamselect.data.areas.channel_list.ChannelListArea` inside
its read session, and directly by the tests that drive the query on a real
database. Returns DTOs only; no ORM row leaves.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from streamselect.core.filter_utils import is_channel_excluded
from streamselect.core.repositories.channel_list_rows import rows_to_dtos
from streamselect.core.repositories.list_order import ListOrder


def _load_downloaded(repos, params: dict, force_adult_ids, page_size):
    """The ``downloaded_only`` branch of :func:`query_channels`'s page-1 fetch.

    No ``media_types``/``tag_includes`` (filter-panel facets don't apply,
    same omission as ``get_hidden_channels``); no
    ``excluded_provider_ids``/``excluded_keywords`` (``get_all``'s
    ``downloaded_only`` forces those empty at the engine regardless of what
    is passed here). ``adult_mode`` stays as configured — unlike
    ``hidden_only``, this scope does not bypass the adult gate.
    """
    return repos.channels.get_all(
        downloaded_only=True,
        provider_id=params['provider_id'],
        search_query=params.get('search_query'),
        adult_mode=params['adult_mode'],
        force_adult_provider_ids=force_adult_ids or None,
        limit=page_size,
    )


def _apply_python_exclusions(channels: list, excluded_prefixes: set, excluded_user_cats: set,
                             excluded_channel_ids: set | None = None, keep_ids=None) -> list:
    """Drop channels hidden by the Python-side Global Exclusions.

    The batch Python twin of the canonical Global-Exclusion predicate — routes
    each candidate row through :func:`~streamselect.core.filter_utils.is_channel_excluded`
    (the single source of truth for "language wins over region"; see its
    docstring). Used by both ``_query_channels`` and its pagination sibling, and
    by the ``hidden_by_search`` recount so the diff compares like with like. Ids in
    ``keep_ids`` pass the prefix rule anyway (measured audio contradicts the prefix).
    A channel is also excluded when its user category is in ``excluded_user_cats``,
    or when its id is in ``excluded_channel_ids`` (the content-provenance layer —
    channels carrying a globally-excluded ``content_type`` tag, pre-resolved via
    ``TagRepository.channel_ids_for_content_types`` because the fetched rows carry
    no tags; the Python-side twin of
    ``filter_utils.tag_content_type_exclusion_criterion``).

    Args:
        channels: The candidate ChannelDB rows.
        excluded_prefixes: Prefix/region codes the user has globally excluded
            (build via ``filter_utils.global_exclusion_set``).
        excluded_user_cats: User categories the user has globally excluded.
        excluded_channel_ids: Channel ids carrying a globally-excluded
            ``content_type`` tag (resolved off-thread; ``None``/empty → no
            content-type layer).

    Returns:
        The surviving channels (a new list; the input is not mutated).
    """
    if excluded_prefixes:
        channels = [
            c for c in channels if (keep_ids and c.id in keep_ids)
            or not is_channel_excluded(c.detected_prefix, c.detected_region, excluded_prefixes)]
    if excluded_user_cats:
        channels = [c for c in channels if c.user_category not in excluded_user_cats]
    if excluded_channel_ids:
        channels = [c for c in channels if c.id not in excluded_channel_ids]
    return channels


def _resolve_exclusions(repos, params: dict) -> tuple[tuple, dict]:
    """``(sets, rank)``: the ``_apply_python_exclusions`` argument tuple
    (prefixes, user categories, content-type ids, heard-keep ids), and the
    ``get_all`` kwargs that let ``collapse_variants`` elect a copy that pass
    keeps — heard-keep included (ledger D69). Page 1 and page N share it."""
    prefixes = params.get('excluded_prefixes', set())
    user_cats = params.get('excluded_user_categories', set())
    ct_slugs = params.get('excluded_tag_content_types') or set()
    ct_ids = repos.tags.channel_ids_for_content_types(ct_slugs) if ct_slugs else set()
    heard_keep = repos.stream_info.prefix_exempt_ids(prefixes)
    rank = {'excluded_prefixes': prefixes or None, 'excluded_user_categories': user_cats or None,
            'excluded_channel_ids': ct_ids or None, 'exclusion_exempt_ids': heard_keep or None}
    return (prefixes, user_cats, ct_ids, heard_keep), rank


def hidden_by_axis(
    visible: Iterable,
    comparison: Iterable,
    page_size: int,
    raw_visible: int | None = None,
    raw_comparison: int | None = None,
) -> tuple[int, bool]:
    """How many rows one axis hides, and whether that number is a FLOOR.

    *comparison* is the same query with the measured axis lifted, so it is a
    SUPERSET of *visible*: any id present there and absent here was removed
    by that axis. Counting the set difference is therefore **provable at
    every input** — it is 0 when there is no evidence of hiding, and exact
    when neither SQL fetch reached the cap.

    This replaced a length subtraction that reported ``page_size`` whenever
    either side saturated. That was not a floor. Two saturated pages imply
    nothing about the difference between the underlying sets: with an axis
    that hides nothing (a keyword matching no row, a tag every row carries)
    both lists are identical and full, and the old form claimed "≥ many
    hidden" behind a reveal button that revealed nothing. A transparency
    feature that invents withholding is worse than the zero it replaced —
    the zero under-claimed, this over-claimed. The mixed case was wrong too:
    many visible against a capped comparison claimed many where the
    provable floor is 1.

    Saturation is judged on the RAW pre-Python-filter lengths. The exclusion
    pass runs before this, so a SQL-saturated fetch trimmed to many rows
    would otherwise read as unsaturated and label truncated data "exact".

    The floor is only sound if both plans order ties identically; ``get_all``
    sorts by ``name, id`` for that reason.

    Args:
        visible: The surviving rows (post-exclusion).
        comparison: The same query with the measured axis lifted.
        page_size: The cap both were fetched under.
        raw_visible: Rows the visible query fetched BEFORE Python filtering.
            Defaults to ``len(visible)``.
        raw_comparison: Same for the comparison query.

    Returns:
        ``(count, is_floor)`` — count is a lower bound; ``is_floor`` says so.
    """
    def _ids(rows):
        return {getattr(r, "id", r) for r in rows}

    hidden = len(_ids(comparison) - _ids(visible))
    rv = len(visible) if raw_visible is None else raw_visible
    rc = len(comparison) if raw_comparison is None else raw_comparison
    return hidden, (rv >= page_size or rc >= page_size)


@dataclass(frozen=True)
class CountsPlan:
    """What :func:`hidden_counts` needs from the load whose filters it counts.

    Attributes:
        axes: The ``get_all`` arguments the list itself was read with.
        exclusions: The ``_apply_python_exclusions`` sets, or None when that layer
            did not apply to the load.
        visible: Ids of the rows the list shows.
        raw_fetched: Rows the list's query returned before the exclusions.
        measured: The layers worth counting: ``search``, ``dead``, ``keywords``,
            ``adult``, ``watched`` and ``id_set``.
    """

    axes: dict[str, Any]
    exclusions: tuple | None
    visible: frozenset
    raw_fetched: int
    measured: frozenset


def query_channels(repos, params: dict, *, counts_later: bool = False) -> tuple[list, dict]:
    """Worker (off-thread): run the heavy DB query and return (dtos, params).

    Receives the seam's RepositoryFactory; reads only. Maps the surviving
    ChannelDB rows to ChannelListDTOs so no ORM object crosses the boundary.

    Each layer that hides rows is counted by running the query again without it,
    which can take longer than the list itself. With *counts_later* the rows come
    back first and ``params['counts_plan']`` holds what :func:`hidden_counts`
    needs; an empty page is still counted here, since its message is the counts.
    """

    force_adult_ids = params['force_adult_ids']
    hidden_only = params.get('hidden_only', False)
    downloaded_only = params.get('downloaded_only', False)
    _record_view = hidden_only or downloaded_only  # DR-0007/DL-5: both skip the probes below
    _page_size = params.get('page_size', 5_000)

    # ── The Global-Exclusion sets, resolved ONCE and early ─────────────────
    # Early because ``collapse_variants`` elects one representative per title
    # inside SQL, and an election that cannot see these sets can crown a row
    # that the Python pass below then drops — taking the whole title with it,
    # including variants the user never excluded. Measured on the real
    # library before this change: many titles vanished that way.
    # get_all() uses them to RANK candidates, never to filter; the Python
    # pass below stays authoritative so the hidden-by-exclusions count and
    # the ×N variant badge are unaffected.
    _excl_sets, _rank_excl = _resolve_exclusions(repos, params)
    excluded_prefixes, excluded_user_cats, excluded_ct_ids, heard_keep = _excl_sets
    # The reveal ("show" on the gold bar) must not deprioritise anything, or
    # the revealed rows would still lose the representative slot.
    if params.get('bypass_global_exclusions') or hidden_only:
        _rank_excl = {}
    # Canonical provider scoping: hide inactive + expired sources (see
    # ProviderRepository.get_hidden_provider_ids — single source of truth).
    providers_to_exclude = repos.providers.get_hidden_provider_ids()
    # Alert "reveal all matches": a curated matched set is a record/engaged view
    # (DR-0007 exempts it from active-source scoping), so when the user clicks the
    # gold bar we return the ENTIRE stored id-set with the visibility filters that
    # were hiding matches RELAXED — provider-scoping, media-type, adult, hidden,
    # hide-watched, tag-includes, and the Python-side exclusions below.
    _id_filter = params.get('context_id_filter')
    id_filter_show_all = bool(_id_filter) and bool(params.get('id_filter_show_all'))
    # View-scoped reveal: lift the dead-stream gate for this one load (mirrors
    # bypass_global_exclusions below). Only meaningful on the main branch — the
    # hidden_only/id_filter_show_all branches already set include_hidden=True,
    # which bypasses the whole is_hidden/dead block in _apply_channel_filters.
    bypass_dead_gate = bool(params.get('bypass_dead_gate'))
    # View-scoped reveal: skip the keyword axis for this one load (mirrors
    # bypass_dead_gate above). The axis lives IN the SQL query (get_all's
    # excluded_keywords), not a Python post-filter, so "bypass" here simply
    # means "don't pass it" rather than "undo it afterwards".
    bypass_keywords = bool(params.get('bypass_keyword_exclusions'))
    _excl_keywords = params.get('excluded_keywords') or []
    # ── The channel-list query's axes, built ONCE ─────────────────────────
    # Each of hidden_counts' transparency diffs re-runs THIS query with
    # exactly ONE key overridden. That is what makes a diff mean "what that
    # one axis hides", and building the axes once is what makes it TRUE.
    #
    # They used to be four hand-copied argument lists of ~28 entries. The
    # tag-filter one omitted NINE axes — language/region/quality/platform
    # prefixes, hidden_only, include_hidden, include_dead, channel_ids and
    # facets_hiding_untagged — so its comparison set was wider than "the
    # main query minus tag_includes" and rows the PREFIX filter had removed
    # were reported as hidden by the TAG filter. Measured in
    # tests/test_filter_transparency.py: a count of 3 where the truth is 1.
    #
    # _rank_excl is in here too, which the three diffs also used to omit.
    # It decides which variant is elected representative under
    # collapse_variants, so a diff that elects differently from the query it
    # is subtracted from is not measuring one axis either.
    _axes = dict(
        provider_id=params['provider_id'],
        media_types=params['media_types'],
        language_prefixes=params.get('language_prefixes'),
        region_prefixes=params.get('region_prefixes'),
        quality_prefixes=params.get('quality_prefixes'),
        platform_prefixes=params.get('platform_prefixes'),
        genre_filters=params.get('genre_filters'),
        invert_prefix_filters=params['invert_prefix_filters'],
        include_untagged=params['include_untagged'],
        include_untagged_quality=params.get('include_untagged_quality', True),
        adult_mode=params['adult_mode'],
        force_adult_provider_ids=force_adult_ids or None,
        include_uncategorized_content_types=True,
        hidden_only=False,
        include_hidden=False,
        include_dead=bypass_dead_gate,
        search_query=params.get('search_query'),
        strict_genre_filter=params.get('strict_genre_filter'),
        person_filter=params.get('person_filter'),
        context_tag_filter=params.get('context_tag_filter'),
        context_category_filter=params.get('context_category_filter'),
        channel_ids=params.get('context_id_filter'),
        excluded_provider_ids=providers_to_exclude or None,
        tag_includes=params.get('tag_includes'),
        facets_hiding_untagged=params.get('facets_hiding_untagged'),
        exclude_watched=params.get('hide_watched', False),
        collapse_variants=params.get('collapse_variants', False),
        excluded_keywords=None if bypass_keywords else (_excl_keywords or None),
        dead_signal_streak_floor=params.get('dead_signal_streak_floor'),
        limit=_page_size,
        **_rank_excl,
    )
    if hidden_only:
        channels = repos.channels.get_hidden_channels(
            excluded_user_categories=params.get('excluded_user_categories'),
            search_query=params.get('search_query'),
            provider_id=params['provider_id'],
            excluded_provider_ids=providers_to_exclude or None,
        )
    elif downloaded_only:
        channels = _load_downloaded(repos, params, force_adult_ids, _page_size)
    elif id_filter_show_all:
        # Relax only the SOFT filters — provider-scoping stays applied: content on
        # disabled/expired sources (get_hidden_provider_ids) is a top-level gate and
        # is NEVER revealed by "show all".  To view it, re-enable the source.
        channels = repos.channels.get_all(
            channel_ids=_id_filter,
            media_types=None,
            adult_mode='all',
            include_hidden=True,
            exclude_watched=False,
            tag_includes=None,
            excluded_provider_ids=providers_to_exclude or None,
            limit=_page_size,
        )
    else:
        channels = repos.channels.get_all(**_axes)
    # Raw count of SQL rows fetched BEFORE the Python-side exclusion filtering
    # below. Paging (has_more + the next OFFSET) must be based on this, not on
    # the surviving count — otherwise an active exclusion makes page 1 look
    # short (has_more=False → list dead-ends early) and would overlap rows.
    params['raw_fetched'] = len(channels)
    params['list_order'] = ListOrder()      # filled by the first later page, shared by the rest
    total = repos.channels.count(provider_id=params['provider_id'],
                                 excluded_provider_ids=providers_to_exclude)
    has_adult = bool(force_adult_ids) or repos.channels.has_restricted()
    # ── Filter layer 1 — Global Exclusions (Python-side) ───────────────────────
    # Capture a before/after count so the gold bar can report exactly how many
    # results THIS layer hides for THIS view.  Skipped entirely when the user has
    # revealed the layer (bypass_global_exclusions) — so revealed content is not
    # re-excluded and the reported count correctly reads 0.  The count is accurate
    # for the small alert/search result sets; for a huge corpus it is capped at the
    # page (same acceptable compromise as the existing counts).
    bypass_exclusions = bool(params.get('bypass_global_exclusions'))
    exclusions_applied = not _record_view and not id_filter_show_all and not bypass_exclusions
    hidden_by_exclusions = 0
    if exclusions_applied:
        _before_excl = len(channels)
        channels = _apply_python_exclusions(
            channels, excluded_prefixes, excluded_user_cats, excluded_ct_ids, heard_keep
        )
        hidden_by_exclusions = _before_excl - len(channels)
        # Exact for the rows fetched, but the fetch stopped at the page cap
        # — every excluded row beyond it was never seen, so on a saturated
        # page this is a floor like its three siblings. It rendered as a
        # bare number beside their "≥" labels until an earlier change; the adjacent
        # comment calling that "the same acceptable compromise as the
        # existing counts" went stale when they were upgraded.
        params['hidden_by_exclusions_is_floor'] = (
            params['raw_fetched'] >= _page_size
        )

    # ── Filter layers 2-5 and the other counts: hidden_counts ─────────────────
    id_filter_active = bool(_id_filter)
    full_page = params['raw_fetched'] >= _page_size
    measured = set()
    if not _record_view and not id_filter_show_all:
        if params.get('tag_includes'):
            measured.add('search')
        # A one-row probe: with no dead stream the gate hides nothing, and the
        # comparison costs a second full query (6.5 s on a large library).
        if not bypass_dead_gate and repos.stream_retry.has_dead():
            measured.add('dead')
        if not bypass_keywords and _excl_keywords:
            measured.add('keywords')
        # The adult gate is counted ONLY on an empty page. It is on by default, so
        # counting it every time would add a second full query to every load to
        # answer a question nobody asked; an empty page is when it IS asked.
        if not channels and params['adult_mode'] != 'all' and has_adult:
            measured.add('adult')
        # A full page: the rest of a set may only be further down the list, so it is
        # not "filtered out" until the whole set has been counted.
        if id_filter_active and full_page:
            measured.add('id_set')
    if not _record_view and params.get('hide_watched', False):
        measured.add('watched')

    params['total_channels'] = len(_id_filter) if id_filter_active else total
    params['has_adult'] = has_adult
    params['id_filter_active'] = id_filter_active
    params['hidden_by_exclusions'] = hidden_by_exclusions
    params.update(dict.fromkeys(
        ('hidden_by_search', 'hidden_by_dead', 'hidden_by_keywords', 'hidden_by_adult',
         'watched_hidden_count', 'filtered_out_count'), 0))
    if id_filter_active and not full_page:
        params['filtered_out_count'] = max(0, len(_id_filter) - len(channels))
    plan = CountsPlan(
        axes=_axes, exclusions=_excl_sets if exclusions_applied else None,
        visible=frozenset(c.id for c in channels), raw_fetched=params['raw_fetched'],
        measured=frozenset(measured))
    if measured and counts_later and channels:
        params['counts_plan'] = plan
    else:
        params.update(hidden_counts(repos, plan))
    # Batch-fetch all user ratings in one query (avoids N+1) then map surviving
    # ORM rows → DTOs so no ChannelDB crosses the boundary.
    return rows_to_dtos(repos, channels, params.get('search_query')), params


def hidden_counts(repos, plan: CountsPlan,
                  still_wanted: Callable[[], bool] = lambda: True) -> dict | None:
    """What each filter layer of a load hides, as the ``params`` keys that say so.

    A layer is counted by running the load's own query with exactly that ONE axis
    lifted, and the same exclusions applied after it, then subtracting what the
    list shows; so a count is what that layer alone removes.

    Args:
        repos: The open session's repositories.
        plan: From the load.
        still_wanted: Asked before each query; False once another load has started.

    Returns:
        The counts, with ``…_is_floor`` beside each that is a lower bound, or None
        when no longer wanted.
    """
    page_size = plan.axes['limit']

    def read(axis: str, value) -> tuple[list, int]:
        rows = repos.channels.get_all(**{**plan.axes, axis: value})
        kept = _apply_python_exclusions(rows, *plan.exclusions) if plan.exclusions else rows
        return kept, len(rows)

    counts: dict = {}
    for layer, axis, value in (('search', 'tag_includes', None), ('dead', 'include_dead', True),
                               ('keywords', 'excluded_keywords', None), ('adult', 'adult_mode', 'all')):
        if layer not in plan.measured:
            continue
        if not still_wanted():
            return None
        comparison, raw = read(axis, value)
        counts[f'hidden_by_{layer}'], counts[f'hidden_by_{layer}_is_floor'] = hidden_by_axis(
            plan.visible, comparison, page_size, raw_visible=plan.raw_fetched, raw_comparison=raw)
        if layer == 'search' and not plan.axes['channel_ids']:
            counts['filtered_out_count'] = counts['hidden_by_search']

    if not still_wanted():
        return None
    if 'watched' in plan.measured:
        # The same axes; the ones SQL cannot apply are knowingly skipped (see its
        # docstring's "Known limit").
        counts['watched_hidden_count'] = repos.channels.count_watched_matching(**plan.axes)
    if 'id_set' in plan.measured:
        # A clicked set reads against itself, not the library: "N of the set".
        total = len(plan.axes['channel_ids'])
        counts['filtered_out_count'] = max(0, total - len(read('limit', total)[0]))
    return counts


def query_channels_page(repos, query_params: dict, offset: int, page_size: int):
    """Worker (off-thread): fetch one incremental page, return (dtos, has_more).

    Mirrors ``_query_channels`` but is simpler — no count / adult / filtered-out
    logic needed for subsequent pages (that info was already shown for page 1).
    """

    hidden_only = query_params.get('hidden_only', False)
    downloaded_only = query_params.get('downloaded_only', False)
    order = query_params.get('list_order')
    force_adult_ids = query_params.get('force_adult_ids', [])
    providers_to_exclude = repos.providers.get_hidden_provider_ids()
    _id_filter = query_params.get('context_id_filter')
    id_filter_show_all = bool(_id_filter) and bool(query_params.get('id_filter_show_all'))
    # Global Exclusions as page 1: skipped under any reveal (bypass, id-filter show-all,
    # hidden_only); resolved before the query so page N elects as page 1 does.
    apply_exclusions = not (hidden_only or downloaded_only or id_filter_show_all
                            or query_params.get('bypass_global_exclusions'))
    _excl_sets, _rank_excl = (_resolve_exclusions(repos, query_params)
                              if apply_exclusions else ((), {}))

    if hidden_only:
        # get_hidden_channels does not support offset/limit — use get_all
        # with hidden_only=True which routes through the same SQL filter.
        rows = repos.channels.get_all(
            provider_id=query_params.get('provider_id'),
            hidden_only=True,
            include_hidden=True,
            search_query=query_params.get('search_query'),
            excluded_provider_ids=providers_to_exclude or None,
            adult_mode='all',
            limit=page_size,
            offset=offset,
        )
    elif downloaded_only:
        rows = []  # unreachable: page 1 always sets has_more=False for this scope
    elif id_filter_show_all:
        # Same relaxed reveal as page 1 (SOFT filters off), but provider-scoping
        # stays applied — disabled/expired-source content is never revealed.
        rows = repos.channels.get_all(
            channel_ids=_id_filter,
            media_types=None,
            adult_mode='all',
            include_hidden=True,
            exclude_watched=False,
            tag_includes=None,
            excluded_provider_ids=providers_to_exclude or None,
            limit=page_size,
            offset=offset,
        )
    else:
        rows = repos.channels.get_all(
            provider_id=query_params.get('provider_id'),
            media_types=query_params.get('media_types'),
            language_prefixes=query_params.get('language_prefixes'),
            region_prefixes=query_params.get('region_prefixes'),
            quality_prefixes=query_params.get('quality_prefixes'),
            platform_prefixes=query_params.get('platform_prefixes'),
            genre_filters=query_params.get('genre_filters'),
            invert_prefix_filters=query_params.get('invert_prefix_filters', False),
            include_untagged=query_params.get('include_untagged', True),
            include_untagged_quality=query_params.get('include_untagged_quality', True),
            adult_mode=query_params.get('adult_mode', 'hide'),
            force_adult_provider_ids=force_adult_ids or None,
            include_uncategorized_content_types=True,
            hidden_only=False,
            include_hidden=False,
            # Keep page N consistent with page 1: a revealed dead-stream gate
            # (_show_dead_hidden) and the VE-1 floor must hold on every page.
            include_dead=bool(query_params.get('bypass_dead_gate')),
            search_query=query_params.get('search_query'),
            strict_genre_filter=query_params.get('strict_genre_filter'),
            person_filter=query_params.get('person_filter'),
            context_tag_filter=query_params.get('context_tag_filter'),
            context_category_filter=query_params.get('context_category_filter'),
            channel_ids=query_params.get('context_id_filter'),
            excluded_provider_ids=providers_to_exclude or None,
            tag_includes=query_params.get('tag_includes'),
            facets_hiding_untagged=query_params.get('facets_hiding_untagged'),
            exclude_watched=query_params.get('hide_watched', False),
            collapse_variants=query_params.get('collapse_variants', False),
            excluded_keywords=(None if query_params.get('bypass_keyword_exclusions')
                               else (query_params.get('excluded_keywords') or None)),
            dead_signal_streak_floor=query_params.get('dead_signal_streak_floor'),
            limit=page_size,
            offset=offset,
            order=order,
            **_rank_excl,
        )
    # Raw SQL count BEFORE Python-side exclusion. has_more and the next OFFSET
    # advance by this — never by the surviving count — so exclusions can't
    # stall paging or cause the next page to overlap already-shown rows.
    # Read from the load's order, a row gone since still takes up its place.
    raw_count = len(order.page(offset, page_size)) if order is not None and order.known else len(rows)
    has_more = raw_count >= page_size

    if apply_exclusions:
        rows = _apply_python_exclusions(rows, *_excl_sets)

    dtos = rows_to_dtos(repos, rows, query_params.get('search_query'))
    return dtos, has_more, raw_count
