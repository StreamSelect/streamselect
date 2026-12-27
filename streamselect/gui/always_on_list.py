"""The Always On list and its side list: the What's On ones, for channels without times.

A row is what the channel plays, the picture beside it, and "+1 channel" when more than one
channel plays it. :mod:`streamselect.core.always_on` decides which rows there are.
"""

from __future__ import annotations

from typing import Iterable

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QStyleOptionViewItem

from streamselect.core.always_on import LoopGroup
from streamselect.core.guide_shows import EXACT, match_of
from streamselect.gui import theme as _theme
from streamselect.gui.guide_rows import CHANNEL, EDGE, GAP, HEADER, ROW_ROLE, GuideBox, GuideRow, GuideRowDelegate, more_text
from streamselect.gui.guide_show_list import GuideShowList
from streamselect.gui.region_picker import RegionPicker


def loop_rows(groups: Iterable[LoopGroup], *, shut: set, opened: set, words: str = "") -> list[GuideRow]:
    """The lines to show. *shut* are the collapsed groups, *opened* the ``(group, title)``
    whose channels are listed. A search opens every group it finds something in."""
    rows: list[GuideRow] = []
    for group in groups:
        closed = group.code in shut and not words
        rows.append(GuideRow(HEADER, (HEADER, group.code), label=group.name, count=len(group.loops), shut=closed))
        for loop in () if closed else group.loops:
            key, others = (group.code, loop.key), len(loop.channels) - 1
            is_open = others > 0 and key in opened
            rows.append(GuideRow(CHANNEL, (CHANNEL, *key), label=loop.title, count=others, shut=not is_open,
                                 channel=loop.best, words=words))
            if is_open:
                rows += [GuideRow(CHANNEL, (CHANNEL, *key, c.id), channel=c, words=words) for c in loop.channels]
    return rows


class LoopDelegate(GuideRowDelegate):
    """One line: the title from the left edge, then its other channels. A row without a
    label is one of those channels, set in by a step."""

    can_record = False

    def box(self, rect: QRect, index, base_font) -> GuideBox:
        box = super().box(rect, index, base_font)
        row: GuideRow = index.data(ROW_ROLE)
        right = box.quality.left() - GAP            # no hide or record button here
        left = box.fill.left() + EDGE + (0 if row.label else 2 * GAP)
        title, more = QRect(left, rect.top(), max(0, right - left), rect.height()), QRect()
        if row.count:
            width = QFontMetrics(self._meta_font(base_font)).horizontalAdvance(more_text(row))
            says = QFontMetrics(self._title_font(base_font)).horizontalAdvance(row.label) + 2
            title.setWidth(max(0, min(says, right - left - width - GAP)))
            more = QRect(title.right() + 1 + GAP, rect.top(), width, rect.height())
        return box._replace(title=title, more=more, hide=QRect(), record=QRect())

    def paint(self, painter, option, index) -> None:  # noqa: N802 (Qt API)
        row = index.data(ROW_ROLE)
        if row is None or row.kind == HEADER:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        box = self.box(option.rect, index, opt.font)
        meta_font = self._meta_font(opt.font)
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setClipRect(option.rect)
        self._paint_chrome(painter, box, opt)
        if row.label:
            self._elided(painter, box.title, row.label, _theme.COLOR_ROW_TITLE, self._title_font(opt.font), row.words,
                         exact=match_of(row.label, "", row.words) == EXACT)
        else:
            self._elided(painter, box.title, row.channel.name, _theme.COLOR_ROW_META, meta_font, row.words)
        if row.count:
            self._draw_text(painter, box.more, more_text(row), _theme.COLOR_ACCENT, meta_font)
        self._paint_quality(painter, box, row.channel, meta_font)
        painter.restore()


class AlwaysOnList(GuideShowList):
    """See the module docstring. The signals are :class:`GuideShowList`'s."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        density = self.rows_delegate.density
        self.rows_delegate = LoopDelegate(self)
        self.rows_delegate.set_density(density)
        self.setItemDelegate(self.rows_delegate)

    def tip(self, row: GuideRow, part: str) -> str:
        if row.kind == HEADER:
            return super().tip(row, part)
        if part == "more":
            return f"{'Show' if row.shut else 'Collapse'} every channel playing this"
        if part == "quality":
            return row.channel.quality_tip
        played = row.channel.play_count
        times = f"\nPlayed {played} time{'' if played == 1 else 's'}" if played else ""
        return f"{row.label or row.channel.title}\n{row.channel.name}{times}\nDouble-click to play"


class GroupPicker(RegionPicker):
    """The side list, with groups for regions; ``Region.code`` is the group's."""

    LIST_NAME = "group list"
    FIND_TIP = "Find a group"
    SEARCH_TEXT = "Find a group…"
    SEARCH_TIP = "Find a group by its name"
    EDIT_TIP = "Choose the groups to list"
    ALL_TIP = "List every group"
    NONE_TIP = "Untick every group, then pick the ones you want"

    def _strip_button(self, region):
        button = super()._strip_button(region)
        face = button.layout().itemAt(0).widget()
        face.setText(face.fontMetrics().elidedText(region.name, Qt.TextElideMode.ElideRight, 36))
        return button


__all__ = ["AlwaysOnList", "GroupPicker", "loop_rows"]
