"""The exclusion and facet conditions as SQL: the global prefix/region/category
exclusions, keyword exclusions, and a facet's include filter. The rules they
express (which prefixes, which keywords) are resolved in ``core/filter_utils.py``.
"""

from __future__ import annotations

from streamselect.data.conditions.text import like_ci


def channel_exclusion_criterion(excluded: set[str], channel_cls, keep_ids=None):
    """Return the SQLAlchemy KEEP criterion for the Global-Exclusion rule.

    The SQL twin of :func:`is_channel_excluded`: a boolean clause usable in
    ``query.filter(...)`` that keeps exactly the rows for which
    :func:`is_channel_excluded` returns ``False``.  Route every faceted/aggregate
    query through this instead of hand-rolling a prefix/region ``or_`` (single
    chokepoint).

    Keep-condition (De Morgan of the predicate, with ``""`` treated like ``NULL``
    to match Python truthiness):

    - Row HAS a prefix (``detected_prefix`` not NULL/``''``): keep iff neither
      it nor its stored ``detected_exclusion_code`` is in excluded.
    - Row has NO prefix: keep iff ``detected_region`` is NULL/``''`` OR
      ``NOT IN excluded``.

    The ``or_(col IS NULL, col == '', col NOT IN (...))`` shape sidesteps the SQL
    NULL trap (``NULL NOT IN (...)`` evaluates to NULL, which would drop the row).

    Args:
        excluded: The prefix/region codes to exclude (see
            :func:`global_exclusion_set`).  Empty → a tautology (keeps all rows).
        channel_cls: The ``ChannelDB`` class (or an aliased equivalent) carrying
            ``detected_prefix`` / ``detected_region`` columns.

    Returns:
        A SQLAlchemy boolean clause for ``.filter(...)`` — ``true()`` when
        *excluded* is empty.

    See Also:
        :func:`is_channel_excluded`: the Python predicate this mirrors.
    """
    from sqlalchemy import and_, or_, true

    if not excluded:
        return true()
    values = list(excluded)
    prefix = channel_cls.detected_prefix
    region = channel_cls.detected_region
    has_prefix = and_(prefix.isnot(None), prefix != "")
    no_prefix = or_(prefix.is_(None), prefix == "")
    # HAS prefix → judged by prefix alone (language wins over region).
    # NO prefix  → region fallback (NULL/'' region is never a match).
    code = channel_cls.detected_exclusion_code
    keep = or_(
        and_(has_prefix, prefix.notin_(values), or_(code.is_(None), code.notin_(values))),
        and_(no_prefix, or_(region.is_(None), region == "", region.notin_(values))),
    )
    # keep_ids: copies whose measured audio contradicts their excluded prefix
    # (StreamInfoRepository.prefix_exempt_ids) — a verified fact beats the guess.
    return or_(keep, channel_cls.id.in_(list(keep_ids))) if keep_ids else keep


def keyword_exclusion_criterion(keywords: "list[str] | set[str] | None", channel_cls):
    """Return the SQLAlchemy KEEP criterion for the keyword Global Exclusion axis.

    A channel is excluded when its title contains ANY of *keywords* (a
    case-insensitive substring match); the KEEP condition returned here is the
    conjunction of "does NOT contain keyword i" over every keyword — expressed as
    an ``ilike`` chain against ``COALESCE(detected_title, name)`` so it runs
    entirely in SQL (no per-row Python filtering — safe over the 240k+-row
    ``channels`` table). Route every keyword exclusion on a query/aggregate
    surface through this helper instead of hand-rolling a parallel ``ilike``
    chain (single chokepoint, P1-6 family).

    Args:
        keywords: The user's keyword strings (build with
            :func:`keyword_exclusion_list`). Blank/whitespace-only entries are
            ignored. Empty/``None`` → a tautology (keeps all rows) — same
            "empty exclusion never hides anything" contract as
            :func:`channel_exclusion_criterion`.
        channel_cls: The ``ChannelDB`` class (or an aliased equivalent) carrying
            ``detected_title``/``name`` columns.

    Returns:
        A SQLAlchemy boolean clause for ``.filter(...)`` — ``true()`` when
        *keywords* is empty.

    See Also:
        :func:`keyword_exclusion_list`: builds *keywords* from ``Config``.
    """
    from sqlalchemy import and_, func, true

    cleaned = [k.strip() for k in (keywords or []) if k and k.strip()]
    if not cleaned:
        return true()
    title_expr = func.coalesce(channel_cls.detected_title, channel_cls.name)
    return and_(*[~like_ci(title_expr, f"%{kw}%", escaped=False) for kw in cleaned])


def facet_include_criterion(facet: str, allowed, channel_key_col=None, *,
                            allow_untagged: bool = True):
    """"Show values I ticked, AND anything this facet cannot describe."

    A facet filter answers *which values of this facet do I want to see?* A
    channel carrying no tag of that type has not made a claim on that facet at
    all, so excluding it answers a question it never asked. This criterion is
    therefore::

        (has a tag of this type whose value is allowed)
        OR
        (has no tag of this type at all)

    Why this is not merely a preference
    -----------------------------------
    It used to be the first half alone — a bare ``EXISTS(matching tag)`` — which
    made absence indistinguishable from a wrong value. Because the tag corpus is
    SPARSE by design (the decomposer captures what a feeder actually denotes and
    guesses nothing), that turned every partially-ticked section into a
    library-wide cull. Measured against a real many-channel library, switching
    ONE facet on left:

        dub 12 · subtitle many · format many · category many ·
        quality many · platform many · genre many

    So unticking a single subtitle language did not remove that language — it
    removed the 99.6% of the library that was never tagged for subtitles at all.
    That directly contradicts the tags rule ("confidence is ranking/prune-
    priority, NEVER a suppression gate") and the mirror-not-cage tenet: a missing
    guess was acting as a hard exclusion. A user's call, an earlier change: "being more
    inclusive is the correct behavior — if EVERY filter is selected then
    EVERYTHING should be included, and having results excluded because the
    available filters are insufficient to represent them is the issue."

    A ticked-off VALUE is still excluded, and exactly as strictly as before —
    this only changes what happens to content the vocabulary cannot describe.
    The details-pane context chip stays strict on purpose (it means "show me
    only this"), and so does ``tag_excludes``.

    Args:
        facet: The ``TagDB.type`` to constrain (``"subtitle"``, ``"genre"``, …).
        allowed: The values the user ticked. Empty/None => no constraint at all.
        channel_key_col: Column to correlate against; defaults to
            ``ChannelDB.channel_key`` (DB-9).
        allow_untagged: The section's "Untagged" footer toggle. ``True``
            (default, and what the checkbox ships checked as) is the rule
            described above. ``False`` restores the strict form — the user has
            explicitly asked to see only titles this facet can describe, which
            is a deliberate choice rather than a side effect of narrowing.

    Returns:
        A SQLAlchemy criterion, or ``true()`` when *allowed* is empty.
    """
    from sqlalchemy import exists, or_, select, true
    from sqlalchemy.orm import aliased
    from streamselect.core.database import ChannelDB, ContentTagDB, TagDB

    if not allowed:
        return true()
    if facet == "region":
        from streamselect.core.region_codes import code_family  # one row per country: IL+ISR
        allowed = code_family(allowed)
    if channel_key_col is None:
        channel_key_col = ChannelDB.channel_key

    def _subq(with_values: bool):
        ct = aliased(ContentTagDB, flat=True)
        t = aliased(TagDB, flat=True)
        where = [ct.channel_key == channel_key_col, t.type == facet]
        if with_values:
            where.append(t.value.in_(list(allowed)))
        return (
            select(ct.channel_key)
            .join(t, t.id == ct.tag_id)
            .where(*where)
            .correlate_except(ct, t)
        )

    if not allow_untagged:
        return exists(_subq(True))
    # "matches something I ticked" OR "this facet says nothing about it"
    return or_(exists(_subq(True)), ~exists(_subq(False)))
