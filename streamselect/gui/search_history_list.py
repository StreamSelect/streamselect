"""The list of earlier searches under a search box.

:func:`attach` gives a ``ScopedFilterBox`` one. It opens when you click into the box
or press Down there, and narrows as you type. Picking a search runs it as if you had
typed it and pressed Enter.

A child of the window rather than a popup window: the box keeps the keyboard, so typing
goes on while the list is open.
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PyQt6.QtGui import QFontMetrics, QPainter
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from streamselect.core.epg_utils import when_text
from streamselect.core.search_history import MOST_USED, NEWEST, SearchHistory
from streamselect.gui import cursor_affordance
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.guide_rows import paint_marks
from streamselect.gui.scoped_filter_box import ScopedFilterBox
from streamselect.gui.token_color import to_qcolor

_ENTRY, _LABEL = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1
_PAD, _ROW_PAD, _CROSS, _NARROWEST = 10, 10, 14, 260

RECENT, EARLIER = "Recent", "Earlier"
ORDER_SAYS = {NEWEST: "Newest first", MOST_USED: "Most used first"}


class _Rows(QStyledItemDelegate):
    """A search with its remove button, or a heading; the Earlier one says its order."""

    def __init__(self, view: QListWidget) -> None:
        super().__init__(view)
        self.typed = ""
        self.order = NEWEST

    def sizeHint(self, option, index) -> QSize:  # noqa: N802 (Qt API)
        return QSize(0, QFontMetrics(option.font).height() + _ROW_PAD)

    @staticmethod
    def cross_rect(row: QRect) -> QRect:
        return QRect(row.right() - _PAD - _CROSS, row.center().y() - _CROSS // 2, _CROSS, _CROSS)

    def order_rect(self, row: QRect, fm: QFontMetrics) -> QRect:
        width = fm.horizontalAdvance(ORDER_SAYS[self.order])
        return QRect(row.right() - _PAD - width, row.top(), width, row.height())

    def paint(self, painter: QPainter, option, index) -> None:
        row, fm = option.rect, QFontMetrics(option.font)
        entry, middle = index.data(_ENTRY), Qt.AlignmentFlag.AlignVCenter
        painter.save()
        painter.setFont(option.font)
        if entry is None:
            painter.setPen(to_qcolor(_theme.COLOR_MUTED))
            painter.drawText(row.adjusted(_PAD, 0, -_PAD, 0), middle, index.data(_LABEL))
            if index.data(_LABEL) == EARLIER:
                painter.setPen(to_qcolor(_theme.COLOR_ACCENT))
                painter.drawText(self.order_rect(row, fm), middle, ORDER_SAYS[self.order])
        else:
            lit = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
            if lit:
                painter.fillRect(row, to_qcolor(_theme.COLOR_ROW_HOVER_FILL))
            cross = self.cross_rect(row)
            area = QRect(row.left() + _PAD, row.top(), cross.left() - row.left() - 2 * _PAD, row.height())
            words = fm.elidedText(entry["words"], Qt.TextElideMode.ElideRight, area.width())
            paint_marks(painter, area, words, option.font, self.typed)
            painter.setPen(to_qcolor(_theme.COLOR_TEXT_HI if lit else _theme.COLOR_TEXT))
            painter.drawText(area, middle, words)
            if lit:
                painter.drawPixmap(cross, _icon_utils.role_pixmap("close", _theme.COLOR_ROW_META, _CROSS))
        painter.restore()


class SearchHistoryList(QFrame):
    """See the module docstring; made by :func:`attach`."""

    def __init__(self, box: ScopedFilterBox, history: SearchHistory) -> None:
        super().__init__(box)
        self._box, self.history = box, history
        self._counted = ""                            # the search last put in the list, until another is typed
        self.setObjectName("searchHistory")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        _theme.style_fn(self, lambda: (f"#searchHistory {{ background: {_theme.COLOR_BG_CARD};"
                                       f" border: 1px solid {_theme.COLOR_BORDER}; }}"
                                       "#searchHistory QListWidget { background: transparent; border: none; }"))
        page = QVBoxLayout(self)
        page.setContentsMargins(1, 4, 1, 4)
        page.setSpacing(2)
        self.rows = QListWidget()
        self.rows.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows.setMouseTracking(True)
        self.rows.viewport().installEventFilter(self)
        self.rows.setAccessibleName("Earlier searches")
        self._delegate = _Rows(self.rows)
        self.rows.setItemDelegate(self._delegate)
        page.addWidget(self.rows, 1)
        self.clear_btn = QPushButton("Clear these searches")
        self.clear_btn.setFlat(True)
        self.clear_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_btn.setToolTip("Forget every search in this list")
        _theme.style(self.clear_btn, "LINK_BTN_SM")
        self.clear_btn.clicked.connect(self._clear)
        foot = QHBoxLayout()
        foot.setContentsMargins(_PAD - 4, 0, 0, 0)    # its words line up with the rows'
        foot.addWidget(self.clear_btn)
        foot.addStretch(1)
        page.addLayout(foot)
        self.hide()
        box.installEventFilter(self)
        box.textEdited.connect(self._typed)
        box.textChanged.connect(self._changed)
        box.returnPressed.connect(self._entered)

    # ── what counts as a search ────────────────────────────────────────────

    def used(self, *_args) -> None:
        """What is in the box led somewhere: a result was opened, or Enter pressed."""
        words = self._box.current_filter()
        if words and words != self._counted:
            self._counted = words
            self.history.used(words)

    def _entered(self) -> None:
        self.hide()
        self.used()

    def _changed(self, text: str) -> None:
        if text.strip() != self._counted:
            self._counted = ""

    # ── opening ────────────────────────────────────────────────────────────

    def _typed(self, _text: str) -> None:
        self.open_for(self._box.current_filter())

    def open_for(self, typed: str = "") -> None:
        """List the searches that match *typed*, or all of them; nothing to list closes it."""
        found = self.history.matching(typed) if typed else []
        recent, rest = ([], []) if typed or not self.history.on else self.history.lists()
        if not self.history.on or not (found or recent):
            self.hide()
            return
        self._delegate.typed, self._delegate.order = typed, self.history.order
        self.rows.clear()
        for label, entries in (("", found), (RECENT, recent), (EARLIER, rest)):
            if label and entries:
                item = QListWidgetItem(self.rows)
                item.setData(_LABEL, label)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                if label == EARLIER:
                    item.setToolTip("Click to sort by newest or by most used")
            for entry in entries:
                item = QListWidgetItem(self.rows)
                item.setData(_ENTRY, entry)
                item.setData(Qt.ItemDataRole.AccessibleTextRole, entry["words"])
                times = "Used once" if entry["uses"] == 1 else f"Used {entry['uses']} times"
                item.setToolTip(f"{entry['words']}\n{times}, last {when_text(datetime.fromisoformat(entry['at']))}")
        self.clear_btn.setVisible(not typed)
        self._place()

    def _place(self) -> None:
        window = self._box.window()
        if self.parent() is not window:
            self.setParent(window)
        width = min(max(self._box.width(), _NARROWEST), window.width())
        at = self._box.mapTo(window, QPoint(0, self._box.height() + 2))
        rows = sum(self.rows.sizeHintForRow(i) for i in range(self.rows.count()))
        foot = 0 if self.clear_btn.isHidden() else self.clear_btn.sizeHint().height() + 2
        self.setGeometry(min(at.x(), window.width() - width), at.y(), width,
                         min(rows + foot + 12, window.height() - at.y() - 8))
        if self.isHidden():
            self.show()
            QApplication.instance().installEventFilter(self)     # a click elsewhere closes it
        self.raise_()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)

    # ── using it ───────────────────────────────────────────────────────────

    def pick(self, words: str) -> None:
        self.hide()
        self._box.setText(words)
        self._box.returnPressed.emit()

    def _forget(self, words: str) -> None:
        self.history.forget(words)
        self.open_for(self._delegate.typed)

    def _clear(self) -> None:
        self.history.clear()
        self.hide()

    def _clicked(self, pos: QPoint) -> None:
        item = self.rows.itemAt(pos)
        if item is None:
            return
        row, entry = self.rows.visualItemRect(item), item.data(_ENTRY)
        if entry is None:
            if item.data(_LABEL) == EARLIER:
                self.history.set_order(NEWEST if self.history.order == MOST_USED else MOST_USED)
                self.open_for()
        elif self._delegate.cross_rect(row).adjusted(-6, -6, 6, 6).contains(pos):
            self._forget(entry["words"])
        else:
            self.pick(entry["words"])

    def _step(self, by: int) -> None:
        """Move to the next search *by* up or down, past the headings."""
        at = self.rows.currentRow() + by
        while 0 <= at < self.rows.count():
            if self.rows.item(at).data(_ENTRY) is not None:
                self.rows.setCurrentRow(at)
                return
            at += by

    def _key(self, key: int) -> bool:
        """Whether the open list used *key*."""
        item = self.rows.currentItem()
        entry = item.data(_ENTRY) if item is not None else None
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self._step(1 if key == Qt.Key.Key_Down else -1)
        elif key == Qt.Key.Key_Escape:
            self.hide()
        elif entry is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.pick(entry["words"])
        elif entry is not None and key == Qt.Key.Key_Delete:
            self._forget(entry["words"])
        else:
            return False
        return True

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt API)
        kind = event.type()
        if watched is self._box:
            if kind == QEvent.Type.KeyPress:
                if self.isVisible():
                    return self._key(event.key())
                if event.key() == Qt.Key.Key_Down:
                    self.open_for()
            elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                # An empty box, or one whose old search a click just selected to be replaced.
                if self.isHidden() and self._box.selectedText() == self._box.text():
                    self.open_for()
            elif kind in (QEvent.Type.FocusOut, QEvent.Type.Hide):
                self.hide()
        elif watched is self.rows.viewport():
            if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._clicked(event.position().toPoint())
                return True
            if kind == QEvent.Type.MouseMove:
                cursor_affordance.set_clickable(self.rows.viewport(), self._is_link(event.position().toPoint()))
        elif kind == QEvent.Type.MouseButtonPress and isinstance(watched, QWidget):
            if not (watched is self._box or watched is self or self.isAncestorOf(watched)):
                self.hide()
        elif kind == QEvent.Type.Resize and watched is self._box.window():
            self.hide()
        return False

    def _is_link(self, pos: QPoint) -> bool:
        item = self.rows.itemAt(pos)
        return item is not None and (item.data(_ENTRY) is not None or item.data(_LABEL) == EARLIER)


def attach(box: ScopedFilterBox, host, place: str) -> SearchHistoryList:
    """Give *box* the list of searches made in *place*. *host* holds the config; connect
    whatever opens a result to the returned list's ``used``."""
    config = host.__dict__.get("config") or host.__dict__.get("_config")
    return SearchHistoryList(box, SearchHistory(config, place, lambda: _cfgsave.save_soon(host)))
