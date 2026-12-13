"""Credits — cast and directing — read from ONE place.

Every reader of "who is in this" (the Details Cast section, taste weights,
recommendation scoring, copy matching, search ranking, Similar Content) goes
through here; none of them knows where credits are stored. They are stored ONLY as
ONE ``person`` tag per name whose link carries the role bits (acting, directing —
``tag_source.ROLE_BITS``), billing order and character; the old
``metadata.cast`` / ``metadata.director`` text was dropped after conversion
(``credits_text_drop``).

Two forms, same answer:

* :func:`credits_for` — a batch lookup for a handful of channels.
* :func:`cast_column` / :func:`director_column` — SQL columns for bulk queries
  (the recommendation candidate pool), selected in place of the old metadata
  columns and read back with :func:`cast_names` / :func:`director_names`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field



#: Separator inside a bulk cast column (never appears in a name).
_SEP = "\x1f"


@dataclass(frozen=True)
class Credits:
    """One channel's credits. ``cast`` is billing order: ``(name, character)``."""

    cast: tuple = field(default_factory=tuple)
    directors: tuple = field(default_factory=tuple)

    def cast_names(self) -> list[str]:
        return [name for name, _character in self.cast]


def _split_directors(value):
    from streamselect.core.preference_engine import _split_directors as split
    return split(value) if value else []


def _legacy(cast_json, director) -> Credits:
    """Credits from the old metadata text (fallback until converted)."""
    cast = []
    try:
        raw = json.loads(cast_json) if isinstance(cast_json, str) else (cast_json or [])
    except ValueError:
        raw = []
    for person in raw or []:
        name = person.get("name") if isinstance(person, dict) else person
        if name:
            cast.append((name, person.get("character") if isinstance(person, dict) else None))
    return Credits(tuple(cast), tuple(_split_directors(director)))


def cast_names(value) -> list[str]:
    """Names from a :func:`cast_column` value (tag-joined or legacy JSON)."""
    if not value:
        return []
    if isinstance(value, list):
        return [p.get("name") if isinstance(p, dict) else p for p in value if p]
    if value.startswith("["):
        return _legacy(value, None).cast_names()
    return [n for n in value.split(_SEP) if n]


def director_names(value) -> list[str]:
    """Names from a :func:`director_column` value."""
    return _split_directors(value)
