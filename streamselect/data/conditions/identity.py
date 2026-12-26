"""Title identity as a SQL expression: the twin of ``content_identity.title_key``."""

from __future__ import annotations

import json

from sqlalchemy import func, select


def title_key_expr(content_key_col, id_col):
    """SQL twin of :func:`title_key`: ``COALESCE(content_key, 'id:' || id)``
    over the given columns (a table's or a subquery's ``.c``). One expression
    for every GROUP BY / COUNT(DISTINCT …) (ledger F65)."""
    return func.coalesce(content_key_col, func.concat("id:", id_col))


#: Above this many ids the list is sent as one value: SQLite takes 250,000 bound
#: values a statement at most, and a clicked Library breakdown count can be more.
_ONE_VALUE_PAST = 10_000


def id_among(id_col, ids):
    """``id_col IN (ids)`` for any number of ids."""
    ids = list(ids)
    if len(ids) <= _ONE_VALUE_PAST:
        return id_col.in_(ids)
    return id_col.in_(select(func.json_each(json.dumps(ids)).table_valued("value").c.value))
