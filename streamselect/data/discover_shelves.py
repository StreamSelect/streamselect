"""Discover's shelf reads: the cards for a shelf key, and the scope every shelf
query takes. Moved out of ``gui/discover_workers.py`` (the data-layer move, E5);
the workers ask ``Data.discover``, which opens the session.

``fetch_cards_for_key(session, config, shelf_key, limit, sk=, fk=, af=, ek=)`` is
the single dispatcher for "the cards for a shelf key": the loader's open shelves,
See all, lazy expand and the tile previews all come through it.
"""

from __future__ import annotations

from streamselect.core.config import Config
from streamselect.core.discovery_engine import ContentCard
from streamselect.core.visibility_resolver import (
    dead_signal_streak_floor as _dead_signal_streak_floor,
)

#: Shelf-key namespaces. Read by the dispatcher here and by browse_title_for_key
#: and SHELF_FAMILIES (gui/discover_workers.py); a constant means a grep for one
#: finds every site (ledger F44).
_GENRE_PREFIX = "genre:"
_DECADE_PREFIX = "decade:"
_YEAR_PREFIX = "year:"           # one year of the current decade (``time_shelf_keys``)

#: The shelf "Your Shelves" leads with (the category picker's preset of that name).
_ACTOR_PREFIX = "actor:"
_USER_CAT_PREFIX = "user_cat:"
_COLLECTION_PREFIX = "collection:"

#: Shelf-key namespace for a saved recipe, mirroring ``user_cat:``.
_RECIPE_PREFIX = "recipe:"

#: Shelf-key namespace for a platform rollup (PLAT-1).  Keyed by the tag VALUE
#: (``platform:Netflix``), so a decomposer rename moves the shelf rather than
#: orphaning the user's pin/zone state under a key nothing produces any more.
_PLATFORM_PREFIX = "platform:"


def fetch_cards_for_key(
    session,
    config: Config,
    shelf_key: str,
    limit: int,
    *,
    sk: dict,
    fk: dict,
    af: dict,
    ek: dict,
) -> list[ContentCard]:
    """Fetch and return the card list for *shelf_key* at the given *limit*.

    This is the *single* dispatcher used by ``_LoaderWorker`` (eager shelves),
    ``_SeeAllWorker`` (browse drill-down), and ``_ShelfCardsWorker``
    (lazy-expand on-demand fetch).

    All four kwargs dicts (``sk``, ``fk``, ``af``, ``ek``) mirror the
    pattern already used throughout the workers — status, filter, adult, and
    provider-exclusion kwargs respectively.  Pass the pre-built dicts from
    the calling worker.

    Returns an empty list for unknown keys.
    """
    from streamselect.data.card_judgments import with_judgments
    return with_judgments(session, _cards_for_key(session, config, shelf_key, limit, sk, fk, af, ek))


def _cards_for_key(session, config, shelf_key, limit, sk, fk, af, ek) -> list[ContentCard]:
    """The shelf's cards (``fetch_cards_for_key`` adds your judgments)."""
    from streamselect.data.discover_queries import (
        get_recently_added, get_top_rated, get_by_genre,
        get_by_decade, get_by_actor, get_by_user_category, get_by_collection,
    )
    from streamselect.data.recommended_shelf import get_recommended

    if shelf_key == "recommended":
        # Takes no sk/fk/af/ek: every exclusion axis comes from
        # preference_engine.recommendation_scope, which is the one place that
        # knows what a recommendation may contain. Passing the shelf kwargs too
        # would be a second, competing answer to the same question.
        return get_recommended(session, config, limit=limit)

    if shelf_key == "recently_added":
        return get_recently_added(session, limit=limit, **sk, **fk, **af, **ek)
    if shelf_key == "top_movies":
        return get_top_rated(session, "movie", limit=limit, **sk, **fk, **af, **ek)
    if shelf_key == "top_series":
        return get_top_rated(session, "series", limit=limit, **sk, **fk, **af, **ek)
    if shelf_key.startswith(_GENRE_PREFIX):
        return get_by_genre(session, shelf_key[len(_GENRE_PREFIX):], limit=limit, **sk, **fk, **af, **ek)
    if shelf_key.startswith(_DECADE_PREFIX):
        return get_by_decade(session, int(shelf_key[len(_DECADE_PREFIX):]), limit=limit, **sk, **fk, **af, **ek)
    if shelf_key.startswith(_YEAR_PREFIX):
        return get_by_decade(session, int(shelf_key[len(_YEAR_PREFIX):]), limit=limit, years=1,
                             **sk, **fk, **af, **ek)
    from streamselect.data.discover_queue_shelf import KEYS as _LIST_KEYS, get_list_cards
    if shelf_key in _LIST_KEYS:
        return get_list_cards(session, config, shelf_key, limit, sk, ek["excluded_provider_ids"])
    if shelf_key.startswith(_ACTOR_PREFIX):
        return get_by_actor(session, shelf_key[len(_ACTOR_PREFIX):], limit=limit, **sk, **fk, **af, **ek)
    if shelf_key.startswith(_USER_CAT_PREFIX):
        cat_name = shelf_key[len(_USER_CAT_PREFIX):]
        return get_by_user_category(session, cat_name, limit=limit, **sk, **fk, **af, **ek)
    if shelf_key.startswith(_COLLECTION_PREFIX):
        return get_by_collection(session, shelf_key[len(_COLLECTION_PREFIX):], limit=limit, **sk, **fk, **af, **ek,
                                 include_live=config.discover_show_live_collections)
    if shelf_key.startswith(_RECIPE_PREFIX):
        return _cards_for_saved_recipe(
            session, config, shelf_key[len(_RECIPE_PREFIX):], limit,
        )
    if shelf_key.startswith(_PLATFORM_PREFIX):
        return _cards_for_platform(
            session, config, shelf_key[len(_PLATFORM_PREFIX):], limit,
        )
    return []


#: Rows fetched per card wanted, before ``_dedup_cards`` collapses versions —
#: the same multiplier every ``discovery_engine`` shelf uses, for the same
#: reason: a platform whose newest rows are six qualities of one film must
#: still fill a strip.
_PLATFORM_OVERFETCH = 5


def _cards_for_saved_recipe(session, config: Config, name: str,
                            limit: int) -> list[ContentCard]:
    """Cards matching the saved recipe called *name*.

    The query itself is :func:`cards_for_facets` — see there for why a facet
    shelf never goes through the ``sk``/``fk``/``af``/``ek`` kwargs.

    Args:
        session: Open DB session.
        config: The application Config (holds ``saved_recipes``).
        name: The recipe's name, from the shelf key.
        limit: Card cap.

    Returns:
        Matching cards, or an empty list when the recipe no longer exists.
    """
    recipe = next(
        (r for r in (getattr(config, "saved_recipes", None) or [])
         if isinstance(r, dict) and r.get("name") == name),
        None,
    )
    if recipe is None:
        return []

    includes = {k: set(v) for k, v in (recipe.get("includes") or {}).items() if v}
    excludes = {k: set(v) for k, v in (recipe.get("excludes") or {}).items() if v}
    search = (recipe.get("search") or "").strip()
    category = recipe.get("category") or None
    if not (includes or excludes or search or category):
        return []

    return cards_for_facets(session, config, includes, excludes, limit,
                            search_text=search or None, category=category)


def cards_for_facets(session, config: Config,
                     includes: dict, excludes: "dict | None", limit: int, *,
                     media_types: "tuple[str, ...] | None" = None,
                     newest_first: bool = False,
                     collapse_variants: bool = True,
                     search_text: "str | None" = None,
                     category: "str | None" = None) -> list[ContentCard]:
    """THE facet→cards path: one helper, every facet-shaped shelf.

    A saved recipe and a platform shelf are the same question with different
    facets — ``includes={"platform": {"Netflix"}}`` IS a platform shelf — so a
    second query assembled beside this one would drift the first time either
    changed. That is the bug the recipe shelf was written to avoid on the Recipe
    view, and it applies just as much between two shelves.

    Deliberately NOT routed through the ``sk``/``fk``/``af``/``ek`` kwargs the
    genre/decade shelves use. The call that already answers a facet query is
    ``TagRepository.sample_channels_by_tag_facets`` — the same one the Recipe
    view's own results shelf makes, which is what guarantees a recipe shows the
    SAME titles on both screens. Its exclusion sets come from
    ``filter_utils.global_exclusion_sets``, including the excluded-user-category
    axis the shelf kwargs fold into ``excluded_prefixes`` and cannot express
    separately.

    Args:
        session: Open DB session.
        config: The application Config (the Global Exclusions source).
        includes: Facet → allowed values; a channel must match every facet.
        excludes: Facet → forbidden values, or ``None``.
        limit: Row cap handed to the sampler.
        media_types: Optional ``media_type`` whitelist — ``("movie", "series")``
            for a VOD-only shelf, ``None`` (default) for every type.
        newest_first: Order by ``detected_added`` desc (DB-4, indexed) instead
            of alphabetically by clean title.
        collapse_variants: Collapse same-``content_key`` rows in SQL (default —
            what the recipe shelf wants). ``False`` returns every version, for a
            caller that elects a representative in Python first.
        search_text: A saved search's words, queried live.
        category: A saved search's exact provider category, queried live.

    Returns:
        Matching cards; empty when nothing matches.
    """
    from streamselect.core.filter_utils import tag_query_scope
    from streamselect.core.repositories import RepositoryFactory

    repos = RepositoryFactory(session)
    return repos.tags.sample_channels_by_tag_facets(
        includes=includes,
        excludes=excludes,
        # NOT ``or None``. The sampler applies EVERY global-exclusion axis
        # inside a block gated on ``excluded_provider_ids is not None``, so
        # passing None when no source happens to be hidden silently disables
        # the prefix, category, content-type and keyword exclusions too. An
        # empty list is the correct "nothing hidden" value, and is what the
        # Recipe view passes.
        excluded_provider_ids=repos.providers.get_hidden_provider_ids(),
        **tag_query_scope(config),
        limit=limit,
        collapse_variants=collapse_variants,
        media_types=media_types,
        newest_first=newest_first,
        search_text=search_text,
        category=category,
    )


def _cards_for_platform(session, config: Config, value: str,
                        limit: int) -> list[ContentCard]:
    """Cards for the platform shelf named *value* (PLAT-1).

    VOD only (user report, Q2: Discover is the VOD surface — a live football feed on a
    Netflix film strip answers a different question), newest first, one card per
    title.

    Version collapse happens in Python rather than in the sampler's SQL, because
    that is what gives ``platform_shelves.representative_version`` — the VP-1
    seam — a list to choose from. Over-fetch, elect, collapse, slice: the same
    shape ``discovery_engine``'s own shelves use.

    Args:
        session: Open DB session.
        config: The application Config.
        value: The platform tag value from the shelf key ("Netflix").
        limit: Cards wanted on the strip.

    Returns:
        Up to *limit* cards, one per ``content_key``.
    """
    from streamselect.core.discovery_engine import _dedup_cards
    from streamselect.core.platform_shelves import (
        PLATFORM_SHELF_MEDIA_TYPES, representative_version,
    )

    cards = cards_for_facets(
        session, config, {"platform": {value}}, None,
        limit * _PLATFORM_OVERFETCH,
        media_types=PLATFORM_SHELF_MEDIA_TYPES,
        newest_first=True,
        collapse_variants=False,
    )
    return _dedup_cards(representative_version(cards))[:limit]


def scope_kwargs(session, config) -> tuple[dict, dict, dict]:
    """The scoping kwargs every Discover shelf query takes: ``(fk, af, ek)``.

    fk: prefix / user-category / content-type / keyword exclusions (paused-aware);
    af: the adult filter; ek: hidden (inactive + expired) sources and the
    dead-signal floor. The one builder for the loader, See-all, lazy-expand and
    the tile previews (it was three hand-copied blocks).
    """
    from streamselect.data.discover_queries import build_adult_filter
    from streamselect.core.filter_utils import (
        get_active_category_filter, get_excluded_prefixes, keyword_exclusion_list, global_exclusion_sets,
    )
    from streamselect.core.repositories import RepositoryFactory
    from streamselect.data.tag_exclusions import excluded_tag_content_types
    cat_excluded, include_uncategorized = get_active_category_filter(config)
    all_excl = list(set(cat_excluded or []) | get_excluded_prefixes(config))
    _, excluded_user_categories, _, _ = global_exclusion_sets(config)
    fk = {"excluded_prefixes": all_excl or None,
          "excluded_categories": excluded_user_categories or None,
          "include_uncategorized": include_uncategorized,
          "excluded_content_types": excluded_tag_content_types(config) or None,
          "excluded_keywords": keyword_exclusion_list(config) or None}
    adult_mode, force_adult_ids = build_adult_filter(session, config)
    af = {"adult_mode": adult_mode, "force_adult_provider_ids": force_adult_ids or None}
    ek = {"excluded_provider_ids": RepositoryFactory(session).providers.get_hidden_provider_ids() or None,
          "dead_signal_streak_floor": _dead_signal_streak_floor(config)}
    return fk, af, ek

def status_kwargs(session) -> dict:
    """``sk``: the user's favourite, queued, watched and liked ids and progress,
    which every shelf marks its cards with."""
    from streamselect.data.discover_queries import build_status_sets
    ss = build_status_sets(session)
    return {"fav_ids": ss.fav_ids, "queue_ids": ss.queue_ids,
            "watched_ids": ss.watched_ids, "liked_ids": ss.liked_ids,
            "progress_map": ss.progress_map}
