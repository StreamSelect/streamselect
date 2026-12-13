"""Movie/series mix for recommendation lists — √-damped proportional or explicit.

A capped recommendation list has to decide how many of its slots go to movies and
how many to series.  Two answers live here, behind one resolver:

* **Automatic** (``MEDIA_MIX_AUTOMATIC``) — derive the split from what the user
  actually engages with (liked + favorited + queued + watched), damped by square
  root so a big library-usage gap narrows instead of shutting the smaller type
  out.  100 movies : 15 series → √100 : √15 ≈ 10 : 3.9 → ~72% : 28% → 7 movie /
  3 series in a 10-slot list.  A 50/50 history stays 50/50; a 100/0 history stays
  all-one-type; no history at all falls back to 50/50.
* **Explicit** — a float in 0.0–1.0 (the movie share) set by the user in the
  Recommendations dashboard slider / settings panel; it simply overrides the
  computed share.

Both resolve through :func:`resolve_media_share` to a single number, and
:func:`mix_media_types` is the one place that turns that number into a selected,
interleaved list.  Nothing here scores anything — the caller passes candidates
already ranked by :mod:`streamselect.core.preference_engine`.
"""

from __future__ import annotations

import math


# Config/engine sentinel: "work the share out from my engagement".
MEDIA_MIX_AUTOMATIC: str = "automatic"

# The only two media types a recommendation list can hold.
_MEDIA_TYPES: tuple[str, ...] = ("movie", "series")

# Nothing engaged with yet → an even split is the least presumptuous start.
_COLD_START_SHARE: float = 0.5


def damped_media_share(movie_signals: float, series_signals: float) -> float:
    """Return the movie share (0.0–1.0) of a list from raw engagement counts.

    Square-root damping keeps the minority type present without pretending the
    user's history is balanced: the share follows the engagement ratio, but a
    10:1 gap in counts becomes a ~3:1 gap in slots.  Ratios at the extremes are
    preserved exactly — an all-movies history returns 1.0, an even one 0.5.

    Args:
        movie_signals: Positive-signal count for movies (never negative).
        series_signals: Positive-signal count for series (never negative).

    Returns:
        The fraction of slots that should go to movies. ``0.5`` when there is no
        engagement at all (cold start).
    """
    m = math.sqrt(max(0.0, float(movie_signals)))
    s = math.sqrt(max(0.0, float(series_signals)))
    if m + s <= 0.0:
        return _COLD_START_SHARE
    return m / (m + s)


def clamp_share(share: float) -> float:
    """Clamp a movie share into the valid 0.0–1.0 range."""
    return min(1.0, max(0.0, float(share)))


def format_media_share(share: float) -> str:
    """Render a movie share as a human ratio label, e.g. ``0.7208`` → ``"72 : 28"``."""
    movie_pct = int(round(clamp_share(share) * 100))
    return f"{movie_pct} : {100 - movie_pct}"


def split_slots(slots: int, movie_share: float, movies_available: int,
                series_available: int) -> tuple[int, int]:
    """Split ``slots`` between movies and series, refilling from what exists.

    The share sets the target; whichever type can't fill its target gives its
    unused slots to the other, so a short candidate pool never shrinks the list.

    Returns:
        ``(movie_slots, series_slots)``.
    """
    if slots <= 0:
        return 0, 0
    n_movie = int(round(slots * clamp_share(movie_share)))
    n_series = slots - n_movie
    if n_movie > movies_available:
        n_series += n_movie - movies_available
        n_movie = movies_available
    if n_series > series_available:
        n_movie = min(movies_available, n_movie + (n_series - series_available))
        n_series = series_available
    return n_movie, n_series


def mix_media_types(scored: list, slots: int, movie_share: float) -> list:
    """Select ``slots`` candidates honoring ``movie_share``, spread through the list.

    Each type keeps its own score order.  Selection takes the top N of each type
    per :func:`split_slots`, then interleaves the two runs by *quota progress* so
    the minority type is spread through the list rather than dumped at the end
    (7 : 3 reads ``M M S M M S M M S M``, not ``M M M M M M M S S S``).  Ties in
    progress are broken by score, so the stronger type leads.

    Args:
        scored: Candidates already sorted by score, descending.
        slots: How many items the caller wants back.
        movie_share: Fraction of slots to give movies (0.0–1.0).

    Returns:
        Up to ``slots`` candidates. When only one media type is present there is
        nothing to mix and the top ``slots`` are returned unchanged.
    """
    if slots <= 0:
        return []
    movies = [s for s in scored if s.media_type == "movie"]
    series = [s for s in scored if s.media_type == "series"]
    if not movies or not series:
        return scored[:slots]

    n_movie, n_series = split_slots(slots, movie_share, len(movies), len(series))
    m_sel, s_sel = movies[:n_movie], series[:n_series]
    if not m_sel or not s_sel:
        return (m_sel or s_sel)[:slots]

    out: list = []
    mi = si = 0
    while mi < len(m_sel) or si < len(s_sel):
        if si >= len(s_sel):
            out.append(m_sel[mi])
            mi += 1
            continue
        if mi >= len(m_sel):
            out.append(s_sel[si])
            si += 1
            continue
        m_progress = (mi + 1) / len(m_sel)
        s_progress = (si + 1) / len(s_sel)
        if m_progress < s_progress:
            take_movie = True
        elif s_progress < m_progress:
            take_movie = False
        else:  # equally far along their quotas — the stronger match leads
            take_movie = m_sel[mi].score >= s_sel[si].score
        if take_movie:
            out.append(m_sel[mi])
            mi += 1
        else:
            out.append(s_sel[si])
            si += 1
    return out
