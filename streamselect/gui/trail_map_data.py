"""Detail-strip shaping for the Explore trail-map (no Qt imports, no database).

The trail-map's rows are read by the data layer
(``streamselect/data/explore_rows.py``); this keeps only the mapping of an
on-demand ``MetadataResult`` to the strip's optional fields.
"""
from __future__ import annotations


def metadata_to_detail(meta) -> dict:
    """Map a ``MetadataResult`` (or ``None``) → the detail-strip's on-demand fields.

    Only the "rich" fields the strip shows *only-if-available* (good-on-raw-data):
    overview/cast/director/runtime + a ★rating fallback. Genres come from the
    genre tags (``core.genres``), added by the caller. Everything else
    the strip needs (title/year/watch state/favorite) comes from the cached
    ``TrailRowDTO``, so this never has to be complete.
    """
    if not meta:
        return {}
    cast_names = [
        (p.get("name") or "")
        for p in (getattr(meta, "cast", None) or [])[:5]
        if isinstance(p, dict)
    ]
    return {
        "plot": getattr(meta, "plot", None) or "",
        "cast": ", ".join(n for n in cast_names if n),
        "director": (getattr(meta, "director", None) or "").strip(),
        "runtime": getattr(meta, "runtime", None),
        "rating": getattr(meta, "rating", None),
    }
