"""Settings' right-hand column: the section you are at explained, and the row you are on.

A paragraph for the section, then every setting in it, grouped like the page (owner,
2026-11-22, Q3-Q10 of the Settings redesign). Clicking a setting's label, or moving into
its value, jumps the column to that setting and tints its row; clicking a name in the
column scrolls the page to its row. Settings can also open at one row
(:meth:`SettingsHelp.select_setting`). The find box narrows the menu to the groups with a
match and tints the matching rows; the page stays whole (owner, 2026-12-26). While the
column is collapsed, hovering a setting's name shows its explanation.

**The explanation IS the control's tooltip.** Nothing here holds help text of its own,
so the hover text and the column cannot disagree, and a setting is explained in exactly
one place. A setting without a tooltip has no explanation, and
``tests/test_settings_help.py`` fails on it.

Settings are FOUND, never listed: a page is walked for its controls and each one's name
comes from where it sits (its form label, its own checkbox text, the label before it).
A hand-kept list of rows would miss the next setting someone adds.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field

from PyQt6.QtCore import QEvent, QObject, QRect, Qt, QTimer, QUrl
from PyQt6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QFormLayout, QFrame,
    QGroupBox, QLabel, QLayout, QLineEdit, QListWidget, QPushButton, QRadioButton, QToolTip, QWidget,
)

from streamselect.gui import theme as _theme
from streamselect.gui.advanced_toggle import AdvancedToggle

#: The kinds of widget that hold a setting's value. Buttons are actions, not settings.
SETTING_WIDGETS = (QCheckBox, QRadioButton, QComboBox, QAbstractSpinBox, QLineEdit, QListWidget)

#: How long a row opened from a link stays strongly tinted before it settles.
LINK_TINT_MS = 2000


@dataclass
class SettingEntry:
    """One setting on a page: its name, explanation, and the widgets that make it up."""

    title: str
    group: str
    label: QWidget                      # the widget showing the name (may be the control)
    control: QWidget
    extras: list[QWidget] = field(default_factory=list)   # e.g. a checkbox's "Wait" box

    @property
    def explanation(self) -> str:
        parts = [self.control.toolTip() or self.label.toolTip()]
        parts += [w.toolTip() for w in self.extras if w.toolTip() and w.toolTip() not in parts]
        return "\n\n".join(p for p in parts if p)

    def widgets(self) -> list[QWidget]:
        return [self.label, self.control, *self.extras]

    def owns(self, widget: QWidget) -> bool:
        return any(w is widget or w.isAncestorOf(widget) for w in (self.control, *self.extras))


def _layout_holds(layout: QLayout, widget: QWidget) -> bool:
    for i in range(layout.count()):
        item = layout.itemAt(i)
        w = item.widget()
        if w is not None and (w is widget or w.isAncestorOf(widget)):
            return True
        if item.layout() is not None and _layout_holds(item.layout(), widget):
            return True
    return False


def _form_label(forms: list[QFormLayout], widget: QWidget) -> QLabel | None:
    """The non-empty form label of the row whose field holds *widget*."""
    for form in forms:
        for row in range(form.rowCount()):
            fld = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if fld is None:
                continue
            held = (fld.widget() is not None and (fld.widget() is widget or fld.widget().isAncestorOf(widget))) \
                or (fld.layout() is not None and _layout_holds(fld.layout(), widget))
            if held:
                lab = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                w = lab.widget() if lab is not None else None
                return w if isinstance(w, QLabel) and w.text().strip() else None
    return None


def _containing_layout(layout: QLayout | None, widget: QWidget) -> QLayout | None:
    if layout is None:
        return None
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return layout
        if item.layout() is not None:
            found = _containing_layout(item.layout(), widget)
            if found is not None:
                return found
    return None


def _siblings_before(widget: QWidget) -> list[QWidget]:
    """The widgets before *widget* in the layout that directly holds it, nearest first."""
    parent = widget.parentWidget()
    lay = _containing_layout(parent.layout() if parent is not None else None, widget)
    if lay is None:
        return []
    before = []
    for i in range(lay.count()):
        w = lay.itemAt(i).widget()
        if w is widget:
            break
        if w is not None:
            before.append(w)
    return before[::-1]


def _group_title(widget: QWidget) -> str:
    p = widget.parentWidget()
    while p is not None and not isinstance(p, QGroupBox):
        p = p.parentWidget()
    return p.title() if p is not None else ""


def _clean(text: str) -> str:
    return text.replace("&", "").strip().rstrip(":").strip()


def page_entries(page: QWidget) -> list[SettingEntry]:
    """Every setting on *page*, in page order.

    A control is named by, in order: its accessible name; its form row's label; its own
    text (a checkbox); a checkbox before it on the same line (then it JOINS that
    checkbox's entry: "Pre-buffer before playing — Wait"); the label before it on the
    same line; its group box's title.
    """
    forms = page.findChildren(QFormLayout)
    entries: list[SettingEntry] = []
    by_checkbox: dict[int, SettingEntry] = {}
    for w in page.findChildren(QWidget):
        if not isinstance(w, SETTING_WIDGETS) or isinstance(w, QPushButton):
            continue
        parent = w.parentWidget()
        if isinstance(parent, (QAbstractSpinBox, QComboBox)):
            continue                       # a spin box's or combo's own line edit
        group = _group_title(w)
        if w.accessibleName():
            entries.append(SettingEntry(w.accessibleName(), group, w, w))
            continue
        label = _form_label(forms, w)
        if label is not None and not isinstance(w, QAbstractButton):
            entries.append(SettingEntry(_clean(label.text()), group, label, w))
            continue
        if isinstance(w, (QCheckBox, QRadioButton)):
            entry = SettingEntry(_clean(w.text()), group, w, w)
            by_checkbox[id(w)] = entry
            entries.append(entry)
            continue
        before = _siblings_before(w)
        box = next((b for b in before if isinstance(b, QCheckBox)), None)
        if box is not None and id(box) in by_checkbox:
            by_checkbox[id(box)].extras.append(w)
            continue
        text = next((b for b in before if isinstance(b, QLabel) and b.text().strip()), None)
        if text is not None:
            entries.append(SettingEntry(_clean(text.text()), group, text, w))
        elif label is not None:
            entries.append(SettingEntry(_clean(label.text()), group, label, w))
        elif group:
            entries.append(SettingEntry(group, group, w, w))
    return entries


def _explanation_html(text: str) -> str:
    """A tooltip as a paragraph: its hard line breaks were for the tooltip's width."""
    paras = [" ".join(line.strip() for line in p.splitlines()) for p in text.split("\n\n")]
    out = "<br><br>".join(html.escape(p) for p in paras if p)
    return out.replace(" • ", "<br>• ")


class _RowTint(QFrame):
    """A soft tint behind one setting's row, so you can see which row the column means."""

    def __init__(self, page: QWidget, entry: SettingEntry, strong: bool):
        super().__init__(page)
        self.entry = entry
        self.setObjectName("settingRowTint")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.set_strong(strong)
        self.place()
        self.lower()
        self.show()

    def set_strong(self, strong: bool) -> None:
        fill = "OVERLAY_ACCENT_35" if strong else "OVERLAY_SELECTION"
        _theme.style_fn(self, lambda: f"QFrame#settingRowTint {{ background: {getattr(_theme, fill)};"
                        f" border-left: 3px solid {_theme.COLOR_ACCENT}; border-radius: 3px; }}")

    def place(self) -> None:
        page = self.parentWidget()
        rect = QRect()
        for w in self.entry.widgets():
            if w.isVisibleTo(page):
                rect = rect.united(QRect(w.mapTo(page, w.rect().topLeft()), w.size()))
        self.setGeometry(rect.adjusted(-8, -3, 8, 3))


class SettingsHelp(QObject):
    """Fills a :class:`ThreePanelSectionNav`'s help panel and keeps it on the row you are on."""

    def __init__(self, nav, section_help: dict[str, str], parent: QObject | None = None):
        super().__init__(parent)
        self._nav = nav
        self._section_help = section_help
        self._entries: dict[int, list[SettingEntry]] = {}
        self._at: dict[int, tuple[int, int]] = {}      # id(label) -> (section, entry)
        self._active: tuple[int, int] | None = None    # the one (section, entry) you are on
        self._shown = -1                               # the section the column explains
        self._tints: dict[int, list[_RowTint]] = {}
        self._query = ""
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._settle_tints)
        nav.pageShown.connect(self._render)
        nav.groupShown.connect(self._on_group)
        nav.findTextChanged.connect(self.find)
        nav.help_panel.anchorClicked.connect(self._on_anchor)
        QApplication.instance().focusChanged.connect(self._on_focus)

    # ── what is on a page ─────────────────────────────────────────────────
    def entries(self, index: int) -> list[SettingEntry]:
        """The settings of section *index* (found once, on first ask)."""
        if index not in self._entries:
            page = self._nav.page(index)
            found = page_entries(page)
            for i, entry in enumerate(found):
                if entry.label is not entry.control:
                    self._at[id(entry.label)] = (index, i)
                    entry.label.installEventFilter(self)
            for toggle in page.findChildren(AdvancedToggle):
                toggle.clicked.connect(self.refresh)     # its rows join or leave the column
            page.installEventFilter(self)
            self._entries[index] = found
        return self._entries[index]

    def _matches(self, entry: SettingEntry) -> bool:
        q = self._query
        return bool(q) and (q in entry.title.lower() or q in entry.explanation.lower())

    # ── the column ────────────────────────────────────────────────────────
    def _render(self, index: int) -> None:
        if not 0 <= index < self._nav.count():
            return
        self._shown = index
        page = self._nav.page(index)
        entries = self.entries(index)
        active = self._active[1] if self._active is not None and self._active[0] == index else None
        parts = [f"<p>{html.escape(self._section_help.get(self._nav.section_id(index), ''))}</p>"]
        group = None
        for i, entry in enumerate(entries):
            if not entry.control.isVisibleTo(page):
                continue
            if entry.group and entry.group != group:
                parts.append(f"<a name='{self._group_anchor(entry.group)}'></a>"
                             f"<p style='color:{_theme.COLOR_TEXT}; font-size:{_theme.FONT_SM};"
                             f" margin-top:12px'>{html.escape(entry.group.upper())}</p>")
            group = entry.group
            lit = i == active or self._matches(entry)
            bar = _theme.COLOR_ACCENT if lit else "transparent"
            fill = f"background-color:{_theme.OVERLAY_SELECTION};" if lit else ""
            parts.append(
                f"<a name='s{i}'></a><table width='100%' cellspacing='0' cellpadding='0'"
                f" style='margin-top:6px'><tr><td width='3' style='background-color:{bar}'></td>"
                f"<td style='{fill} padding:4px 6px'><a href='setting:{i}' style='color:"
                f"{_theme.COLOR_TEXT_HI}; text-decoration:none'><b>{html.escape(entry.title)}</b></a>"
                f"{'<br>' if entry.explanation else ''}{_explanation_html(entry.explanation)}"
                "</td></tr></table>")
        bar = self._nav.help_panel.verticalScrollBar()
        keep = bar.value()
        self._nav.help_panel.setHtml("".join(parts))
        bar.setValue(keep)
        self._retint()

    @staticmethod
    def _group_anchor(group: str) -> str:
        return "g-" + "".join(c if c.isalnum() else "-" for c in group)

    def _on_group(self, index: int, group: str) -> None:
        """The page moved to another group: the column goes to its explanations."""
        if index == self._shown:
            if group:
                self._nav.help_panel.scrollToAnchor(self._group_anchor(group))
            else:
                self._nav.help_panel.verticalScrollBar().setValue(0)

    def refresh(self) -> None:
        self._render(self._shown)

    def show_entry(self, index: int, entry_index: int, *, strong: bool = False) -> None:
        """Make one setting the column's subject: its text at the top, its row tinted."""
        self._active = (index, entry_index)
        self._nav.mark(index, self.entries(index)[entry_index].group)
        self._render(index)
        self._nav.help_panel.scrollToAnchor(f"s{entry_index}")
        if strong:
            for tint in self._tints.get(index, []):
                if tint.entry is self.entries(index)[entry_index]:
                    tint.set_strong(True)
            self._settle.start(LINK_TINT_MS)

    def _settle_tints(self) -> None:
        for tints in self._tints.values():
            for tint in tints:
                tint.set_strong(False)

    def _retint(self) -> None:
        """Tint the row you are on, and while finding every match in every section."""
        for tint in (t for tints in self._tints.values() for t in tints):
            tint.hide()
            tint.deleteLater()
        self._tints = {}
        for index in range(self._nav.count()) if self._query else (self._active or ())[:1]:
            page = self._nav.page(index)
            self._tints[index] = [
                _RowTint(page, e, False) for i, e in enumerate(self.entries(index))
                if (self._active == (index, i) or self._matches(e)) and e.control.isVisibleTo(page)]

    def know_every_setting(self) -> None:
        """Find every section's settings, so any label on the page answers a click."""
        for index in range(self._nav.count()):
            self.entries(index)

    # ── ways in ───────────────────────────────────────────────────────────
    def eventFilter(self, obj, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            if id(obj) in self._at:
                self.show_entry(*self._at[id(obj)])
        elif kind == QEvent.Type.ToolTip and self._nav.help_collapsed and id(obj) in self._at:
            index, i = self._at[id(obj)]
            QToolTip.showText(event.globalPos(), self.entries(index)[i].explanation, obj)
            return True
        elif kind in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            for tints in self._tints.values():
                for tint in tints:
                    if tint.parentWidget() is obj:
                        tint.place()
        return False

    def _on_focus(self, _old, new) -> None:
        index = self._nav.section_holding(new) if new is not None else -1
        if index < 0:
            return
        for i, entry in enumerate(self.entries(index)):
            if entry.owns(new) and self._active != (index, i):
                self.show_entry(index, i)
                return

    def _on_anchor(self, url: QUrl) -> None:
        text = url.toString()
        index = self._shown
        if not text.startswith("setting:") or index < 0:
            return
        i = int(text.split(":", 1)[1])
        self._nav.scroll_to_widget(self.entries(index)[i].control)
        self.show_entry(index, i)

    def select_setting(self, index: int, name: str) -> bool:
        """Open section *index* at the setting called *name* (object name, or a
        case-insensitive part of its title). Returns False when there is none."""
        if not 0 <= index < self._nav.count():
            return False
        want = name.strip().lower()
        entries = self.entries(index)
        i = next((i for i, e in enumerate(entries) if e.control.objectName().lower() == want), None)
        if i is None:
            i = next((i for i, e in enumerate(entries) if want and want in e.title.lower()), None)
        if i is None:
            return False
        self._nav.reveal(index, entries[i].control)
        self._nav.go_to(index)                  # its section's heading too, when both fit
        self._nav.scroll_to_widget(entries[i].control)
        self.show_entry(index, i, strong=True)
        return True

    def find(self, text: str) -> None:
        """Narrow the menu to the groups that mention *text*, tint every matching row,
        and go to the first one. The page itself stays whole."""
        self._query = text.strip().lower()
        if not self._query:
            self._nav.set_matches(None)
            self._render(self._shown)
            return
        self._active = None                    # the column follows the matches now
        first = None
        matches: dict[tuple[int, str], int] = {}
        for index in range(self._nav.count()):
            for i, entry in enumerate(self.entries(index)):
                if self._matches(entry):
                    if not entry.control.isVisibleTo(self._nav.page(index)):
                        self._nav.reveal(index, entry.control)
                    first = first or (index, i)
                    key = (index, entry.group)
                    matches[key] = matches.get(key, 0) + 1
        self._nav.set_matches(matches)
        if first is None:
            self._render(self._shown)
            return
        index, i = first
        entry = self.entries(index)[i]
        self._nav.reveal(index, entry.control)
        self._nav.go_to(index, entry.group)
        self._render(index)
        self._nav.scroll_to_widget(entry.control)
        self._nav.help_panel.scrollToAnchor(f"s{i}")
