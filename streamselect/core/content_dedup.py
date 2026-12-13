"""Cross-source content deduplication for the recommendation engine.

Heuristic title normalization groups the same show from different providers
into a single recommendation entry, preventing the same production from
appearing multiple times under slightly different names ("EN * The Punisher",
"EN| The Punisher", "Punisher 4K", etc.).

Architecture note
-----------------
This is explicitly a **temporary heuristic**. The correct long-term fix is
canonical external IDs: once TMDb/OMDb is wired up, ``imdb_id`` / ``tmdb_id``
on MetadataDB become the dedup key, and poster-URL path matching provides a
secondary signal. The ``build_dedup_key()`` return value is the single place
in ``score_candidates()`` that needs updating when that happens.

To remove this module entirely: delete this file and revert the ~12 lines in
``preference_engine.score_candidates()`` that import and call
``build_dedup_key()`` and ``build_engaged_normalized()``. Config fields
(``rec_dedupe_overrides``) and UI elements (variant_count badge, context menu
action, exclusions panel section) are permanent and should be kept.
"""

from __future__ import annotations

import re


from streamselect.core.channel_name_utils import (
    PAREN_QUALIFIER_RE as _PAREN_QUALIFIER_RE,
    BRACKET_QUALIFIER_RE as _BRACKET_QUALIFIER_RE,
    YEAR_SUFFIX_RE as _YEAR_SUFFIX_RE,
    QUALITY_ANYWHERE_RE as _QUALITY_SUFFIX_RE,
)


# ---------------------------------------------------------------------------
# Compiled regex constants
# ---------------------------------------------------------------------------

_PREFIX_NOISE_RE = re.compile(
    r"^(?:(?:[A-Z][A-Z0-9\-+]{1,11}(?:/[A-Z]{2,5})?)\s*[|:*\-–—●•★◉\xb7]\s*)+"
)
"""Strip provider prefix noise like 'EN|', 'EN * ', 'UK/US: ', '4K●', 'D+●'."""

_BRACKET_PREFIX_RE = re.compile(r"^\[[A-Z][A-Z0-9\-+]{0,11}\]\s*")
"""Strip bracket-format prefixes: [SE], [EN], [NF], [D+]. Applied repeatedly for doubles like '[SE] [SE]'."""

_YEAR_EXTRACT_RE = re.compile(r"\b(19[5-9]\d|20[0-2]\d)\b")
"""Extract a plausible production year (1950–2029) from a channel name."""


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def normalize_title(name: str, prefix: str | None = None) -> str:
    """Strip provider prefix noise and normalize for cross-source dedup.

    Handles: "EN * Show", "EN| Show", "EN: Show", "EN - Show",
    "Show (2024)", "Show 4K", "UK/US| Show".

    Returns a lowercase, whitespace-collapsed title. An empty string means
    the entire name was noise; callers should fall back to ``channel.id`` as
    a unique key so the channel still gets scored independently.
    """
    # Strip leading/trailing whitespace first — some providers insert a leading
    # space before the channel name which defeats prefix-stripping regexes.
    name = name.strip()

    # 1. Strip the stored detected_prefix + its trailing delimiter
    if prefix:
        from streamselect.core.prefix_detector import strip_prefix
        name = strip_prefix(name, prefix)

    # 2. Regex-strip remaining prefix patterns (catches formats detect_prefix misses)
    name = _PREFIX_NOISE_RE.sub("", name)
    # Also strip bracket-format prefixes: [SE], [EN], [NF], [SE] [SE] (doubled)
    while _BRACKET_PREFIX_RE.match(name):
        name = _BRACKET_PREFIX_RE.sub("", name, count=1)

    # 3. Alternately strip trailing qualifiers until stable:
    #    year markers, paren qualifiers, and bracket qualifiers.
    #    "Show (2024) (ENG-SUB)": pass1 strips (ENG-SUB)→"Show (2024)", pass2 strips year→"Show".
    #    "Show [Multi Audio/Sub]": pass1 strips bracket→"Show".
    prev = None
    while prev != name:
        prev = name
        name = _YEAR_SUFFIX_RE.sub("", name)
        name = _PAREN_QUALIFIER_RE.sub("", name)
        name = _BRACKET_QUALIFIER_RE.sub("", name)

    # 4. Strip quality markers (4K, HD, HQ, LQ, etc.)
    name = _QUALITY_SUFFIX_RE.sub("", name)

    # 5. Lowercase, collapse whitespace, drop non-word characters
    name = re.sub(r"[^\w\s]", " ", name.lower())
    return " ".join(name.split()).strip()


def extract_year(name: str, meta) -> int | None:
    """Best-effort production year: MetadataDB.year first, then channel name.

    Args:
        name: Raw channel name (may contain year like "Show (2004)").
        meta: MetadataDB instance or None.

    Returns:
        Integer year, or None when no reliable year is available.
    """
    if meta and meta.year:
        return int(meta.year)
    m = _YEAR_EXTRACT_RE.search(name)
    return int(m.group(1)) if m else None


def director_key(meta) -> str | None:
    """Normalized first-director last name for dedup fingerprint.

    Returns None when the director is unknown — unknown-director channels
    fall into the same bucket and may incorrectly group different productions,
    but there is no better signal without the data.
    """
    if not meta or not meta.director:
        return None
    # Split on comma, slash, or ampersand (same logic as _split_directors)
    parts = [p.strip() for p in re.split(r"[,/&]", meta.director) if p.strip()]
    if not parts:
        return None
    return parts[0].split()[-1].lower()   # last name of primary director


# Sentinel for the stored-identity form of a dedup key.  A content_key-based key is
# the 2-tuple ``(_CK_TAG, content_key)``; the runtime fingerprint is the legacy
# 4-tuple ``(norm, media_type, year, director)``.  The two never collide (different
# arity), so callers can branch on ``is_content_key_dedup(key)``.
_CK_TAG = "\x00ck"


def is_content_key_dedup(key: tuple) -> bool:
    """Return True when *key* is a stored-``content_key`` dedup key (vs. the fingerprint).

    The content_key form is ``(_CK_TAG, content_key)``; the runtime fingerprint is the
    4-tuple ``(norm, media_type, year, director)``.  Callers that special-case the
    fingerprint's year/series handling (``preference_engine.score_candidates``) skip it
    for content_key keys, since the stored key already collapses year/audio noise at
    ingestion.
    """
    return len(key) == 2 and key[0] == _CK_TAG


def build_dedup_key(channel, meta) -> tuple:
    """Content fingerprint for grouping same-production channels.

    Prefers the **stored** ``content_key`` (the indexed, computed-at-ingestion
    identity used by Discover/Browse/Other-Versions): when present the key is
    ``(_CK_TAG, content_key)``, so localized/translated and "MULTI" variants that
    share a stored key collapse here exactly as they do on every other surface
    (the project rules "Content identity").

    Falls back to the runtime fingerprint ``(norm_title, media_type, year,
    director)`` only for rows with **no** ``content_key`` (e.g. pre-backfill):

    Two channels share a fingerprint when they have the same normalized title,
    media type, production year, and primary director. Language variants
    (EN/FR/DE) of the same production all share a key; the highest-scoring
    copy wins.

    Reboots with the same title but a different year or director get
    different keys and appear as separate recommendations.

    Director is excluded for series because TV shows have many episode
    directors and metadata providers attribute the series to different
    people (creator, showrunner, first-episode director, etc.), producing
    false splits for the same show. For movies, director is reliable.

    Falls back to ``(channel.id, '', None, None)`` when normalization
    produces nothing, so the channel still participates in scoring.
    """
    content_key = getattr(channel, "content_key", None) or None
    if content_key:
        return (_CK_TAG, content_key)
    norm = normalize_title(channel.name, getattr(channel, "detected_prefix", None))
    if not norm:
        return (channel.id, "", None, None)
    media_type = channel.media_type or ""
    dir_k = director_key(meta) if media_type != "series" else None
    return (
        norm,
        media_type,
        extract_year(channel.name, meta),
        dir_k,
    )


