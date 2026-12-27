"""Discover shelf management dialog.

Four sections mirroring the zone model:
  1. Pinned shelves  — drag to move; Unpin / Collapse / Hide
  2. Active shelves  — drag to move; Pin / Collapse / Hide
  3. Collapsed shelves — Pin / Expand / Hide
  4. Hidden shelves  — Restore (the only recovery path)

Global actions: Collapse all / Expand all (pinned shelves immune to Collapse all).

All changes are applied to config immediately on each action; a single "Close"
button dismisses the dialog. DiscoverView.refresh() fires once on close if anything
changed (dlg._changed == True).

Inside every section the rows are grouped by FAMILY (Platforms, Collections,
Genres, ...) from the one table in ``discover_workers.SHELF_FAMILIES``, each
heading foldable so a run of eighteen collections can be passed in one click.
The fold is dialog state only (``discover_manage_folded_families``): it never
touches a zone list, and the Discover strip itself is not grouped at all -- a
platform shelf browses exactly like every other shelf.

Cross-section transfers (Hide, Restore, Pin, etc.) are O(1): one row removed from
the source container, one row added to the destination -- landing under its
family heading, which is created or pruned as that family gains or loses its
last row there. No full-section rebuilds.
A move, Collapse all and Expand all rebuild only the section(s) they change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from streamselect.gui.dialog_chrome import dialog_buttons
from streamselect.core.config import Config
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.discover_workers import SHELF_FAMILY_ORDER, family_of
from streamselect.gui.row_mover import RowMover
from streamselect.gui.side_list import PickerRow, _Row

if TYPE_CHECKING:
    from streamselect.core.database import Database

_ZONE_PINNED    = "pinned"
_ZONE_EXPANDED  = "expanded"
_ZONE_COLLAPSED = "collapsed"
_ZONE_HIDDEN    = "hidden"


def _heading_sheet(sub: bool) -> str:
    """The dialog's ONE heading style -- a zone label, or a family one step down.

    Args:
        sub: True for a family heading nested inside a zone section.

    Returns:
        A stylesheet body composed from the live theme tokens.
    """
    if sub:
        return (f"font-size: {_theme.FONT_MD}; font-weight: bold; "
                f"color: {_theme.COLOR_TEXT}; padding: 4px 0 1px 0;")
    return (f"font-size: {_theme.FONT_LG}; font-weight: bold; "
            f"color: {_theme.COLOR_TEXT}; padding: 6px 0 2px 0;")


def _section_label(text: str, sub: bool = False) -> QLabel:
    """A zone heading, or (``sub=True``) a family heading one step down."""
    lbl = QLabel(text)
    _theme.style_fn(lbl, lambda: _heading_sheet(sub))
    return lbl


def _divider() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    _theme.style_fn(line, lambda: f"color: {_theme.COLOR_BORDER};")
    return line


#: What can be done to a shelf in each zone: (icon role, what it says, the zone it goes to).
_ACTIONS = {
    _ZONE_PINNED: (("unpin", "Unpin", _ZONE_EXPANDED), ("collapse", "Collapse", _ZONE_COLLAPSED),
                   ("hide", "Hide", _ZONE_HIDDEN)),
    _ZONE_EXPANDED: (("pin", "Pin", _ZONE_PINNED), ("collapse", "Collapse", _ZONE_COLLAPSED),
                     ("hide", "Hide", _ZONE_HIDDEN)),
    _ZONE_COLLAPSED: (("pin", "Pin", _ZONE_PINNED), ("expand", "Expand", _ZONE_EXPANDED),
                      ("hide", "Hide", _ZONE_HIDDEN)),
    _ZONE_HIDDEN: (("undo", "Restore", _ZONE_COLLAPSED),),
}


def _discard(widget: QWidget) -> None:
    """Take *widget* out now and delete it. Only taking it out left it alive: a family and
    the mover it owns hold each other."""
    widget.setParent(None)
    widget.deleteLater()


class _FamilyGroup(QWidget):
    """One family's heading plus the rows that belong to it, foldable in place.

    The heading states its count because a disclosure states its count, and the
    fold is what the whole grouping exists for: eighteen collections are passed
    in one click instead of eighteen scroll-lines.  Folding is DIALOG state — it
    writes ``discover_manage_folded_families`` and nothing else, so it never
    moves a shelf between zones and never changes what Discover renders.
    """

    def __init__(self, family: str, folded: bool, on_toggle, on_moved, scroll=None, parent=None) -> None:
        """Build the heading and its (possibly folded) row well.

        Args:
            family: The family label, from ``SHELF_FAMILY_ORDER``.
            folded: Start with the rows hidden.
            on_toggle: Called ``(family, folded)`` when the heading is clicked.
            on_moved: Called with the rows' keys in their new order.
            scroll: The area the rows scroll in.
            parent: Qt parent.
        """
        super().__init__(parent)
        self.family = family
        self._folded = folded
        self._on_toggle = on_toggle

        vl = QVBoxLayout(self)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)

        self.heading = QPushButton()
        self.heading.setFlat(True)
        _theme.style_fn(self.heading, lambda: (
            "QPushButton { border: none; background: transparent; text-align: left; "
            + _heading_sheet(True) + " }"
            f"QPushButton:hover {{ color: {_theme.COLOR_TEXT_HI}; }}"))
        self.heading.clicked.connect(self._toggle)
        vl.addWidget(self.heading)

        self._rows = QWidget()
        #: Moves a row within this family; the dialog says what a move does.
        self.mover = RowMover(self._rows, self.rows, on_moved, scroll)
        rows_vl = QVBoxLayout(self._rows)
        rows_vl.setContentsMargins(12, 0, 0, 0)
        rows_vl.setSpacing(2)
        vl.addWidget(self._rows)
        # Explicit either way: a layout skips a widget only once
        # WA_WState_Hidden is actually set, so the unfolded well is shown just
        # as deliberately as the folded one is hidden.
        self._rows.setVisible(not folded)
        self.sync_heading()

    # ---- rows ---------------------------------------------------------------

    def row_count(self) -> int:
        """How many shelf rows sit under this heading."""
        return self._rows.layout().count()

    def rows(self) -> dict[tuple, _Row]:
        """The drawn rows by key, in order."""
        lay = self._rows.layout()
        return {row.spec.key: row for row in (lay.itemAt(i).widget() for i in range(lay.count()))}

    def add_row(self, row: _Row) -> None:
        """Append *row* under the heading and restate the count."""
        self.mover.wire(row)
        self._rows.layout().addWidget(row)
        self.sync_heading()

    # ---- fold ---------------------------------------------------------------

    def is_folded(self) -> bool:
        """True when the rows are folded away."""
        return self._folded

    def set_folded(self, folded: bool) -> None:
        """Fold or unfold WITHOUT reporting it — for syncing sibling sections."""
        self._folded = folded
        self._rows.setVisible(not folded)
        self.sync_heading()

    def _toggle(self) -> None:
        self.set_folded(not self._folded)
        self._on_toggle(self.family, self._folded)

    def sync_heading(self) -> None:
        """Restate the caret, the label and the count after any row change."""
        count = self.row_count()
        self.heading.setText(f"{self.family} ({count})")
        _icon_utils.set_button_icon(self.heading, "expand" if self._folded else "collapse")
        verb = "Show" if self._folded else "Fold away"
        noun = "shelf" if count == 1 else "shelves"
        self.heading.setToolTip(f"{verb} {self.family} ({count} {noun})")


class DiscoverManageDialog(QDialog):
    """Shelf management: reorder, pin/collapse/hide, restore hidden.

    All changes write to config immediately. DiscoverView should check
    dlg._changed after exec() and call refresh() if True.
    """

    def __init__(self, db: Database, config: Config,
                 shelf_widgets: dict, shelf_zones: dict,
                 parent=None) -> None:
        super().__init__(parent)
        self._db = db
        self._config = config
        self._changed = False

        # Convenience aliases — these ARE the config lists (modified in place)…
        self._pinned    = config.discover_pinned_shelves
        self._expanded  = config.discover_expanded_shelves
        self._hidden    = config.discover_hidden_shelves
        # …except Collapsed, the DEFAULT zone: derived here, never stored. Backing
        # it with discover_collapsed_shelves wrote every unzoned shelf back into
        # config on each open, regrowing the list _retire_collapsed_shelves had
        # emptied (818 of a user's many config lines; ledger F47).
        self._collapsed: list[str] = []

        # Display names from live shelf_widgets (already loaded)
        self._titles: dict[str, str] = {}
        for key, shelf in shelf_widgets.items():
            self._titles[key] = shelf._title_lbl.text().replace("<b>", "").replace("</b>", "")

        # Shelves present in zone map but not yet assigned to a list (first launch)
        for key, zone in shelf_zones.items():
            if (key not in self._pinned and key not in self._expanded
                    and key not in self._collapsed and key not in self._hidden):
                if zone == _ZONE_PINNED:
                    self._pinned.append(key)
                elif zone == _ZONE_EXPANDED:
                    self._expanded.append(key)
                else:
                    self._collapsed.append(key)

        #: zone -> its keys (the config's own lists) and, once built, where its rows are.
        self._lists = {_ZONE_PINNED: self._pinned, _ZONE_EXPANDED: self._expanded,
                       _ZONE_COLLAPSED: self._collapsed, _ZONE_HIDDEN: self._hidden}
        self._containers: dict[str, QWidget] = {}

        # shelf_key → current row widget — enables O(1) cross-section transfers
        self._row_widgets: dict[str, _Row] = {}

        # Family headings the user folded away last time. Filtered against the
        # live table so a renamed family drops its stale fold instead of
        # resurrecting under a label nothing renders any more.
        self._folded_families: set[str] = {
            f for f in config.discover_manage_folded_families
            if f in SHELF_FAMILY_ORDER
        }

        self.setWindowTitle("Manage Discovery Shelves")
        self.setMinimumSize(500, 600)
        self._setup_ui()

    # ---- Helpers ------------------------------------------------------------

    def _commit(self) -> None:
        """Persist current config state and mark dialog as having changes."""
        _cfgsave.save_soon(self)
        self._changed = True

    # ---- UI construction ----------------------------------------------------

    def _setup_ui(self) -> None:
        vl = QVBoxLayout(self)
        vl.setSpacing(8)

        # Global actions
        global_row = QHBoxLayout()
        collapse_all_btn = QPushButton("Collapse all")
        collapse_all_btn.clicked.connect(self._collapse_all)
        expand_all_btn = QPushButton("Expand all")
        expand_all_btn.clicked.connect(self._expand_all)
        for btn in (collapse_all_btn, expand_all_btn):
            _theme.style_fn(btn, lambda: f"QPushButton {{ background: {_theme.COLOR_LINE_DARK}; border: 1px solid {_theme.COLOR_BORDER}; "
                f"border-radius: 3px; color: {_theme.COLOR_TEXT}; padding: 3px 10px; }}"
                f"QPushButton:hover {{ background: {_theme.COLOR_BORDER}; }}")
        global_row.addWidget(collapse_all_btn)
        global_row.addWidget(expand_all_btn)
        global_row.addStretch()
        vl.addLayout(global_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        self._scroll = scroll
        inner_vl = QVBoxLayout(inner)
        inner_vl.setSpacing(4)

        for heading, zone in (("Pinned shelves", _ZONE_PINNED), ("Active shelves", _ZONE_EXPANDED),
                              ("Collapsed shelves", _ZONE_COLLAPSED), ("Hidden shelves", _ZONE_HIDDEN)):
            if zone != _ZONE_PINNED:
                inner_vl.addWidget(_divider())
            inner_vl.addWidget(_section_label(heading))
            self._containers[zone] = self._make_list(inner_vl, zone)
        inner_vl.addStretch()

        scroll.setWidget(inner)
        vl.addWidget(scroll)

        # Close ACCEPTS here, as it always has: the caller reads the exit code
        # to decide whether to re-render the shelves.
        vl.addWidget(dialog_buttons(self, ok="Close", cancel=False))

    def _make_list(self, parent_layout: QVBoxLayout, zone: str) -> QWidget:
        container = QWidget()
        container.setProperty("zone", zone)
        vl = QVBoxLayout(container)
        vl.setContentsMargins(8, 0, 0, 0)
        vl.setSpacing(2)
        self._fill_section(container)
        parent_layout.addWidget(container)
        return container

    def _fill_section(self, container: QWidget) -> None:
        """Build a row for every shelf of *container*'s zone, grouped by family.

        Families render in ``SHELF_FAMILY_ORDER``; WITHIN a family the keys keep
        the order the config list gave them, which is the user's manual order —
        grouping regroups, it never re-sorts.
        """
        zone = container.property("zone")
        by_family: dict[str, list[str]] = {}
        for key in self._lists[zone]:
            by_family.setdefault(family_of(key), []).append(key)
        for family in SHELF_FAMILY_ORDER:
            for key in by_family.get(family, ()):
                self._add_row(container, key)
        self._sync_empty_label(container)

    def _family_group(self, container: QWidget, family: str) -> _FamilyGroup:
        """The container's group for *family*, created in table order if absent.

        Creating on demand is what keeps ``_transfer`` O(1): a row arriving in a
        section that has no heading for its family gets one, inserted at the
        rank the table gives it, without rebuilding a single sibling row.

        Args:
            container: The zone section widget.
            family: A label from ``SHELF_FAMILY_ORDER``.

        Returns:
            The existing or newly inserted group.
        """
        vl = container.layout()
        rank = SHELF_FAMILY_ORDER.index(family)
        insert_at = 0
        for i in range(vl.count()):
            widget = vl.itemAt(i).widget()
            if not isinstance(widget, _FamilyGroup):
                continue
            if widget.family == family:
                return widget
            if SHELF_FAMILY_ORDER.index(widget.family) < rank:
                insert_at = i + 1
        group = _FamilyGroup(family, family in self._folded_families, self._on_family_folded,
                             lambda order: self._on_moved(container.property("zone"), order), self._scroll)
        vl.insertWidget(insert_at, group)
        return group

    def _on_family_folded(self, family: str, folded: bool) -> None:
        """Record a fold and mirror it across the other zone sections.

        Deliberately NOT ``_commit()``: a fold changes nothing Discover renders,
        so it must not set ``_changed`` and trigger a shelf refresh on close.
        """
        if folded:
            self._folded_families.add(family)
        else:
            self._folded_families.discard(family)
        for container in self._containers.values():
            for group in container.findChildren(_FamilyGroup):
                if group.family == family and group.is_folded() != folded:
                    group.set_folded(folded)
        self._config.discover_manage_folded_families = [
            f for f in SHELF_FAMILY_ORDER if f in self._folded_families
        ]
        _cfgsave.save_soon(self)

    # ---- Rows ---------------------------------------------------------------

    def _add_row(self, container: QWidget, key: str) -> None:
        """Draw *key* last under its family heading in *container*."""
        zone, family = container.property("zone"), family_of(key)
        row = _Row(PickerRow(
            key=("shelf", zone, family, key), text=self._titles.get(key, key),
            drag=zone in (_ZONE_PINNED, _ZONE_EXPANDED),
            actions=tuple((role, words) for role, words, _to in _ACTIONS[zone])))
        row.actionClicked.connect(self._on_action)
        self._family_group(container, family).add_row(row)
        self._row_widgets[key] = row

    def _on_action(self, row_key: tuple, role: str) -> None:
        _shelf, zone, _family, key = row_key
        self._transfer(key, zone, next(to for r, _words, to in _ACTIONS[zone] if r == role))

    def _on_moved(self, zone: str, order: list[tuple]) -> None:
        """A shelf was moved within its family; *order* is that family's rows as they now go.
        They share out the places the family already had, so no other family's shelf moves."""
        keys, moving = self._lists[zone], [k[-1] for k in order]
        fresh = iter(moving)
        keys[:] = [next(fresh) if k in moving else k for k in keys]
        focused = next((k for k in moving if self._row_widgets[k].hasFocus()), None)
        self._reload_section(zone)
        if focused is not None:
            self._row_widgets[focused].setFocus()
        self._commit()

    def _transfer(self, key: str, source: str, to: str) -> None:
        """Move a shelf between zones — O(1): one row removed, one row added.

        The row lands under its family heading in the destination, which is
        created if it is that family's first row there and pruned when its last
        row leaves. A key is in one zone only, so it leaves every other list.
        """
        for zone, keys in self._lists.items():
            if key in keys and zone != to:
                keys.remove(key)
        if key not in self._lists[to]:
            self._lists[to].append(key)

        old_row = self._row_widgets.pop(key, None)
        if old_row:
            self._detach_row(old_row)
        self._sync_empty_label(self._containers[source])

        self._add_row(self._containers[to], key)
        self._sync_empty_label(self._containers[to])
        self._commit()

    def _detach_row(self, row: _Row) -> None:
        """Take *row* out of whatever holds it, pruning an emptied family heading.

        A heading with no rows left is noise the user has to read past, so it
        goes with its last row; a heading that still has rows restates its
        count. Both are O(1) — the row's own group and nothing else.

        Args:
            row: The row widget to remove from the layout tree.
        """
        holder = row.parentWidget()
        if holder is not None and holder.layout() is not None:
            holder.layout().removeWidget(row)
        _discard(row)
        group = holder.parentWidget() if holder is not None else None
        if not isinstance(group, _FamilyGroup):
            return
        if group.row_count() == 0:
            section = group.parentWidget()
            if section is not None and section.layout() is not None:
                section.layout().removeWidget(group)
            _discard(group)
        else:
            group.sync_heading()

    # ---- Section helpers ----------------------------------------------------

    def _add_empty_label(self, container: QWidget) -> None:
        empty = QLabel("(none)")
        empty.setObjectName("_empty_placeholder")
        _theme.style_fn(empty, lambda: f"color: {_theme.COLOR_TEXT}; font-size: {_theme.FONT_MD}; padding: 2px 0;")
        container.layout().addWidget(empty)

    def _sync_empty_label(self, container: QWidget) -> None:
        """Show (none) label when no row remains; remove it when rows exist.

        Searches the whole subtree: a row now lives inside its family group
        rather than directly under the section, and a folded group's rows are
        hidden but still present — a folded section is not an empty one.
        """
        has_rows = bool(container.findChildren(_Row))
        placeholder = container.findChild(QLabel, "_empty_placeholder")
        if has_rows and placeholder:
            _discard(placeholder)
        elif not has_rows and not placeholder:
            self._add_empty_label(container)

    def _reload_section(self, zone: str) -> None:
        """Draw a whole zone again: after a move, and for Collapse all and Expand all."""
        container = self._containers[zone]
        vl = container.layout()
        while vl.count():
            item = vl.takeAt(0)
            if item.widget():
                _discard(item.widget())
        self._fill_section(container)

    # ---- Global actions -----------------------------------------------------

    def _collapse_all(self) -> None:
        """Move all expanded shelves to collapsed (pinned are immune)."""
        for key in list(self._expanded):
            self._expanded.remove(key)
            if key not in self._collapsed:
                self._collapsed.append(key)
        self._reload_section(_ZONE_EXPANDED)
        self._reload_section(_ZONE_COLLAPSED)
        self._commit()

    def _expand_all(self) -> None:
        """Move all collapsed shelves to expanded."""
        for key in list(self._collapsed):
            self._collapsed.remove(key)
            if key not in self._expanded:
                self._expanded.append(key)
        self._reload_section(_ZONE_COLLAPSED)
        self._reload_section(_ZONE_EXPANDED)
        self._commit()
