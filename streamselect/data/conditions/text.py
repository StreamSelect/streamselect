"""Case-insensitive text matching: the one way a query compares text.

Every ``.ilike()`` and ``func.lower()`` used to run ``db_base.unicode_lower``,
the Python ``lower`` registered over SQLite's (ledger F55), once per row. A
Python call inside SQL needs the interpreter lock, so while any other thread was
busy each row waited its turn: the channel list's search took 1.1 s alone and
over 60 s beside one busy thread, and the three biggest database costs in a
whole session (Watch Alerts' guide matches, 80 s; the channel list, 36 s) were
all this. Measured 2026-12-10 on a 500k-channel library, docs/DB_LAYER_EVALUATION.md.

SQLite's own ``LIKE`` already ignores case for ASCII letters and runs in C. So:

- an ASCII term uses plain ``LIKE``: the same rows (84,895 vs 84,895 channels,
  19,228 vs 19,228 guide titles for the measured terms), 52 ms under contention;
- a term with any other letter still needs Unicode folding, but only a row that
  itself holds a non-ASCII character can contain it, so the Python ``lower`` runs
  only on those (12-19% of names and titles) behind a C ``GLOB`` test.
"""

from __future__ import annotations

from sqlalchemy import and_, func

#: Matches a value holding any character outside printable ASCII.
_NON_ASCII_GLOB = "*[^ -~]*"


def escape_like(term: str) -> str:
    """Neutralise LIKE wildcards in a user's term ("100%" must not match all)."""
    return (term or "").replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


def like_ci(expr, pattern: str, *, escaped: bool = True):
    """``expr LIKE pattern`` ignoring case. *pattern* is a LIKE pattern; pass
    ``escaped=False`` when the caller did not escape it (no ESCAPE clause)."""
    kw = {"escape": "\\"} if escaped else {}
    if pattern.isascii():
        return expr.like(pattern, **kw)
    return and_(expr.op("GLOB")(_NON_ASCII_GLOB), func.lower(expr).like(pattern.lower(), **kw))


def contains_ci(expr, term: str):
    """*term* appears anywhere in *expr*, ignoring case."""
    return like_ci(expr, f"%{escape_like(term)}%")


def starts_with_ci(expr, term: str):
    return like_ci(expr, f"{escape_like(term)}%")


def ends_with_ci(expr, term: str):
    return like_ci(expr, f"%{escape_like(term)}")


def equals_ci(expr, value: str):
    """*expr* equals *value*, ignoring case."""
    return like_ci(expr, escape_like(value))
