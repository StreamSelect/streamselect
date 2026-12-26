"""Discovery view — horizontal shelf browse UI (🧭 Discover chip).

Shelves: Recently Added · Top Rated Movies · Top Rated Series ·
         Featured Actor · Genre shelves · Decade shelves · Collection shelves.

Data comes entirely from raw_data (no TMDb API key needed). Poster images
use the TMDb CDN URLs already embedded in stream_icon / cover fields and
load on-demand through the existing ImageCache.

Zones and groups
----------------
A shelf's zone (pinned / expanded / collapsed) is its state; its group (Pinned,
Your Shelves, Discover's Shelves, Genres, Decades, Provider Categories) is its place
on the page — ``discover_groups``.

Hidden shelves are not added to the layout at all; only restorable via
the Manage dialog.

Lazy-load design
----------------
Cold-start only fetches cards for pinned/expanded shelves (~4–6 queries).
Collapsed shelves are emitted as header-only strips (no card query at all).
When the user expands a collapsed strip, ``_on_expand_requested`` kicks a
``_ShelfCardsWorker`` that fetches the 30 cards for that shelf, then
``_Shelf.set_cards()`` populates the scroll row.  A ``_loaded_shelf_keys``
set prevents double-fetch.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger
from PyQt6 import sip
from PyQt6.QtCore import QPoint, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QStackedWidget,
    QVBoxLayout, QWidget,
)

from streamselect.core.config import Config
from streamselect.core.discovery_engine import ContentCard
from streamselect.gui.discover_browse import _BrowseView
from streamselect.gui.discover_card import card_zoom_slider, clamp_zoom
from streamselect.gui.discover_groups import DEFAULT_EXPANDED, DiscoverGroupsMixin, seed_dashboard_defaults
from streamselect.gui.scroll_into_view import bring_into_view
from streamselect.gui.discover_shelf import _Shelf
from streamselect.gui.discover_tiles import DiscoverTilesMixin, ShelfTile
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.data.discover_shelves import _RECIPE_PREFIX
from streamselect.gui.discover_workers import (
    _LoaderWorker, _SeeAllWorker, _ShelfCardsWorker,
    _ShelfData, _ZoneSnapshot, browse_title_for_key, determine_zone,
    normalize_shelf_config,
)
from streamselect.gui.scoped_filter_box import ScopedFilterBox
from streamselect.gui import icon_utils as _icon_utils, poster_actions
from streamselect.gui import theme as _theme

if TYPE_CHECKING:
    from streamselect.core.database import Database
    from streamselect.core.image_cache import ImageCache


_DEFAULT_EXPANDED = DEFAULT_EXPANDED

_ZONE_PINNED    = "pinned"
_ZONE_EXPANDED  = "expanded"
_ZONE_COLLAPSED = "collapsed"
_STRIPS_PER_TURN = 6      # collapsed strips built per event-loop turn

class DiscoverView(DiscoverGroupsMixin, DiscoverTilesMixin, QWidget):
    """🧭 Discover — horizontal shelf browse view with two-zone layout."""

    playRequested               = pyqtSignal(str)
    channelSelected             = pyqtSignal(str)
    channelContextMenuRequested = pyqtSignal(str, int, int)
    channelMiddleClicked        = pyqtSignal(str)   # channel_id — configured middle-click play
    tmdbEnrichRequested         = pyqtSignal(list)  # channel_ids just rendered → lazy TMDb enrichment
    zoomChanged                 = pyqtSignal()      # after config.discover_zoom moved
    recipeEditRequested         = pyqtSignal(str)   # recipe name — a shelf's ✎ click
    recipeDeleteRequested       = pyqtSignal(str)   # recipe name — confirmed in the shelf menu
    userListDeleteRequested     = pyqtSignal(str)   # list (user category) name — confirmed in the shelf menu
    queueToggleRequested        = pyqtSignal(str)   # channel_id — a card's Watch Later button
    notInterestedToggled        = pyqtSignal(str, bool)  # channel_id, new state — a card's Not interested

    def __init__(self, db: Database, config: Config,
                 image_cache: "ImageCache", parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._config = config
        self._image_cache = image_cache
        self._thread: QThread | None = None
        self._see_all_thread: QThread | None = None
        self._see_all_worker: "_SeeAllWorker | None" = None
        # Lazy-expand state
        self._expand_thread: QThread | None = None
        self._expand_worker: "_ShelfCardsWorker | None" = None
        self._inflight_expand: str | None = None  # shelf_key being fetched right now
        self._expand_queue: list[str] = []         # keys waiting their turn (Manage opens several)
        self._refresh_pending = False              # a refresh asked for while a load ran
        self._loaded = False
        self._active = False  # True between on_activate() and on_deactivate()
        self._shelf_data_cache: dict[str, list[ContentCard]] = {}
        self._loaded_shelf_keys: set[str] = set()  # keys whose cards are fetched
        self._shelf_widgets: dict[str, _Shelf] = {}
        self._shelf_zones: dict[str, str] = {}
        # D2 — collapsed strip buffering to eliminate per-item stutter
        self._pending_collapsed: list[_ShelfData] = []
        self._batch_timer: QTimer | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        vl = QVBoxLayout(self)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        # Header bar — zoom slider (left of stretch) + Manage button (right)
        header_bar = QWidget()
        header_bar.setFixedHeight(36)
        hbl = QHBoxLayout(header_bar)
        hbl.setContentsMargins(8, 4, 8, 4)
        hbl.setSpacing(6)

        # Zoom icon label
        self._zoom_icon_lbl = QLabel()
        _theme.style_fn(self._zoom_icon_lbl, lambda: f"color: {_theme.COLOR_TEXT};")
        _icon_utils.set_label_icon(self._zoom_icon_lbl, "zoom")
        self._zoom_icon_lbl.setToolTip("Resize Discover cards")
        hbl.addWidget(self._zoom_icon_lbl)

        self._zoom_slider = card_zoom_slider(self._config)
        self._zoom_slider.setToolTip("Resize Discover cards")

        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.timeout.connect(self._apply_zoom)
        self._zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)
        hbl.addWidget(self._zoom_slider)

        hbl.addStretch()

        # Shelf filter — a large library has genuinely many collection shelves,
        # so a cutoff only hides things; typing a name makes them navigable.
        # NOT persisted: restored at launch, it would show an almost-empty
        # Discover with no obvious cause, which reads as a broken app.
        self._shelf_filter = ScopedFilterBox("Filter shelves…", debounce_ms=0)
        self._shelf_filter.setFixedWidth(180)
        self._shelf_filter.setToolTip(
            "Show only shelves whose name matches. Clear to show all again."
        )
        self._shelf_filter.filterChanged.connect(self._on_shelf_filter_changed)
        hbl.addWidget(self._shelf_filter)

        self._manage_btn = QPushButton("Manage")
        self._manage_btn.setToolTip("Manage Discover shelves")
        _icon_utils.set_button_icon(self._manage_btn, "manage")
        self._manage_btn.setFlat(True)
        _theme.style_fn(self._manage_btn, lambda: f"QPushButton {{ color: {_theme.COLOR_TEXT}; border: none; font-size: {_theme.FONT_MD}; }}"
            f"QPushButton:hover {{ color: {_theme.COLOR_TEXT}; }}")
        self._manage_btn.clicked.connect(self._open_manage_dialog)
        hbl.addWidget(self._manage_btn)
        vl.addWidget(header_bar)

        # Stacked: 0 = shelves page, 1 = browse page
        self._stack = QStackedWidget()

        # --- Shelves page ---
        shelves_outer = QScrollArea()
        shelves_outer.setWidgetResizable(True)
        shelves_outer.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        shelves_outer.setFrameShape(QScrollArea.Shape.NoFrame)

        self._shelves_inner = QWidget()
        self._shelves_layout = QVBoxLayout(self._shelves_inner)
        self._shelves_layout.setContentsMargins(0, 4, 0, 16)
        self._shelves_layout.setSpacing(8)

        self._loading_lbl = QLabel("Loading…")
        self._loading_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _theme.style_fn(self._loading_lbl, lambda: f"color: {_theme.COLOR_MUTED_2}; font-size: {_theme.FONT_XL}; padding: 20px;")
        self._shelves_layout.addWidget(self._loading_lbl)

        self._build_groups(self._shelves_layout)
        self._shelves_layout.addStretch()

        shelves_outer.setWidget(self._shelves_inner)
        self._page_scroll = shelves_outer
        self._restore_scroll: int | None = None   # the page position a reload returns to
        shelves_outer.verticalScrollBar().rangeChanged.connect(self._return_to_scroll_position)
        self._init_tiles(shelves_outer)
        self._stack.addWidget(shelves_outer)

        self._browse_view = _BrowseView(self._image_cache, self._config)
        self._browse_view.backRequested.connect(self._on_browse_back)
        poster_actions.relay(self._browse_view.card_signals(), self.card_signals())
        self._stack.addWidget(self._browse_view)

        vl.addWidget(self._stack)

    # ---- Zone helpers -------------------------------------------------------

    def _is_first_launch(self) -> bool:
        """True until the first-launch zone defaults have been applied.

        An explicit marker, not "are the zone lists empty". Emptiness stopped
        meaning first-launch the moment the collapsed zone stopped being
        stored — collapsed is the DEFAULT, so a user who had only ever
        collapsed shelves would have four empty lists and every start would
        look like their first, re-expanding the defaults they had put away.
        """
        return not getattr(self._config, "discover_zones_seeded", False)

    def _sanitize_zone_config(self) -> None:
        """Ensure the four zone lists are mutually exclusive and de-duplicated.

        A key that appears in more than one list (e.g. ``pinned`` AND
        ``collapsed``) causes an inconsistent UI render.  The rule is simple:
        the highest-priority zone wins — pinned > expanded > collapsed > hidden.
        Any duplicate occurrence in a lower-priority list is silently removed.

        This runs at ``refresh()`` time, before the snapshot is snapshotted and
        handed to the worker, so the worker always sees a clean state.
        """
        cfg = self._config

        # De-dup each list against itself first (shouldn't happen, but guard it).
        def _dedup(lst: list) -> list:
            seen: set[str] = set()
            result = []
            for k in lst:
                if k not in seen:
                    seen.add(k)
                    result.append(k)
            return result

        cfg.discover_pinned_shelves    = _dedup(cfg.discover_pinned_shelves)
        cfg.discover_expanded_shelves  = _dedup(cfg.discover_expanded_shelves)
        cfg.discover_hidden_shelves    = _dedup(cfg.discover_hidden_shelves)

        # Higher-priority zone wins; remove from lower-priority zones.
        pinned_set   = set(cfg.discover_pinned_shelves)
        expanded_set = set(cfg.discover_expanded_shelves)
        hidden_set   = set(cfg.discover_hidden_shelves)

        # Pinned wins over all others.
        cfg.discover_expanded_shelves  = [k for k in cfg.discover_expanded_shelves
                                          if k not in pinned_set]
        cfg.discover_hidden_shelves    = [k for k in cfg.discover_hidden_shelves
                                          if k not in pinned_set]

        # Collapsed is not sanitised because it is not stored: it is the zone
        # every unlisted key falls through to, so there is nothing to
        # de-duplicate it against.

    def _build_zone_snapshot(self) -> _ZoneSnapshot:
        """Build a thread-safe zone snapshot from the current config.

        Sanitises the config first to ensure the four zone lists are mutually
        exclusive — a key cannot be in both ``pinned`` and ``collapsed``.
        """
        self._sanitize_zone_config()
        cfg = self._config
        return _ZoneSnapshot(
            pinned=frozenset(cfg.discover_pinned_shelves),
            expanded=frozenset(cfg.discover_expanded_shelves),
            collapsed=frozenset(cfg.discover_collapsed_shelves),
            hidden=frozenset(cfg.discover_hidden_shelves),
            collapsed_pins=frozenset(cfg.discover_collapsed_pins),
            default_expanded=frozenset(_DEFAULT_EXPANDED),
            first_launch=self._is_first_launch(),
        )

    def _determine_zone(self, shelf_key: str) -> str:
        """Route a shelf_key to its zone — delegates to the shared helper."""
        cfg = self._config
        return determine_zone(
            shelf_key,
            pinned=frozenset(cfg.discover_pinned_shelves),
            expanded=frozenset(cfg.discover_expanded_shelves),
            collapsed=frozenset(cfg.discover_collapsed_shelves),
            hidden=frozenset(cfg.discover_hidden_shelves),
            default_expanded=_DEFAULT_EXPANDED,
            first_launch=self._is_first_launch(),
        )

    def _on_shelf_filter_changed(self, text: str) -> None:
        """Show only shelves whose title matches *text* (case-insensitive substring).

        Purely a visibility pass over already-built shelf widgets — no re-query,
        no zone changes, nothing persisted. Clearing the box restores every
        shelf to whatever zone it was already in, so filtering can never lose a
        pin or an expansion.

        Args:
            text: The raw filter text; empty/whitespace means "show everything".
        """
        needle = text.strip().casefold()

        # Decide first, apply second. A widget whose parent container is hidden
        # reports isVisible() False no matter what you set on it, so deriving
        # container visibility from its children's isVisible() would latch:
        # once a zone hid, nothing inside it could ever bring it back.
        wanted = {
            shelf: (not needle or needle in getattr(shelf, "_title", "").casefold())
            for shelf in self._shelf_widgets.values()
        }

        for shelf, visible in wanted.items():
            shelf.matches_filter = visible          # its row or its tile (ShelfGroup.relayout)
        for group in self._groups.values():
            group.relayout()
        if needle:
            self._show_filter_matches(wanted)
        else:
            self._update_group_heads()

        if needle and not any(wanted.values()):
            logger.debug("Discover shelf filter {!r} matched nothing", text)

    def _move_shelf(self, shelf_key: str, new_zone: str) -> None:
        """Move a shelf widget to a new zone.

        Pinning opens a shelf and lifts it into Pinned; it can then be collapsed
        in place and stay pinned (``discover_collapsed_pins``). Opening or
        collapsing any other shelf keeps it in its group, at its place.
        """
        shelf = self._shelf_widgets.get(shelf_key)
        if shelf is None:
            return
        old_zone = self._shelf_zones.get(shelf_key)
        if old_zone == new_zone:
            return
        # Opening or collapsing within a group keeps the shelf where it is (a tile
        # opens as a row in its place); a move to another group re-places it.
        same = bool(old_zone) and (self._place_of(shelf_key, old_zone)[0]
                                   is self._place_of(shelf_key, new_zone)[0])
        if old_zone and not same:
            self._remove_from_zone(shelf, old_zone)
        self._shelf_zones[shelf_key] = new_zone
        if shelf_key in self._config.discover_collapsed_pins:     # pinning / unpinning opens it
            self._set_pin_collapsed(shelf_key, False)
        # Pinning opens the shelf.
        is_pinned = (new_zone == _ZONE_PINNED)
        shelf.set_collapsed(new_zone == _ZONE_COLLAPSED)
        if is_pinned:
            # Unconditionally un-collapse — a pinned shelf is always expanded.
            shelf.set_collapsed(False)
        shelf.set_pinned(is_pinned)
        if not same:
            self._add_to_zone(shelf, new_zone)

    def _save_zone_config(self) -> None:
        """Persist the current widget zone map to config.

        Derives the three lists directly from ``_shelf_zones`` — the single
        source of truth for where each widget lives.  This guarantees the lists
        are mutually exclusive (a key appears in exactly one list) and that the
        serialised state matches what is rendered.
        """
        cfg = self._config
        cfg.discover_pinned_shelves    = [k for k, z in self._shelf_zones.items() if z == _ZONE_PINNED]
        cfg.discover_expanded_shelves  = [k for k, z in self._shelf_zones.items() if z == _ZONE_EXPANDED]
        # The collapsed zone is NOT written. It is what determine_zone falls
        # through to, so every key here would resolve to collapsed with no
        # entry at all — and the list grew by one per shelf ever rendered
        # (818 entries, 17% of a user's config file). Only the three zones
        # that deviate from the default carry information.
        cfg.discover_zones_seeded = True
        cfg.save()

    # ---- Shelf signal handlers ----------------------------------------------

    def _flush_if_pending(self, shelf_key: str) -> None:
        """If *shelf_key* is in the D2 pending buffer, flush the whole batch now.

        Pending strips have no widget yet, so any interaction that targets a
        pending key (expand, hide, pin via the Manage dialog) would silently
        no-op without this guard.  Flushing early is safe: the batch builder
        is idempotent and the timer will then find nothing to do when it fires.
        """
        if not self._pending_collapsed:
            return
        is_pending = any(d.shelf_key == shelf_key for d in self._pending_collapsed)
        if not is_pending:
            return
        if self._batch_timer is not None:
            self._batch_timer.stop()
        self._flush_pending_collapsed()

    def _on_pin_requested(self, shelf_key: str) -> None:
        """Pin a shelf — moves it to the pinned zone and ensures cards are loaded.

        ``pin ⟹ expand``: a pinned shelf is always rendered with its full card
        row.  If the shelf was collapsed (header-only), we kick a lazy card fetch
        immediately so the body is populated as soon as the data arrives.
        """
        self._flush_if_pending(shelf_key)
        self._move_shelf(shelf_key, _ZONE_PINNED)
        self._save_zone_config()

        # Ensure content is loaded for the newly-pinned shelf.
        if shelf_key not in self._loaded_shelf_keys:
            if self._inflight_expand != shelf_key:
                self._start_expand_fetch(shelf_key)

    def _on_unpin_requested(self, shelf_key: str) -> None:
        self._move_shelf(shelf_key, _ZONE_EXPANDED)
        self._save_zone_config()

    def _on_collapse_requested(self, shelf_key: str) -> None:
        if self._shelf_zones.get(shelf_key) == _ZONE_PINNED:
            # A pinned shelf collapses in place and stays pinned, like any shelf.
            self._shelf_widgets[shelf_key].set_collapsed(True)
            self._set_pin_collapsed(shelf_key, True)
            return
        self._move_shelf(shelf_key, _ZONE_COLLAPSED)
        self._save_zone_config()

    def _set_pin_collapsed(self, shelf_key: str, collapsed: bool) -> None:
        pins = [k for k in self._config.discover_collapsed_pins if k != shelf_key]
        self._config.discover_collapsed_pins = pins + ([shelf_key] if collapsed else [])
        _cfgsave.save_soon(self)

    def _on_expand_requested(self, shelf_key: str) -> None:
        """Expand a shelf (fetching its cards if not loaded) and scroll it into view. A shelf
        still in the D2 pending buffer is flushed first so ``_move_shelf`` finds it."""
        self._flush_if_pending(shelf_key)
        tile = shelf.tile if (shelf := self._shelf_widgets.get(shelf_key)) is not None else None
        self._focus_keep = (tile.mapTo(self._page_scroll.widget(), QPoint(0, 0)).y()
                            if tile is not None and tile.isVisible() else None)   # the clicked tile stays on screen
        if self._shelf_zones.get(shelf_key) == _ZONE_PINNED:     # a collapsed pin opens in place
            self._shelf_widgets[shelf_key].set_collapsed(False)
            self._set_pin_collapsed(shelf_key, False)
        else:
            # Move the widget to the expanded zone at once so the UI responds
            # instantly; the card row fills in asynchronously if header-only.
            self._move_shelf(shelf_key, _ZONE_EXPANDED)
            self._save_zone_config()
        self._focus_shelf = shelf_key                    # shown again once its cards land
        QTimer.singleShot(0, lambda: self._show_shelf(shelf_key))

        if shelf_key in self._loaded_shelf_keys or self._inflight_expand == shelf_key:
            return              # cards already here, or their fetch is in flight

        # Kick a lazy card fetch for this shelf.
        self._start_expand_fetch(shelf_key)

    def _show_shelf(self, shelf_key: str, tries: int = 5) -> None:
        """Scroll the shelf the user just opened into view, once the layout has placed it."""
        if sip.isdeleted(self) or (shelf := self._shelf_widgets.get(shelf_key)) is None or sip.isdeleted(shelf):
            return
        if not shelf.isVisible() and tries:
            QTimer.singleShot(20, lambda: self._show_shelf(shelf_key, tries - 1))
        bring_into_view(self._page_scroll, shelf, keep=self.__dict__.get("_focus_keep"))

    def _start_expand_fetch(self, shelf_key: str) -> None:
        """Start a background ``_ShelfCardsWorker`` for *shelf_key*.

        Shows a "Loading…" placeholder in the shelf's card row the instant the
        fetch is kicked off — before this, an expanded/pinned header-only shelf
        just sat empty for however long the query took, with no feedback
        (user-reported perf bug — worse before #genre-perf's genre-shelf fix,
        but any shelf fetch deserves visible feedback).
        """
        shelf = self._shelf_widgets.get(shelf_key)
        if self._inflight_expand not in (None, shelf_key):
            # One fetch at a time; the rest wait their turn (opening several from
            # Manage used to cancel all but the last, leaving the others empty).
            if shelf_key not in self._expand_queue:
                self._expand_queue.append(shelf_key)
            if shelf is not None:
                shelf.set_loading()
            return
        self._stop_loader(
            getattr(self, "_expand_worker", None), self._expand_thread
        )
        self._expand_thread = None
        self._expand_worker = None

        self._inflight_expand = shelf_key
        if shelf is not None:
            shelf.set_loading()

        self._expand_thread = QThread()
        self._expand_worker = _ShelfCardsWorker(self._db, self._config, shelf_key, limit=30)
        self._expand_worker.moveToThread(self._expand_thread)
        self._expand_thread.started.connect(self._expand_worker.run)
        self._expand_worker.ready.connect(self._on_expand_cards_ready)
        self._expand_worker.ready.connect(lambda *_: self._expand_thread.quit())
        self._expand_worker.error.connect(self._on_expand_error)
        self._expand_worker.error.connect(lambda *_: self._expand_thread.quit())
        self._expand_thread.start()

    def _next_expand(self) -> None:
        """Start the next waiting shelf fetch, skipping any hidden or loaded since."""
        while self._expand_queue:
            key = self._expand_queue.pop(0)
            if key in self._shelf_widgets and key not in self._loaded_shelf_keys:
                QTimer.singleShot(0, lambda k=key: self._start_expand_fetch(k))
                return

    def _on_loader_cards(self, shelf_key: str, cards: list) -> None:
        """The loader's cards for a shelf it sent open; an open shelf with none
        isn't shown (as before), though its open state is kept for next time."""
        shelf = self._shelf_widgets.get(shelf_key)
        if shelf is not None and not cards:
            self._shelf_widgets.pop(shelf_key)
            self._remove_from_zone(shelf, self._shelf_zones[shelf_key])
            shelf.cancel_pending_build()
            shelf.deleteLater()
            return
        self._fill_shelf(shelf_key, cards)

    def _on_expand_cards_ready(self, shelf_key: str, cards: list) -> None:
        """Called on the main thread when the lazy-expand fetch finishes."""
        self._inflight_expand = None
        self._next_expand()
        self._fill_shelf(shelf_key, cards)

    def _fill_shelf(self, shelf_key: str, cards: list) -> None:
        """Put fetched *cards* into a built shelf: the one path for both fetches."""
        shelf = self._shelf_widgets.get(shelf_key)
        if shelf is None:
            return  # shelf was hidden/removed while we were fetching

        # Populate the shelf with its newly fetched cards (replaces any
        # loading placeholder — see _Shelf.set_cards()); a second delivery (fresh
        # recommendations after the kept ones) replaces the first.
        shelf.set_cards(cards, image_cache=self._image_cache, config=self._config,
                        replace=shelf_key in self._loaded_shelf_keys)
        if shelf_key == "recommended":
            _cfgsave.save_soon(self)        # keeps the answer for next time (recommended_shelf)
        self._shelf_data_cache[shelf_key] = cards
        self._loaded_shelf_keys.add(shelf_key)
        if cards:
            self.tmdbEnrichRequested.emit([c.channel_id for c in cards])

        if shelf_key == self.__dict__.get("_focus_shelf"):
            self._focus_shelf = None                     # once: a later refill never scrolls
            QTimer.singleShot(0, lambda: self._show_shelf(shelf_key))
        # Trigger image loading for the newly visible cards.
        QTimer.singleShot(120, shelf._load_visible)

    def _on_expand_error(self, shelf_key: str, message: str) -> None:
        """Called on the main thread when the lazy-expand fetch fails.

        Renders a visible error row in place of the loading placeholder
        (the project rules async-background-DB-reads rule — never leave a failed load
        looking like a silently-empty shelf). *shelf_key* is deliberately left
        out of ``_loaded_shelf_keys`` so the next expand/pin retries the fetch.
        """
        self._inflight_expand = None
        self._next_expand()
        logger.warning(f"DiscoverView: shelf '{shelf_key}' failed to load: {message}")

        shelf = self._shelf_widgets.get(shelf_key)
        if shelf is None:
            return  # shelf was hidden/removed while we were fetching
        shelf.show_load_error()

    def _on_hide_requested(self, shelf_key: str) -> None:
        # If this shelf is still pending (D2 buffer), remove it from the buffer
        # directly rather than flushing the whole batch just to delete it.
        still_pending = [d for d in self._pending_collapsed if d.shelf_key == shelf_key]
        if still_pending:
            self._pending_collapsed = [
                d for d in self._pending_collapsed if d.shelf_key != shelf_key
            ]
            self._update_group_heads()
            # Persist the hide (in memory at once; write settles via save_soon).
            cfg = self._config
            if shelf_key not in cfg.discover_hidden_shelves:
                cfg.discover_hidden_shelves.append(shelf_key)
            for lst in (cfg.discover_pinned_shelves, cfg.discover_expanded_shelves,
                        cfg.discover_collapsed_shelves):
                if shelf_key in lst:
                    lst.remove(shelf_key)
            _cfgsave.save_soon(self)
            return

        shelf = self._shelf_widgets.pop(shelf_key, None)
        if shelf is None:
            return
        old_zone = self._shelf_zones.pop(shelf_key, None)
        if old_zone:
            self._remove_from_zone(shelf, old_zone)
        self._loaded_shelf_keys.discard(shelf_key)
        shelf.cancel_pending_build()  # PERF-17: stop any in-flight chunked card build
        shelf.deleteLater()
        cfg = self._config
        if shelf_key not in cfg.discover_hidden_shelves:
            cfg.discover_hidden_shelves.append(shelf_key)
        for lst in (cfg.discover_pinned_shelves, cfg.discover_expanded_shelves,
                    cfg.discover_collapsed_shelves):
            if shelf_key in lst:
                lst.remove(shelf_key)
        _cfgsave.save_soon(self)

    def _on_shelf_edit_requested(self, shelf_key: str) -> None:
        """A recipe shelf's ✎ click — re-emit with the ``recipe:`` prefix stripped.

        Only recipe shelves wire ``editRequested`` at all (discover_shelf.py
        only builds the button when ``_is_recipe``), so this is purely a
        namespace strip, not a routing decision.
        """
        if shelf_key.startswith(_RECIPE_PREFIX):
            self.recipeEditRequested.emit(shelf_key[len(_RECIPE_PREFIX):])

    # ---- Load lifecycle -----------------------------------------------------

    def on_activate(self) -> None:
        self._active = True
        if not self._loaded:
            normalize_shelf_config(self._config)
            seed_dashboard_defaults(self._config)
            self.refresh()

    def on_deactivate(self) -> None:
        """Stop ALL background loader threads so none is destroyed mid-run.

        A QThread destroyed while its thread is still running aborts the whole
        process ("QThread: Destroyed while thread is still running" → core dump).
        The shelf loader, the see-all loader, AND the lazy-expand loader must
        all be stopped here — this runs on view-switch (via the host's
        _hide_all_content_views) and on app close (the closeEvent deactivation
        loop).  Cancelling the worker first is what makes quit()/wait() actually
        succeed: the worker loops monopolize the thread event loop, so quit()
        alone never lands.

        Also cancels every live shelf's chunked card-build (PERF-17, an earlier change's
        second adopter) — the mechanism keeps scheduling batches after its
        owner is gone otherwise, same class of bug as the loader threads above.
        """
        self._active = False
        self._stop_loader(getattr(self, "_worker", None), getattr(self, "_thread", None))
        self._stop_loader(getattr(self, "_see_all_worker", None), getattr(self, "_see_all_thread", None))
        self._stop_loader(getattr(self, "_expand_worker", None), getattr(self, "_expand_thread", None))
        self._stop_previews()
        # Clear inflight marker so a re-expand of the same key isn't blocked.
        if hasattr(self, "_inflight_expand"):
            self._inflight_expand = None
        self.__dict__.get("_expand_queue", []).clear()   # same before-init safety as above
        for shelf in self.__dict__.get("_shelf_widgets", {}).values():
            shelf.cancel_pending_build()

    @staticmethod
    def _stop_loader(worker, thread) -> None:
        """Cooperatively cancel *worker*, then quit+wait its *thread*."""
        if worker is not None:
            worker.cancel()
        if thread is not None and thread.isRunning():
            thread.quit()
            if not thread.wait(5000):
                # Cancel bounds run() to the current shelf query, so this should
                # not happen; log rather than terminate() (which risks SQLite
                # corruption mid-query).
                logger.warning("Discover loader thread did not stop within 5s")

    def reload(self) -> None:
        """Force a full reload — used when global filters change.

        Safe whether or not Discover is the view on screen: while inactive
        this only marks the data dirty (``self._loaded = False``) and returns
        — ``on_activate()`` already refreshes on ``not self._loaded``, so the
        real reload happens the next time the user opens Discover, not now.
        ``_refresh_provider_dependent_views()`` calls this on EVERY provider
        mutation, so an unconditional ``refresh()`` here spawned a loader
        thread and built every shelf's cards even with Discover closed — the
        a user's multi-second stalls were sampled with Discover never opened.
        """
        self._loaded = False
        if not self._active:
            return
        self.refresh()

    def refresh(self) -> None:
        if self._thread and self._thread.isRunning():
            self._refresh_pending = True       # run once this load ends, never dropped
            return
        self._refresh_pending = False
        self._expand_queue.clear()
        # A reload (a finished background re-read, a source change) rebuilds the page;
        # it returns to where the user was, not to the top (owner report).
        self._restore_scroll = self._page_scroll.verticalScrollBar().value()
        self._loaded = False
        self._shelf_data_cache.clear()
        self._loaded_shelf_keys.clear()
        self._shelf_widgets.clear()
        self._shelf_zones.clear()
        # Cancel any pending D2 batch timer and clear the buffer.
        if self._batch_timer is not None:
            self._batch_timer.stop()
        self._pending_collapsed.clear()
        self._arrival.clear()
        for group in self._groups.values():
            group.clear()
        self._update_group_heads()

        self._loading_lbl.setVisible(True)
        self._loading_lbl.setText("Loading…")

        zone_snapshot = self._build_zone_snapshot()

        self._thread = QThread()
        self._worker = _LoaderWorker(self._db, self._config, zone_snapshot=zone_snapshot)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.shelfReady.connect(self._on_shelf_ready)
        self._worker.cardsReady.connect(self._on_loader_cards)
        self._worker.finished.connect(self._on_load_finished)
        self._worker.finished.connect(self._thread.quit)
        self._thread.start()

    # ---- Shelf creation helper -----------------------------------------------

    def _create_and_wire_shelf(
        self,
        data: _ShelfData,
        zone: str,
        *,
        collapsed: bool,
    ) -> _Shelf:
        """Create a ``_Shelf`` widget, wire its signals, and register it.

        This is the *single* place a shelf widget is constructed so the wiring
        is never accidentally duplicated between ``_on_shelf_ready`` (eager
        path) and ``_flush_pending_collapsed`` (D2 batch path).

        Callers are responsible for calling ``_add_to_zone`` afterwards.
        """
        if not data.header_only and not data.loading:
            self._shelf_data_cache[data.shelf_key] = data.cards
            self._loaded_shelf_keys.add(data.shelf_key)
            # Feed the just-rendered cards to lazy TMDb enrichment (host chokepoint).
            if data.cards:
                self.tmdbEnrichRequested.emit([c.channel_id for c in data.cards])

        shelf = _Shelf(
            data.title, data.shelf_key, data.cards,
            self._image_cache, self._config,
            pinned=(zone == _ZONE_PINNED), chips=data.chips,
            collapsed=collapsed,
        )
        shelf.seeAllRequested.connect(self._on_see_all)
        shelf.pinRequested.connect(self._on_pin_requested)
        shelf.unpinRequested.connect(self._on_unpin_requested)
        shelf.collapseRequested.connect(self._on_collapse_requested)
        shelf.expandRequested.connect(self._on_expand_requested)
        shelf.hideRequested.connect(self._on_hide_requested)
        shelf.editRequested.connect(self._on_shelf_edit_requested)
        shelf.menuRequested.connect(self._on_shelf_menu_requested)
        shelf.wire(self.card_signals())
        shelf.tile = ShelfTile(shelf, self._image_cache)          # how it shows while collapsed
        shelf.tile.setParent(self)      # an open shelf's tile is in no layout: never a window of its own
        shelf.destroyed.connect(shelf.tile.deleteLater)
        if data.loading:
            shelf.set_loading()             # its cards follow on the loader's cardsReady

        self._shelf_widgets[data.shelf_key] = shelf
        self._shelf_zones[data.shelf_key] = zone
        return shelf

    def _on_shelf_ready(self, data: _ShelfData) -> None:
        if self._loading_lbl.isVisible():
            self._loading_lbl.setVisible(False)

        zone = self._determine_zone(data.shelf_key)
        self._arrival.setdefault(       # its place in its group: the loader's page order
            data.shelf_key, len(self._arrival) if data.rank is None else data.rank)

        if data.header_only:
            # D2 — buffer collapsed strips; build them in one batch after the
            # stream settles so the "counting up" stutter never happens.
            # Restart a debounce timer; when it fires (≈120 ms of silence) the
            # batch builder creates all pending strips in a single relayout pass.
            self._pending_collapsed.append(data)
            self._update_group_heads()  # shows correct count from pending list
            if self._batch_timer is None:
                self._batch_timer = QTimer(self)
                self._batch_timer.setSingleShot(True)
                self._batch_timer.timeout.connect(
                    lambda: self._flush_pending_collapsed(_STRIPS_PER_TURN))
            self._batch_timer.start(120)
            return

        # Full shelf with cards — build and add immediately (these are the few
        # pinned/expanded shelves the user sees first; they must appear right away).
        shelf = self._create_and_wire_shelf(data, zone, collapsed=(zone == _ZONE_COLLAPSED))
        self._add_to_zone(shelf, zone)

    # ---- D2 batch builder ---------------------------------------------------

    def _flush_pending_collapsed(self, limit: int | None = None) -> None:
        """Build buffered collapsed strips (D2): all of them, or *limit* per turn.

        The debounce timer builds *limit* and re-arms for the rest, so the window
        answers between slices: all at once froze it 0.8 s (owner's log,
        2026-12-15). One ``setUpdatesEnabled`` pass per slice; each strip lands
        in its group at the place its arrival order gives it.
        """
        if not self._pending_collapsed:
            return
        n = len(self._pending_collapsed) if limit is None else limit
        pending, self._pending_collapsed = self._pending_collapsed[:n], self._pending_collapsed[n:]

        self._shelves_inner.setUpdatesEnabled(False)
        try:
            for data in pending:
                zone = self._determine_zone(data.shelf_key)
                group, rank = self._place_of(data.shelf_key, zone)
                group.insert(self._create_and_wire_shelf(data, zone, collapsed=True), rank)
        finally:
            self._shelves_inner.setUpdatesEnabled(True)
        self._update_group_heads()      # one heading pass per slice
        if self._pending_collapsed:
            self._batch_timer.start(0)
        elif self.__dict__.pop("_finish_after_strips", False):
            self._on_load_finished()

    def _on_load_finished(self) -> None:
        self._loaded = True
        if self._loading_lbl.isVisible():
            self._loading_lbl.setText("No content found")
        if self._pending_collapsed:     # finish once the last strip is built
            self._finish_after_strips = True
            self._flush_pending_collapsed(_STRIPS_PER_TURN)
            return
        self._update_group_heads()
        self._previews_soon()
        from streamselect.gui.discover_tour import offer_discover_tour
        offer_discover_tour(self)          # the 1.5 layout explained, once per profile
        self._return_to_scroll_position()
        if self._refresh_pending:
            QTimer.singleShot(0, self.refresh)
            return
        QTimer.singleShot(300, self._trigger_image_load_all)

    def _on_shelf_menu_requested(self, shelf_key: str, global_pos) -> None:
        from streamselect.gui.discover_shelf_menu import show_shelf_menu
        show_shelf_menu(self, shelf_key, global_pos)

    def _return_to_scroll_position(self, *_range) -> None:
        """After a reload, back to where the page was, as soon as the page is tall enough
        again (rows and tiles lay out after the load finishes). Done once it is reached."""
        bar = self._page_scroll.verticalScrollBar()
        if self._restore_scroll is None or not self._loaded:
            return
        bar.setValue(self._restore_scroll)
        if bar.value() == self._restore_scroll:
            self._restore_scroll = None

    def _trigger_image_load_all(self) -> None:
        """Fire image loading for all pinned/expanded shelves after zones become visible."""
        for shelf_key, zone in self._shelf_zones.items():
            if zone in (_ZONE_PINNED, _ZONE_EXPANDED):
                shelf = self._shelf_widgets.get(shelf_key)
                if shelf:
                    shelf._load_visible()

    # ---- Browse drill-down --------------------------------------------------

    def _on_see_all(self, shelf_key: str) -> None:
        title = browse_title_for_key(shelf_key)

        preview_cards = self._shelf_data_cache.get(shelf_key, [])
        self._browse_view.load(title, preview_cards)
        self._stack.setCurrentIndex(1)

        if self._see_all_thread and self._see_all_thread.isRunning():
            self._see_all_thread.quit()
            self._see_all_thread.wait(500)

        self._see_all_thread = QThread()
        self._see_all_worker = _SeeAllWorker(self._db, self._config, shelf_key)
        self._see_all_worker.moveToThread(self._see_all_thread)
        self._see_all_thread.started.connect(self._see_all_worker.run)

        def _on_ready(key: str, cards: list) -> None:
            if self._stack.currentIndex() == 1:
                self._browse_view.load(title, cards)
            if cards:
                self.tmdbEnrichRequested.emit([c.channel_id for c in cards])

        self._see_all_worker.ready.connect(_on_ready)
        self._see_all_worker.ready.connect(lambda *_: self._see_all_thread.quit())
        self._see_all_thread.start()

    def _on_browse_back(self) -> None:
        self._stack.setCurrentIndex(0)

    # ---- Zoom slider --------------------------------------------------------

    def _on_zoom_slider_changed(self, value: int) -> None:
        """Restart the debounce timer on every slider tick — apply after 300 ms of silence."""
        self._zoom_timer.start(300)

    def _apply_zoom(self) -> None:
        """Clamp, persist, and rebuild shelves at the new zoom level.

        Rebuilds existing shelves' card rows from ``_shelf_data_cache`` without
        re-querying the database — a pure size change should not reorder content.
        Shelves whose cards haven't been fetched yet (header-only collapsed strips)
        just get their scroll-area height updated when they're next expanded.
        """
        raw = self._zoom_slider.value() / 100.0
        zoom = clamp_zoom(raw)
        if abs(zoom - self._config.discover_zoom) < 0.005:
            return  # no meaningful change

        self._config.discover_zoom = zoom
        _cfgsave.save_soon(self)
        logger.debug(f"Discover zoom changed to {zoom:.2f}")

        # Rebuild each loaded shelf's card row in-place at the new zoom, reusing
        # the shelf's own set_cards(replace=True) — the single card-build path —
        # so the build/wire/size logic is never duplicated here. Header-only /
        # not-yet-fetched strips are skipped; they pick up the zoom on expand.
        for shelf_key, shelf in list(self._shelf_widgets.items()):
            cards = self._shelf_data_cache.get(shelf_key)
            if cards is None:
                continue
            shelf.set_cards(
                cards, image_cache=self._image_cache, config=self._config,
                replace=True,
            )

        # Trigger image loading for visible cards in non-collapsed shelves.
        QTimer.singleShot(120, self._trigger_image_load_all)
        self._browse_view.apply_zoom()
        self.zoomChanged.emit()

    def set_zoom(self, zoom: float) -> None:
        """Change the card size from elsewhere, through the slider's own path."""
        self._zoom_slider.blockSignals(True)
        self._zoom_slider.setValue(round(zoom * 100))
        self._zoom_slider.blockSignals(False)
        self._apply_zoom()

    def pin_shelf(self, shelf_key: str) -> None:
        """Pin a shelf from outside Discover, loaded or not.

        ``_on_pin_requested`` needs the shelf's widget, and ``_save_zone_config``
        rewrites the lists from the widgets it knows about, so before Discover
        has loaded those two would pin nothing and wipe the pins that exist. An
        unloaded Discover takes the key in config and picks it up on next open.
        """
        if shelf_key in self._shelf_widgets:
            self._on_pin_requested(shelf_key)
            return
        cfg = self._config
        for attr in ("discover_expanded_shelves", "discover_collapsed_shelves",
                     "discover_hidden_shelves"):
            setattr(cfg, attr, [k for k in getattr(cfg, attr) if k != shelf_key])
        if shelf_key not in cfg.discover_pinned_shelves:
            cfg.discover_pinned_shelves = [*cfg.discover_pinned_shelves, shelf_key]
        _cfgsave.save_soon(self)
        self.reload()

    def card_signals(self) -> dict:
        """Discover's card actions, by ``poster_actions`` action name."""
        return {"select": self.channelSelected, "play": self.playRequested,
                "middle": self.channelMiddleClicked, "menu": self.channelContextMenuRequested,
                "queue": self.queueToggleRequested, "not_interested": self.notInterestedToggled}

    def on_channel_state(self, channel_id: str, delta: dict) -> None:
        """Bus subscriber (D60): a card's badges (liked, favourite, Watch Later,
        watched) take a change made elsewhere. Only shelves holding the card are
        rebuilt, through the same ``set_cards(replace=True)`` path zoom uses."""
        from dataclasses import replace

        from streamselect.gui.channel_state_bus import row_changes
        for shelf_key, cards in list(self._shelf_data_cache.items()):
            if not any(c.channel_id == channel_id for c in cards):
                continue
            cards = [replace(c, **row_changes(delta, c)) if c.channel_id == channel_id else c
                     for c in cards]
            self._shelf_data_cache[shelf_key] = cards
            if shelf := self._shelf_widgets.get(shelf_key):
                shelf.set_cards(cards, image_cache=self._image_cache, config=self._config, replace=True)
                QTimer.singleShot(120, self._trigger_image_load_all)

    # ---- Manage dialog ------------------------------------------------------

    def _open_manage_dialog(self) -> None:
        from streamselect.gui.discover_filter_dialog import DiscoverManageDialog
        if self._pending_collapsed:
            self._flush_pending_collapsed()      # every shelf has its widget first
        hidden_before = set(self._config.discover_hidden_shelves)
        dlg = DiscoverManageDialog(
            self._db, self._config,
            self._shelf_widgets, self._shelf_zones,
            parent=self,
        )
        dlg.exec()
        if dlg._changed:
            self._apply_zone_config(hidden_before)
