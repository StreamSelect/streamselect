"""Preference engine — attribute-weighted scoring from user ratings.

Level 1: structured attributes (genre, director, cast) from MetadataDB.
Level 2: TF-IDF plot keywords extracted from MetadataDB.plot.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field


from streamselect.core.filter_utils import normalize_genre
from streamselect.core.preference_ranking import (
    PEOPLE_DIVERSITY_DECAY,
)
from streamselect.core.media_mix import MEDIA_MIX_AUTOMATIC


# A single performer/director appearing in one liked title is noise, not taste:
# an actor must show up across at least this many rated/favorited items before it
# carries any weight, so the recommendations never become "all about" one face.
ACTOR_MIN_SUPPORT: int = 2
# Per-item actor contribution — deliberately small ("just an indication"): genre and
# director are the load-bearing signals; a matched cast member only nudges.
ACTOR_WEIGHT: float = 0.35


# Per-field multipliers applied when a signal is accumulated (genre/director/actor)
# or when a candidate's field is scored (keyword). Genre is the reference unit at
# 1.0; a director match is worth more than a genre match, a cast match much less.
GENRE_WEIGHT: float = 1.0
DIRECTOR_WEIGHT: float = 1.5
KEYWORD_WEIGHT: float = 0.4

# Impression decay — every time an item is shown, its score is knocked down by
# this fraction, never below IMPRESSION_DECAY_FLOOR of the original.
IMPRESSION_DECAY: float = 0.04
IMPRESSION_DECAY_FLOOR: float = 0.4

# How many already-liked items may occupy the capped list; the rest of the slots
# go to fresh discoveries.
LIKED_CAP: int = 3


@dataclass(frozen=True)
class RecScoringSettings:
    """User-tunable dials for the recommendation scorer.

    Every field defaults to the module constant it steers, so the bare
    ``RecScoringSettings()`` reproduces the shipped behavior exactly — the panel
    is for steering, not required setup. Frozen and passed by parameter: there is
    no global mutable scoring state.

    Attributes:
        genre_weight: Multiplier on genre affinity accumulated from a signal.
        director_weight: Multiplier on director affinity.
        actor_weight: Multiplier on cast affinity ("just an indication").
        keyword_weight: Multiplier on the plot-keyword field when scoring.
        actor_min_support: How many rated/favorited titles a performer must appear
            in before carrying any weight (corroboration gate).
        people_diversity_decay: Per prior appearance knock-down applied by the
            within-generation people-diversity re-rank (1.0 = no spreading).
        impression_decay: Score reduction per recorded impression.
        liked_cap: Maximum already-liked items in the returned list.
        media_mix: ``None`` (rank order stands — the bare-engine default), the
            string ``"automatic"`` (√-damped share of the user's engagement), or
            an explicit movie share in 0.0–1.0.
    """

    genre_weight:           float = GENRE_WEIGHT
    director_weight:        float = DIRECTOR_WEIGHT
    actor_weight:           float = ACTOR_WEIGHT
    keyword_weight:         float = KEYWORD_WEIGHT
    actor_min_support:      int   = ACTOR_MIN_SUPPORT
    people_diversity_decay: float = PEOPLE_DIVERSITY_DECAY
    impression_decay:       float = IMPRESSION_DECAY
    liked_cap:              int   = LIKED_CAP
    media_mix: str | float | None = None

    @classmethod
    def from_config(cls, config) -> "RecScoringSettings":
        """Build settings from the user's config, falling back to the defaults.

        Every ``rec_*`` config field is ``None`` until the user actually moves a
        dial, so an untouched config yields the shipped defaults and a later
        change to a default flows through automatically. The one inversion is the
        media mix: ``rec_media_mix = None`` means **Automatic** (the app default),
        while a float is the user's explicit movie share.
        """
        defaults = cls()

        def _dial(name: str, default):
            value = getattr(config, name, None)
            return default if value is None else value

        raw_mix = getattr(config, "rec_media_mix", None)
        return cls(
            genre_weight=float(_dial("rec_weight_genre", defaults.genre_weight)),
            director_weight=float(_dial("rec_weight_director", defaults.director_weight)),
            actor_weight=float(_dial("rec_weight_actor", defaults.actor_weight)),
            keyword_weight=float(_dial("rec_weight_keyword", defaults.keyword_weight)),
            actor_min_support=int(_dial("rec_actor_min_support", defaults.actor_min_support)),
            people_diversity_decay=float(
                _dial("rec_people_diversity_decay", defaults.people_diversity_decay)
            ),
            impression_decay=float(_dial("rec_impression_decay", defaults.impression_decay)),
            liked_cap=int(_dial("rec_liked_cap", defaults.liked_cap)),
            media_mix=MEDIA_MIX_AUTOMATIC if raw_mix is None else float(raw_mix),
        )


# The shipped dials — used whenever a caller passes no settings.
DEFAULT_REC_SETTINGS: RecScoringSettings = RecScoringSettings()


@dataclass
class AttributeWeights:
    """Accumulated preference signal from rated content."""
    genres:    dict[str, float] = field(default_factory=dict)
    directors: dict[str, float] = field(default_factory=dict)
    actors:    dict[str, float] = field(default_factory=dict)
    keywords:  dict[str, float] = field(default_factory=dict)
    rated_count:    int = 0
    liked_count:    int = 0
    disliked_count: int = 0

    def is_empty(self) -> bool:
        return self.rated_count == 0

    def top(self, attr: str, n: int = 10) -> list[tuple[str, float]]:
        """Return top-n entries by absolute weight for the named attribute dict."""
        d: dict[str, float] = getattr(self, attr, {})
        return sorted(d.items(), key=lambda kv: abs(kv[1]), reverse=True)[:n]


@dataclass
class ScoredChannel:
    """A candidate recommendation with its computed match score."""
    channel_id:        str
    channel_name:      str
    media_type:        str
    score:             float
    matching_genres:   list[str]
    matching_keywords: list[str]
    director:          str | None
    poster_url:        str | None
    reason:            str          # e.g. "Action, Nolan, +heist"
    already_liked:     bool = False  # user has given this a thumbs-up
    metadata_rating:   float | None = None  # TMDb/OMDb score (0–10)
    rec_shown_count:   int = 0       # total impression count (for tooltip + decay)
    variant_count:     int = 0       # how many source/language copies collapsed into this entry
    # Ingestion-computed display fields — read at render (never re-parse the name).
    detected_title:    str = ""
    detected_region:   str = ""
    detected_quality:  str = ""
    detected_year:     str = ""
    detected_prefix:   str = ""  # honest audio-language token (e.g. "EN") — NOT the region
    # Liked people (matched actors + director) driving this item's score — read by the
    # within-generation people-diversity re-rank so the same face doesn't fill the list.
    score_people:      tuple[str, ...] = ()

    @property
    def display_title(self) -> str:
        """What a person should SEE — the cleaned title, raw name as fallback.

        ``channel_name`` is the provider's raw string and 94.9% of rows differ
        from their cleaned title. It is the obvious attribute, which is why the
        Preferences dashboard rendered raw strings while the sidebar, scoring
        the same objects from the same call, rendered "The Matrix". One
        definition, on the object, shorter to type than the wrong form.
        """
        return self.detected_title or self.channel_name


def version_score(channel, config) -> int:
    """Score a channel against the user's version preferences (prefix/provider/quality).

    Higher score = better match. Used to pick the preferred variant when multiple
    language/region copies of the same production are candidates.
    """
    score = 0
    if config.preferred_version_prefixes and channel.detected_prefix:
        try:
            idx = config.preferred_version_prefixes.index(channel.detected_prefix)
            score += max(0, 10 - idx)
        except ValueError:
            pass
    if config.preferred_version_provider_ids and channel.provider_id in config.preferred_version_provider_ids:
        try:
            idx = config.preferred_version_provider_ids.index(channel.provider_id)
            score += max(0, 5 - idx)
        except ValueError:
            pass
    if config.preferred_version_quality:
        if config.preferred_version_quality.upper() in channel.name.upper():
            score += 5
    return score


def _title_key(channel) -> str:
    """Collapse key for one channel's title identity (the project rules 'Content identity').

    Mirrors the canonical ``COALESCE(content_key, 'id:' || id)`` grouping used by
    Browse/Discover/Other-Versions: variants that share a stored ``content_key``
    are one title; a row without one stands alone.
    """
    from streamselect.core.content_identity import title_key
    return title_key(getattr(channel, "content_key", None), channel.id)


def _split_names(value: str) -> list[str]:
    """Split a comma, slash, or ampersand-delimited string into individual names."""
    return [v.strip() for v in re.split(r"[,/&]", value) if v.strip()]


def _split_directors(director: str) -> list[str]:
    return _split_names(director)


def _split_genres(genre_value) -> list[str]:
    """Split genres, then canonicalise each one to a single spelling.

    Handles list-of-strings and slash/comma-delimited strings.

    Why the normalisation is HERE
    -----------------------------
    Taste weights are a plain dict keyed on the genre string, so two spellings
    of one genre are two unrelated preferences. A library assembled from
    international providers carries five languages' worth of the same handful
    of genres::

        Drama    many mentions  <-  Drama many · دراما many · Drame many · Dramat many
        Comedy   many mentions  <-  Comedy many · Comédie many · كوميديا many · Komödie many

    Measured on a large library: 743 distinct genre strings collapse to 394,
    and many of many genre mentions (28.6%) sit on a non-canonical key.
    Every one of those scored a structural 0.0 against a preference learned in
    English — the engine considered *Drame* unrelated to *Drama*.

    This function is the one place both sides go through: the weight builder
    (`build_*` / `compute_weights`) and `score_candidates`. Normalising here
    means the write key and the read key cannot disagree, which is the property
    that was actually missing — normalising at only one end would have made it
    worse, not better.

    ``normalize_genre`` is the project's existing canonical helper
    (`filter_utils.py`); the tag layer has always routed through it. This is
    that same chokepoint, finally shared.

    Duplicates are collapsed after normalising, order preserved: a title tagged
    both *Drama* and *Drame* is one Drama, not a double-weighted one.
    """
    if isinstance(genre_value, list):
        result = []
        for g in genre_value:
            result.extend(_split_names(g) if isinstance(g, str) else [])
    elif isinstance(genre_value, str):
        result = _split_names(genre_value)
    else:
        return []

    seen: set[str] = set()
    canonical: list[str] = []
    for genre in result:
        name = normalize_genre(genre)
        if name and name not in seen:
            seen.add(name)
            canonical.append(name)
    return canonical


def _loads(value) -> list | None:
    """Safely deserialize a JSON string or return the value if already a list."""
    if value is None:
        return None
    if isinstance(value, list):
        return value
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return None
