"""The Guide's Always On tab: channels that play one show, actor or theme all day.

``_EpgAlwaysOnMixin`` is mixed into ``EpgView``. The channels are read once each time the
tab opens; searching, sorting and choosing groups work on what was read. What the tab
remembers is in ``epg_filter_state``.
"""

from __future__ import annotations

from loguru import logger
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QActionGroup
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from streamselect.core.always_on import EVERY, NAME, NOT_GROUPED, RECENT, SIZE, WATCHED, arrange, by_group
from streamselect.core.guide_hidden import GuideHidden
from streamselect.core.search_history import GUIDE as _GUIDE_SEARCHES
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import search_history_list as _search_history
from streamselect.gui import theme as _theme
from streamselect.gui.always_on_list import AlwaysOnList, GroupPicker, loop_rows
from streamselect.gui.epg_regions_mixin import NARROW_PX
from streamselect.gui.guide_rows import HEADER, GuideRow
from streamselect.gui.region_picker import Region
from streamselect.gui.scoped_filter_box import ScopedFilterBox

_ORDER, _GROUPS = "always_on_sort", "always_on_groups"
_HIDDEN, _SHUT = "always_on_hidden_groups", "always_on_collapsed_groups"
_LIST_COLLAPSED = "always_on_list_collapsed"
_ORDER_LABELS = ((WATCHED, "Most watched"), (RECENT, "Last watched"), (NAME, "A to Z"))
_GROUP_LABELS = ((WATCHED, "Most watched first"), (SIZE, "Biggest first"), (NAME, "A to Z"),
                 (NOT_GROUPED, "Not grouped"))


class _EpgAlwaysOnMixin:
    """See the module docstring."""

    def _build_always_on_tab(self) -> None:
        self._loop_groups: list = []            # core.always_on.LoopGroup, as read
        self._loops_opened: set[tuple] = set()
        self._only_group = ""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 8)
        layout.setSpacing(8)
        top = QHBoxLayout()
        box = self.always_on_search = ScopedFilterBox("Search channels that are always on…")
        box.setFixedWidth(270)
        box.setToolTip("Finds a show, an actor, a channel or a group, in every group at once")
        box.filterChanged.connect(self._always_on_searched)
        history = _search_history.attach(box, self, _GUIDE_SEARCHES)
        top.addWidget(box)
        top.addStretch(1)
        self.always_on_order_btn = QPushButton("")
        self.always_on_order_btn.setToolTip("The order of the groups, and of what is in each")
        _theme.style(self.always_on_order_btn, "FILTER_CONTROL_BTN")
        _icon_utils.set_button_icon(self.always_on_order_btn, "dropdown_caret", trailing=True)
        self.always_on_order_btn.clicked.connect(lambda: self._always_on_order_menu().exec(
            self.always_on_order_btn.mapToGlobal(self.always_on_order_btn.rect().bottomLeft())))
        top.addWidget(self.always_on_order_btn)
        layout.addLayout(top)

        picker = self.group_picker = GroupPicker(bool(self._always_on(_LIST_COLLAPSED, False)))
        picker.nameClicked.connect(self._on_group_clicked)
        picker.ticked.connect(lambda key, on: self._tick_group(key[1], on))
        picker.allClicked.connect(lambda: self._hide_groups(set()))
        picker.noneClicked.connect(lambda: self._hide_groups({g.code for g in self._loop_groups}))
        picker.searchChanged.connect(lambda _t: self._draw_groups())
        picker.editingChanged.connect(lambda _on: self._draw_groups())
        picker.collapsedChanged.connect(lambda on: self._keep_always_on(_LIST_COLLAPSED, on))
        rows = self.always_on_list = AlwaysOnList()
        rows.set_density(self.config.channel_list_density)
        rows.picked.connect(lambda row: self._emit_channel_selected(row.channel_id))
        rows.played.connect(lambda row: self._play_channel(row.channel_id))
        rows.picked.connect(history.used)
        rows.played.connect(history.used)
        rows.toggled.connect(self._always_on_toggled)
        rows.menuRequested.connect(lambda found, pos: self.show_epg_channel_menu(
            list(dict.fromkeys(r.channel_id for r in found)), "always_on", pos))
        rows.headingMenuRequested.connect(self._group_heading_menu)
        rows.topChanged.connect(self._mark_group)
        across = QHBoxLayout()
        across.setSpacing(6)
        across.addWidget(picker)
        across.addWidget(rows, 1)
        layout.addLayout(across, 1)
        self.always_on_stats = QLabel("")
        _theme.style(self.always_on_stats, "LABEL_MUTED")
        layout.addWidget(self.always_on_stats)
        self.stack.addWidget(page)
        self._say_always_on_order()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self.group_picker.set_narrow(self.width() < NARROW_PX)

    # ── what is remembered ─────────────────────────────────────────────────

    def _always_on(self, name: str, default):
        return self.config.epg_filter_state.get(name, default)

    def _keep_always_on(self, name: str, value) -> None:
        self.config.epg_filter_state[name] = value
        _cfgsave.save_soon(self)

    @property
    def _loops_grouped(self) -> bool:
        return self._always_on(_GROUPS, WATCHED) != NOT_GROUPED

    # ── reading ────────────────────────────────────────────────────────────

    def _reload_always_on(self) -> None:
        if not self._loop_groups:
            self.always_on_stats.setText("Loading…")
        self._executor.submit(self._fetch_always_on)

    def _fetch_always_on(self) -> None:
        from streamselect.data.layer import Data
        try:
            page = Data(self.db).guide.always_on_page(self.config)
            self._data_loaded.emit({"tab": "always_on", **page})
        except Exception as e:
            logger.error(f"EpgView always on fetch error: {e}")
            self._data_loaded.emit({"tab": "always_on", "error": True})

    def _take_always_on(self, payload: dict) -> None:
        if payload.get("error"):
            self.always_on_stats.setText("The channels could not be read. Open the tab again to retry")
            return
        self._absorb_channel_fields(payload["channel_fields"])
        self._loop_groups = by_group((collection, self._guide_channel(cid))
                                     for cid, collection in payload["collections"].items())
        self._draw_always_on()

    # ── drawing ────────────────────────────────────────────────────────────

    def _draw_always_on(self) -> None:
        words = self.always_on_search.current_filter().strip()
        gone = set(GuideHidden.of(self.config).channels)
        groups = self._loop_groups
        if gone:                                # hidden from the guide by its menu
            groups = by_group((g.name, c) for g in groups for x in g.loops for c in x.channels if c.id not in gone)
        hidden = frozenset(self._always_on(_HIDDEN, []))
        order = self._always_on(_ORDER, WATCHED)
        self._groups_listed = arrange(groups, order=order, groups_order=WATCHED if not self._loops_grouped
                                      else self._always_on(_GROUPS, WATCHED), words=words, hidden=hidden)
        shown = self._groups_listed if self._loops_grouped else arrange(
            groups, order=order, groups_order=NOT_GROUPED, words=words, hidden=hidden, only=self._only_group)
        self.always_on_list.set_rows(loop_rows(
            shown, shut=set(self._always_on(_SHUT, [])), opened=self._loops_opened, words=words))
        count = sum(len(g.loops) for g in shown)
        left_out = sum(g.code in hidden for g in self._loop_groups)
        tail = f", {left_out} group{'' if left_out == 1 else 's'} not listed" if left_out else ""
        if count:
            text = f"{count:,} always on{tail}"
        elif words:
            text = f"Nothing always on matches{tail}"
        else:
            text = f"Nothing listed{tail}" if left_out else "None of your sources labels a channel 24/7"
        self.always_on_stats.setText(text)
        self._draw_groups()
        self._mark_group(self.always_on_list.top_region)

    def _draw_groups(self) -> None:
        """The side list: the groups of what is listed; every group while editing."""
        if self.group_picker.editing:
            hidden = set(self._always_on(_HIDDEN, []))
            groups = sorted(self._loop_groups, key=lambda g: g.name.casefold())
        else:
            hidden, groups = set(), getattr(self, "_groups_listed", [])
        typed = self.group_picker.search.current_filter().strip().casefold()
        self.group_picker.show_regions([
            Region(g.code, g.name, len(g.loops), unit="title", tail="", ticked=g.code not in hidden)
            for g in groups if typed in g.name.casefold()])

    def _mark_group(self, code: str) -> None:
        if not self._loops_grouped:
            code = self._only_group
        self.group_picker.set_current(("region", code) if code and code != EVERY else None)

    # ── what the controls do ───────────────────────────────────────────────

    def _always_on_searched(self, *_args) -> None:
        self._draw_always_on()
        self.always_on_list.scrollToTop()

    def _say_always_on_order(self) -> None:
        self.always_on_order_btn.setText(f"Order: {dict(_ORDER_LABELS)[self._always_on(_ORDER, WATCHED)]}")

    def _always_on_order_menu(self) -> QMenu:
        menu = QMenu(self)
        for heading, choices, name, now in (("Groups", _GROUP_LABELS, _GROUPS, self._always_on(_GROUPS, WATCHED)),
                                            ("In each", _ORDER_LABELS, _ORDER, self._always_on(_ORDER, WATCHED))):
            menu.addSection(heading)
            group = QActionGroup(menu)
            for value, label in choices:
                action = menu.addAction(label, lambda v=value, n=name: self._order_always_on(n, v))
                action.setCheckable(True)
                action.setChecked(value == now)
                group.addAction(action)
        return menu

    def _order_always_on(self, name: str, value: str) -> None:
        self._keep_always_on(name, value)
        self._only_group = ""
        self._say_always_on_order()
        self._draw_always_on()
        self.always_on_list.scrollToTop()

    def _on_group_clicked(self, key: tuple) -> None:
        """Editing: tick or untick it. Grouped: go to it, opening it if it is collapsed.
        Else show only it, or everything again."""
        code = key[1]
        if self.group_picker.editing:
            self._tick_group(code, code in self._always_on(_HIDDEN, []))
            return
        if not self._loops_grouped:
            self._only_group = "" if code == self._only_group else code
            self._draw_always_on()
            self.always_on_list.scrollToTop()
            return
        if code in self._always_on(_SHUT, []):
            self._collapse_loop_groups({code: False})
        self.always_on_list.go_to(code)
        self._mark_group(code)

    def _tick_group(self, code: str, on: bool) -> None:
        hidden = set(self._always_on(_HIDDEN, []))
        self._hide_groups(hidden - {code} if on else hidden | {code})

    def _hide_groups(self, codes: set[str]) -> None:
        self._keep_always_on(_HIDDEN, sorted(codes))
        QTimer.singleShot(0, self._draw_always_on)      # it redraws the row that was clicked

    def _collapse_loop_groups(self, changes: dict[str, bool]) -> None:
        shut = {c for c in self._always_on(_SHUT, []) if changes.get(c, True)} | {c for c, on in changes.items() if on}
        self._keep_always_on(_SHUT, sorted(shut))
        self._draw_always_on()

    def _always_on_toggled(self, row: GuideRow) -> None:
        if row.kind == HEADER:
            self._collapse_loop_groups({row.key[1]: not row.shut})
        else:
            self._loops_opened ^= {row.key[1:]}
            self._draw_always_on()

    def _group_heading_menu(self, row: GuideRow, global_pos) -> None:
        def every(collapse: bool) -> None:
            self._collapse_loop_groups({g.code: collapse for g in self._loop_groups})
            self.always_on_list.scrollToTop()
        menu = QMenu(self)
        menu.addAction(f"{'Expand' if row.shut else 'Collapse'} {row.label}", lambda: self._always_on_toggled(row))
        menu.addSeparator()
        menu.addAction("Expand all", lambda: every(False))
        menu.addAction("Collapse all", lambda: every(True))
        menu.exec(global_pos)
