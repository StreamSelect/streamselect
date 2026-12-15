"""Discover view — background loader workers (_ShelfData, _LoaderWorker, _SeeAllWorker).

Module-level shared helpers
----------------------------
``determine_zone(shelf_key, *, pinned, expanded, collapsed, hidden,
                 default_expanded, first_launch) -> str``
    Single source of truth for zone assignment.  Imported by both
    ``_LoaderWorker`` (to decide whether to fetch cards) and
    ``DiscoverView._determine_zone`` (to route incoming shelf data).

The cards for a shelf key come from ``Data.discover`` (the dispatcher,
``fetch_cards_for_key``, is in ``streamselect/data/discover_shelves.py``), for
``_LoaderWorker`` (open shelves), ``_SeeAllWorker`` and ``_ShelfCardsWorker``
(lazy expand).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject, pyqtSignal
from loguru import logger

from streamselect.core.config import Config
from streamselect.core.discovery_engine import ContentCard
from streamselect.data.discover_queue_shelf import KEYS as LIST_KEYS
from streamselect.data.layer import Data
from streamselect.data.discover_shelves import (
    _ACTOR_PREFIX, _COLLECTION_PREFIX, _DECADE_PREFIX, _GENRE_PREFIX, _PLATFORM_PREFIX,
    _RECIPE_PREFIX, _USER_CAT_PREFIX, _YEAR_PREFIX,
)
from streamselect.gui import icons as _icons

if TYPE_CHECKING:
    from streamselect.core.database import Database

_SEE_ALL_LIMIT = 500  # max cards fetched for the "See All" browse grid

# Zone constants (mirrored in discover_view to avoid circular import)
_ZONE_PINNED    = "pinned"
_ZONE_EXPANDED  = "expanded"
_ZONE_COLLAPSED = "collapsed"


# ---------------------------------------------------------------------------
# Shared zone-decision helper  (#2 chokepoint)
# ---------------------------------------------------------------------------

def determine_zone(
    shelf_key: str,
    *,
    pinned: set[str],
    expanded: set[str],
    collapsed: set[str],
    hidden: set[str],
    default_expanded: set[str],
    first_launch: bool,
) -> str:
    """Return the zone string for *shelf_key* given the current config state.

    This is the *single* source of truth used by both the loader worker (to
    decide whether to query cards) and DiscoverView (to route shelf widgets).

    Args:
        shelf_key:        The canonical key (e.g. ``"genre:Action"``).
        pinned:           Keys currently in the pinned zone.
        expanded:         Keys currently in the expanded zone.
        collapsed:        Keys currently in the collapsed zone.
        hidden:           Keys currently hidden (not shown at all).
        default_expanded: Keys that are expanded on first launch.
        first_launch:     True when no zone config exists yet.

    Returns:
        One of ``"pinned"``, ``"expanded"``, or ``"collapsed"``.
        (Hidden keys are filtered out before calling this; the loader skips
        them entirely.)
    """
    if shelf_key in pinned:
        return _ZONE_PINNED
    if shelf_key in expanded:
        return _ZONE_EXPANDED
    if shelf_key in collapsed:
        return _ZONE_COLLAPSED
    # No explicit config → fall back to first-launch defaults.
    if first_launch:
        return _ZONE_EXPANDED if shelf_key in default_expanded else _ZONE_COLLAPSED
    return _ZONE_COLLAPSED


#: Shelf-key namespace -> the plural heading its shelves group under in the
#: manage dialog, in the order that dialog stacks the families (PLAT-2).  ONE
#: table, here beside the namespaces themselves for the reason
#: ``browse_title_for_key`` gives: a namespace added to the dispatcher above and
#: forgotten here is one edit away instead of one file away.  User-authored
#: families lead -- the shelves someone MADE are the ones they came to manage --
#: then the derived namespaces, whose runs are the long ones worth skipping.
SHELF_FAMILIES: tuple[tuple[str, str], ...] = (
    (_USER_CAT_PREFIX, "Your categories"),
    (_RECIPE_PREFIX, "Saved recipes"),
    (_PLATFORM_PREFIX, "Platforms"),
    (_COLLECTION_PREFIX, "Collections"),
    (_GENRE_PREFIX, "Genres"),
    (_DECADE_PREFIX, "Decades"),
    (_YEAR_PREFIX, "Years"),
    (_ACTOR_PREFIX, "Featuring"),
)

#: The family for a key carrying no namespace at all -- the three fixed shelves
#: (``recently_added``, ``top_movies``, ``top_series``).  First in the order
#: because they are the app's own shelves, not a run anyone scrolls past.
FIXED_SHELF_FAMILY = "Discover"

#: Every family label, in the order a grouped list renders them.
SHELF_FAMILY_ORDER: tuple[str, ...] = (
    (FIXED_SHELF_FAMILY,) + tuple(label for _prefix, label in SHELF_FAMILIES)
)


def family_of(shelf_key: str) -> str:
    """The family heading *shelf_key* belongs under.

    Args:
        shelf_key: The canonical shelf key (e.g. ``"platform:Netflix"``).

    Returns:
        A label from :data:`SHELF_FAMILY_ORDER`; :data:`FIXED_SHELF_FAMILY` for
        a key with no namespace of its own.
    """
    for prefix, label in SHELF_FAMILIES:
        if shelf_key.startswith(prefix):
            return label
    return FIXED_SHELF_FAMILY

def browse_title_for_key(shelf_key: str) -> str:
    """The heading the "See all" browse grid shows for *shelf_key*.

    A shelf key is an internal address, and the drill-down needs the name the
    user saw on the strip. That derivation lives here, beside the key
    namespaces themselves, rather than inside ``DiscoverView._on_see_all``,
    so a family added to the dispatcher above and forgotten here is one edit
    away instead of one file away.

    It is also the strip's own title for ``user_cat:`` and ``recipe:``, so the
    heading cannot drift from the shelf (ledger D49): a recipe keeps its ✦.

    Args:
        shelf_key: The canonical shelf key (e.g. ``"genre:Action"``).

    Returns:
        A human-facing heading; the key itself for a namespace with no rule.
    """
    if shelf_key.startswith(_GENRE_PREFIX):
        return shelf_key[len(_GENRE_PREFIX):]
    if shelf_key.startswith(_DECADE_PREFIX):
        return f"{shelf_key[len(_DECADE_PREFIX):]}s"
    if shelf_key.startswith(_YEAR_PREFIX):
        return shelf_key[len(_YEAR_PREFIX):]
    if shelf_key.startswith(_ACTOR_PREFIX):
        return f"Featuring {shelf_key[len(_ACTOR_PREFIX):]}"
    if shelf_key.startswith(_COLLECTION_PREFIX):
        return shelf_key[len(_COLLECTION_PREFIX):]
    if shelf_key.startswith(_PLATFORM_PREFIX):
        return shelf_key[len(_PLATFORM_PREFIX):]
    if shelf_key.startswith(_USER_CAT_PREFIX):
        return shelf_key[len(_USER_CAT_PREFIX):]
    if shelf_key.startswith(_RECIPE_PREFIX):
        return f"{_icons.recipe_icon} {shelf_key[len(_RECIPE_PREFIX):]}"
    return {
        "recently_added": "Recently Added",
        "top_movies": "Top Rated Movies",
        "top_series": "Top Rated Series",
        "recommended": "Recommended for You",
        "watch_alerts": "Watch Alerts",
        "continue_watching": "Continue Watching",
        "up_next": "Up Next",
    }.get(shelf_key, shelf_key)


# ---------------------------------------------------------------------------
# Shelf-config canonicalization  (#4 chokepoint — moved out of DiscoverView
# so its own file, pinned at its code_health_baseline ceiling, had room for
# the PERF-17 chunked-build lifecycle wiring instead)
# ---------------------------------------------------------------------------

def normalize_shelf_config(config: Config) -> None:
    """Canonicalize HTML-entity-encoded genre shelf keys in the persisted config.

    Before bug A was fixed, provider genre strings like "Action &amp; Adventure"
    were stored as-is, creating shelf keys like "genre:Action &amp; Adventure".
    After the fix, get_all_genres() returns canonical "Action & Adventure" which
    produces "genre:Action & Adventure" — a different key.  The two variants
    would both appear in the zone lists, causing the same shelf to show twice.

    Called once by ``DiscoverView.on_activate()`` before the first load, and
    sanitizes all four discover_*_shelves lists by:
      1. Unescaping HTML entities in any "genre:*" key.
      2. De-duplicating while preserving original order (first occurrence wins
         so the user's pinned/expanded/collapsed/order state is kept).

    The config is saved only if any list changed.

    Args:
        config: The application Config to normalize in place.
    """
    import html as _html

    def _clean(key: str) -> str:
        if key.startswith(_GENRE_PREFIX):
            return _GENRE_PREFIX + _html.unescape(key[len(_GENRE_PREFIX):])
        return key

    def _dedup_ordered(lst: list) -> list:
        seen: set = set()
        out: list = []
        for item in lst:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    changed = False
    for attr in ("discover_pinned_shelves", "discover_expanded_shelves",
                 "discover_collapsed_shelves", "discover_hidden_shelves",
                 "discover_shelf_order"):
        raw: list = list(getattr(config, attr, []))
        normalized = _dedup_ordered([_clean(k) for k in raw])
        if normalized != raw:
            setattr(config, attr, normalized)
            changed = True
    if changed:
        logger.debug("DiscoverView: migrated HTML-entity genre keys in shelf config")
        config.save()


# ---------------------------------------------------------------------------
# Data transfer object
# ---------------------------------------------------------------------------

class _ShelfData:
    __slots__ = ("title", "shelf_key", "cards", "is_featured_actor",
                 "is_user_category", "header_only", "chips", "loading", "rank")

    def __init__(self, title: str, shelf_key: str, cards: list[ContentCard],
                 is_featured_actor: bool = False,
                 is_user_category: bool = False,
                 header_only: bool = False, chips: tuple[str, ...] = (),
                 loading: bool = False, rank: int | None = None) -> None:
        self.title = title
        #: An open shelf sent ahead of its cards, which follow on ``cardsReady``.
        self.loading = loading
        #: Its place in the page order, which the arrival order no longer is.
        self.rank = rank
        #: Region codes shown after the title (a collection shelf's regions, Plan 1).
        self.chips = chips
        self.shelf_key = shelf_key
        self.cards = cards
        self.is_featured_actor = is_featured_actor
        self.is_user_category = is_user_category
        self.header_only = header_only


# ---------------------------------------------------------------------------
# Zone snapshot  (plain data; thread-safe to pass from main → worker)
# ---------------------------------------------------------------------------

@dataclass
class _ZoneSnapshot:
    """Immutable snapshot of the zone config passed from DiscoverView to workers."""
    pinned: frozenset[str] = field(default_factory=frozenset)
    expanded: frozenset[str] = field(default_factory=frozenset)
    collapsed: frozenset[str] = field(default_factory=frozenset)
    hidden: frozenset[str] = field(default_factory=frozenset)
    collapsed_pins: frozenset[str] = field(default_factory=frozenset)   # pinned, shown collapsed
    default_expanded: frozenset[str] = field(default_factory=frozenset)
    first_launch: bool = False


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------

class _SeeAllWorker(QObject):
    """Fetch the full item set for a shelf — runs in a background thread."""

    ready = pyqtSignal(str, list)  # (shelf_key, cards)

    def __init__(self, db: Database, config: Config, shelf_key: str) -> None:
        super().__init__()
        self._db = db
        self._config = config
        self._shelf_key = shelf_key
        self._cancelled = False

    def cancel(self) -> None:
        """Request cancellation — suppresses the ``ready`` emit into a torn-down view."""
        self._cancelled = True

    def run(self) -> None:
        try:
            cards = Data(self._db).discover.cards(self._config, self._shelf_key, _SEE_ALL_LIMIT)
        except Exception:
            logger.exception("SeeAllWorker error for %s", self._shelf_key)
            cards = []
        if not self._cancelled:
            self.ready.emit(self._shelf_key, cards)


class _ShelfCardsWorker(QObject):
    """Fetch cards for a single collapsed shelf on lazy-expand.

    Emits ``ready(shelf_key, cards)`` on success — *cards* may legitimately be
    an empty list (a shelf with nothing matching after filters).  Emits
    ``error(shelf_key, message)`` when the query itself raised, so the view can
    render a distinct error row instead of a silently-empty shelf (never
    conflate "genuinely empty" with "the fetch failed" — the project rules's
    async-background-DB-reads rule).
    """

    ready = pyqtSignal(str, list)  # (shelf_key, cards)
    error = pyqtSignal(str, str)   # (shelf_key, message)

    def __init__(self, db: Database, config: Config, shelf_key: str,
                 limit: int = 30) -> None:
        super().__init__()
        self._db = db
        self._config = config
        self._shelf_key = shelf_key
        self._limit = limit
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        cards: list | None = None
        error_message: str | None = None
        try:
            cards = Data(self._db).discover.cards(self._config, self._shelf_key, self._limit)
        except Exception as exc:
            logger.exception("ShelfCardsWorker error for %s", self._shelf_key)
            error_message = str(exc) or exc.__class__.__name__
        if self._cancelled:
            return
        if cards is not None:
            self.ready.emit(self._shelf_key, cards)
        else:
            self.error.emit(self._shelf_key, error_message or "Unknown error")


class _LoaderWorker(QObject):
    shelfReady = pyqtSignal(object)   # _ShelfData
    cardsReady = pyqtSignal(str, list)  # (shelf_key, cards) for a shelf sent loading
    finished   = pyqtSignal()

    def __init__(self, db: Database, config: Config,
                 zone_snapshot: _ZoneSnapshot) -> None:
        super().__init__()
        self._db = db
        self._config = config
        self._zone_snapshot = zone_snapshot
        self._cancelled = False

    def cancel(self) -> None:
        """Request cooperative cancellation.

        ``run()`` is a long loop over every genre/decade and monopolizes the
        thread's event loop, so ``QThread.quit()`` cannot interrupt it. Setting
        this flag lets ``run()`` bail out between shelf queries so the thread
        actually stops (and isn't destroyed mid-run on close — which aborts).
        """
        self._cancelled = True

    def run(self) -> None:
        discover = Data(self._db).discover
        try:
            scope = discover.scope(self._config)
            _excl_ids = scope[3]["excluded_provider_ids"]

            excluded_user_cats = list(getattr(
                self._config, "global_filter_excluded_user_categories", []
            ))

            # Required (ledger F48): the old None fallback guessed "first launch"
            # from four empty lists — the inference an earlier change replaced with the
            # explicit discover_zones_seeded marker.
            zs = self._zone_snapshot

            hidden = zs.hidden

            def _zone(key: str) -> str:
                return determine_zone(
                    key,
                    pinned=zs.pinned,
                    expanded=zs.expanded,
                    collapsed=zs.collapsed,
                    hidden=zs.hidden,
                    default_expanded=zs.default_expanded,
                    first_launch=zs.first_launch,
                )

            def emit(data: _ShelfData) -> None:
                # header_only shelves always emit (they carry no cards — that's the point).
                # Card-bearing shelves skip if empty.
                if data.shelf_key not in hidden and (data.header_only or data.loading or data.cards):
                    self.shelfReady.emit(data)

            # The page first, its posters after: every shelf goes out as soon as
            # its NAME is known, in page order, and an open one follows with its
            # cards (``fill``). Recommended, the slowest query by far (~5 s on a
            # large library), fills last, so nothing waits behind it.
            ranks = iter(range(1_000_000))
            to_fill: list[str] = []
            prefetched: dict[str, list] = {}

            def shelf(key: str, title: str, **kw) -> None:
                """One shelf, in page order: open (cards to follow) or just its header."""
                rank = next(ranks)
                if key in hidden:
                    return
                zone = _zone(key)
                if zone in (_ZONE_PINNED, _ZONE_EXPANDED) and key not in zs.collapsed_pins:
                    emit(_ShelfData(title, key, [], loading=True, rank=rank, **kw))
                    if zone == _ZONE_PINNED and key != "recommended":
                        fill([key])               # the top of the page: at once
                    else:
                        to_fill.append(key)
                else:
                    emit(_ShelfData(title, key, [], header_only=True, rank=rank, **kw))

            def fill(keys: list[str]) -> bool:
                """Send the cards of the open shelves in *keys*; False once cancelled."""
                while keys:
                    if self._cancelled:
                        return False
                    key = keys.pop(0)
                    cards = prefetched.pop(key, None)
                    self.cardsReady.emit(key, cards if cards is not None
                                         else discover.cards(self._config, key, 30, scope))
                return True

            # The order is the page's (design "Discover as Your Dashboard"): the
            # user's lists, Discover's own one-of-a-kind shelves, every genre,
            # this decade a year at a time then the decades, the provider's
            # folders. Pinned shelves come out of each group to the top (the view).
            # Your lists open on Watch Alerts, Continue Watching and Up Next (design
            # "Opening on Your Lists", HQ3), then Recommended and your category lists.
            # A row with nothing in it is not drawn (HQ11): its cards are read
            # here, and kept for ``fill`` so they are not read twice.
            for key in LIST_KEYS:
                if self._cancelled:
                    return
                if key not in hidden and (cards := discover.cards(self._config, key, 30, scope)):
                    prefetched[key] = cards
                    shelf(key, browse_title_for_key(key))
            user_cats = discover.user_lists(excluded_user_cats)
            lists = [("recommended", False),
                     *((f"{_USER_CAT_PREFIX}{c['name']}", True) for c in user_cats)]
            for key, is_cat in lists:
                if self._cancelled:
                    return
                shelf(key, browse_title_for_key(key), is_user_category=is_cat)

            # Saved recipes: a recipe's ``show_in_discover`` (default True) is
            # its master switch — OFF skips the shelf entirely, never even as a
            # header. The ✦ in the title keeps a recipe and a same-named list apart.
            for recipe in (getattr(self._config, "saved_recipes", None) or []):
                name = (recipe.get("name") or "").strip() if isinstance(recipe, dict) else ""
                if self._cancelled:
                    return
                if name and recipe.get("show_in_discover", True):
                    shelf(f"{_RECIPE_PREFIX}{name}", browse_title_for_key(f"{_RECIPE_PREFIX}{name}"))

            for key in ("recently_added", "top_movies", "top_series"):
                if self._cancelled:
                    return
                shelf(key, browse_title_for_key(key))

            # Featured actor: the title IS the actor's name, which only the
            # fetch finds, so it keeps its place and comes after the first fill.
            actor_rank = next(ranks)
            rec_waits = "recommended" in to_fill
            first = [k for k in to_fill if k != "recommended"]
            to_fill[:] = []
            if rec_waits:
                # Recommendations kept from last time: still current, they fill
                # with the rest (instant); otherwise they show now and the fresh
                # ones replace them at the end (recommended_shelf).
                current, kept = discover.kept_recommendations(self._config)
                if kept:
                    self.cardsReady.emit("recommended", kept)
                rec_waits = rec_waits and not (current and kept)

            # Platform shelves (PLAT-1): a platform earns a shelf once enough
            # DISTINCT TITLES carry its tag — the floor is a setting. ONE
            # aggregate query decides all of them; never a count per value.
            for _value, _titles in discover.platform_shelves(self._config, _excl_ids):
                if self._cancelled:
                    return
                shelf(f"{_PLATFORM_PREFIX}{_value}", _value)
            if not fill(first + to_fill):
                return
            actor, cards = discover.featured_actor(self._config, scope)
            if actor:
                emit(_ShelfData(f"Featured: {actor}", f"{_ACTOR_PREFIX}{actor}", cards,
                                is_featured_actor=True, rank=actor_rank))

            for genre in discover.genres(scope, min_count=10):
                if self._cancelled:
                    return
                shelf(f"{_GENRE_PREFIX}{genre}", genre)

            for key in discover.time_shelf_keys(scope, date.today()):
                if self._cancelled:
                    return
                shelf(key, browse_title_for_key(key))

            # Collection shelves — the provider's own folders, above the
            # min-member floor applied inside get_all_collections().
            for coll in discover.collections(
                scope, include_live=bool(self._config.discover_show_live_collections)):
                if self._cancelled:
                    return
                shelf(f"{_COLLECTION_PREFIX}{coll.key}", coll.title, chips=coll.regions)
            if not fill(to_fill + (["recommended"] if rec_waits else [])):
                return

        except Exception:
            logger.exception("DiscoverView loader error")
        finally:
            # In finally so a cancel-triggered early return still fires it —
            # the thread's started→run slot returns, letting QThread.quit() take
            # effect (the finished→quit connection) so on_deactivate's wait()
            # succeeds instead of timing out on a still-running thread.
            self.finished.emit()
