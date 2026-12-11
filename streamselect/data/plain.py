"""A stored row as plain data: every mapped column as an attribute, no session.

For callers that read a row's fields by attribute (a source's settings, a guide
programme) and must not hold an ORM object once the layer's session closes.
"""

from __future__ import annotations

from types import SimpleNamespace

#: A stored row as plain data: its columns as attributes (see :func:`plain_row`).
PlainRow = SimpleNamespace


def plain_row(obj) -> SimpleNamespace:
    """*obj*'s column values as a ``SimpleNamespace`` (relationships left out)."""
    from sqlalchemy import inspect

    return SimpleNamespace(**{a.key: getattr(obj, a.key) for a in inspect(obj).mapper.column_attrs})
