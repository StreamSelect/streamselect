"""A watch rule as a SQL prefilter: the half of matching that talks to an index.

The rule and its exact test live in ``core/watchlist_matching.py``; this narrows
the rows SQL hands it to a superset that test then decides on.
"""

from __future__ import annotations

from sqlalchemy import and_, or_

from streamselect.core.watchlist_matching import ANY_WORD, WatchRule
from streamselect.data.conditions.text import contains_ci


def sql_prefilter(rule: WatchRule, title_col, description_col=None):
    """A SQL predicate matching a SUPERSET of what *rule* accepts.

    Deliberately coarse — a case-insensitive ``LIKE '%term%'`` per term — because SQLite cannot
    express a word boundary. Boundaries and exclude terms are applied by
    :func:`matches` afterwards. Never use this as the final answer: it is the
    half that talks to an index, not the half that decides.

    The mode makes it tighter, not just wider. PHRASE and ALL_WORDS both
    require every term, so their prefilter ANDs them — a rule for
    "Denver, Broncos" in phrase mode need never read a row containing only one
    of the two. ANY_WORD is the sole case that has to OR.

    When ``search_description`` is on and a description column is given, each
    term may land in either field, so each term's clause becomes an OR across
    the two. Passing ``description_col=None`` while the rule wants a
    description search is safe: the prefilter then covers titles only, which is
    NARROWER than the rule, so :func:`matches` would never see a
    description-only hit. Callers that support the toggle must pass the column.
    """

    terms = rule.terms
    if not terms:
        # A blank rule matches nothing; say so in SQL rather than returning a
        # predicate that is trivially true.
        return title_col.is_(None) & title_col.isnot(None)

    def _clause(term: str):
        if rule.search_description and description_col is not None:
            return or_(contains_ci(title_col, term), contains_ci(description_col, term))
        return contains_ci(title_col, term)

    clauses = [_clause(t) for t in terms]
    if len(clauses) == 1:
        return clauses[0]
    return or_(*clauses) if rule.match_mode == ANY_WORD else and_(*clauses)
