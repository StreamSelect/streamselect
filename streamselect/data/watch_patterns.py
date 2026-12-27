"""The watch list's stored rules (``AlertPatternDB``): the reads and writes behind
``core/watchlist.py``, which owns the queue, the config fallback and the error
policy. The writers RAISE; ``watchlist._run_write`` turns a failure into the
message the user sees.
"""

from __future__ import annotations

import uuid

from streamselect.core.database import AlertPatternDB
from streamselect.core.watchlist_matching import ACTIONS, MATCH_MODES, NOTIFY, PHRASE
from streamselect.data.conditions.kind import is_title

#: Rule kwarg -> ``AlertPatternDB`` column. The public API speaks WatchRule's
#: vocabulary so a caller never has to know the column names; ``exclude`` is
#: the one that differs, and this table is the only place that knows it.
RULE_COLUMNS = {
    "whole_word": "whole_word",
    "exclude": "exclude_terms",
    "match_mode": "match_mode",
    "search_description": "search_description",
    "live_only": "live_only",
    "action": "action",
}


def patterns(db, pattern_type: str) -> list:
    """Every stored pattern, oldest first, so the user's order survives."""
    with db.session_scope(commit=False) as session:
        rows = (session.query(AlertPatternDB.pattern_value)
                .filter(AlertPatternDB.pattern_type == pattern_type)
                .order_by(AlertPatternDB.created_at, AlertPatternDB.id)
                .all())
    return [r[0] for r in rows if r[0]]


def rule_flags(db, pattern_type: str) -> "dict[str, dict]":
    """casefolded term -> the stored rule fields, as WatchRule kwargs.

    Every field reads NULL as the settled default: a row written by an older
    build has no opinion, and the default is the one to apply.
    """
    with db.session_scope(commit=False) as session:
        rows = (session.query(AlertPatternDB.pattern_value,
                              AlertPatternDB.whole_word,
                              AlertPatternDB.exclude_terms,
                              AlertPatternDB.match_mode,
                              AlertPatternDB.search_description,
                              AlertPatternDB.live_only,
                              AlertPatternDB.action)
                .filter(AlertPatternDB.pattern_type == pattern_type)
                .all())
    out: dict[str, dict] = {}
    for value, whole_word, excludes, mode, desc, live, action in rows:
        if not value:
            continue
        out[value.casefold()] = {
            "whole_word": True if whole_word is None else bool(whole_word),
            "exclude": tuple(str(x).strip() for x in (excludes or []) if str(x).strip()),
            # An unrecognised stored value falls back to the default rather
            # than reaching the matcher: a typo in the column should not be
            # able to change what a rule matches.
            "match_mode": mode if mode in MATCH_MODES else PHRASE,
            "search_description": bool(desc),
            "live_only": bool(live),
            "action": action if action in ACTIONS else NOTIFY,
        }
    return out


def add(db, pattern_type: str, text: str) -> None:
    """Insert one pattern. Raises on failure."""
    with db.session_scope(background=True) as session:
        session.add(AlertPatternDB(
            id=str(uuid.uuid4()),
            name=text,
            pattern_type=pattern_type,
            pattern_value=text,
            # Defaults chosen to preserve what the config list MEANT: every
            # stored string matched anything, anywhere, always on.
            applies_to="all",
            is_enabled=True,
        ))


def update(db, pattern_type: str, target_casefold: str, fields: dict) -> None:
    """Apply field changes to every row matching *target_casefold*. Raises."""
    with db.session_scope(background=True) as session:
        rows = (session.query(AlertPatternDB)
                .filter(AlertPatternDB.pattern_type == pattern_type).all())
        for row in rows:
            if (row.pattern_value or "").casefold() != target_casefold:
                continue
            for key, value in fields.items():
                setattr(row, RULE_COLUMNS[key], list(value) if key == "exclude" else value)


def remove(db, pattern_type: str, target_casefold: str) -> None:
    """Delete every row matching *target_casefold*. Raises."""
    with db.session_scope(background=True) as session:
        rows = (session.query(AlertPatternDB)
                .filter(AlertPatternDB.pattern_type == pattern_type).all())
        for row in rows:
            if (row.pattern_value or "").casefold() == target_casefold:
                session.delete(row)


def vod_candidates(db, provider_id: "str | None" = None) -> list:
    """``(id, name, detected_title, media_type, provider_id)`` for every visible
    film and series a VOD watch rule could match, from visible sources only
    (one source when *provider_id* is given)."""
    from streamselect.core.database import ChannelDB
    from streamselect.core.repositories import RepositoryFactory
    from streamselect.data.conditions.user_state import not_hidden

    with db.session_scope(commit=False) as session:
        excluded = set(RepositoryFactory(session).providers.get_hidden_provider_ids())
        q = session.query(ChannelDB.id, ChannelDB.name, ChannelDB.detected_title,
                          ChannelDB.media_type, ChannelDB.provider_id).filter(
            is_title(), not_hidden(ChannelDB))
        if provider_id is not None:
            q = q.filter(ChannelDB.provider_id == provider_id)
        if excluded:
            q = q.filter(ChannelDB.provider_id.notin_(excluded))
        return [tuple(r) for r in q.all()]
