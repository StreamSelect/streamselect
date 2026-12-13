"""Title identity as a SQL expression: the twin of ``content_identity.title_key``."""

from __future__ import annotations

from sqlalchemy import func


def title_key_expr(content_key_col, id_col):
    """SQL twin of :func:`title_key`: ``COALESCE(content_key, 'id:' || id)``
    over the given columns (a table's or a subquery's ``.c``). One expression
    for every GROUP BY / COUNT(DISTINCT …) (ledger F65)."""
    return func.coalesce(content_key_col, func.concat("id:", id_col))
