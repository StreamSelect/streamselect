"""What the Guide leaves out: the Hidden page, and hiding a show, channel or country.

The page opens over On Now or Browse from their Hidden button and Back returns. It lists
every choice that keeps something out of the guide, each with a way to undo it.
``_EpgHiddenMixin`` is mixed into ``EpgView``.
"""

from __future__ import annotations

from typing import Callable, Iterable

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from streamselect.data.layer import Data
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme
from streamselect.gui.details_versions import resolve_category_name
from streamselect.gui.tool_view import clear_layout


class _EpgHiddenMixin:
    """The Hidden page and the hide actions of EpgView."""

    # ── getting there ──────────────────────────────────────────────────────

    def _make_hidden_button(self) -> QPushButton:
        """The "Hidden" button On Now and Browse each carry."""
        button = QPushButton("Hidden")
        _icon_utils.set_button_icon(button, "hide")
        button.setToolTip("Everything you hid from the guide, to bring it back")
        button.clicked.connect(self._show_hidden_page)
        return button

    def _show_hidden_page(self) -> None:
        self._render_hidden()
        self.stack.setCurrentWidget(self._hidden_page)

    def _leave_hidden_page(self) -> None:
        self.stack.setCurrentIndex(self.tab_bar.currentIndex())
        self._reload_all()

    def _build_hidden_page(self) -> None:
        page = self._hidden_page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        top = QHBoxLayout()
        back = QPushButton("Back")
        _icon_utils.set_button_icon(back, "back")
        back.setToolTip("Back to the guide")
        back.clicked.connect(self._leave_hidden_page)
        top.addWidget(back)
        title = QLabel("Hidden from the guide")
        _theme.style(title, "PANEL_HEADLINE")
        top.addWidget(title)
        top.addStretch()
        layout.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        self._hidden_layout = QVBoxLayout(content)
        self._hidden_layout.setSpacing(4)
        self._hidden_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        self.stack.addWidget(page)

    # ── the page ───────────────────────────────────────────────────────────

    def _render_hidden(self) -> None:
        clear_layout(self._hidden_layout)
        config = self.config
        removed = [*config.guide_channels_removed, *sorted(self._dismissed_ids())]
        overrides = dict(config.epg_category_overrides or {})
        names = Data(self.db).guide.channel_titles(
            {*(config.epg_hidden_channels or []), *removed, *overrides})

        def named(cid: str) -> str:
            return names.get(cid, cid)

        self._hidden_section("SHOWS", "", [
            (title, "", lambda t=title: self._remove_hidden_title(t)) for title in config.epg_hidden_titles or []],
            "None. Point at a show in On Now and click its Hide button.")
        self._hidden_section("TITLES THAT AREN'T SHOWS", "Any programme whose title contains one of these.", [
            (text, "", lambda t=text: self._remove_filler_pattern(t)) for text in config.epg_filler_patterns or []],
            "None.", after=self._make_pattern_row())
        self._hidden_section("CHANNELS", "", [
            (named(cid), "", lambda c=cid: self._remove_hidden_channel(c)) for cid in config.epg_hidden_channels or []],
            "None. Right-click a channel in On Now to hide it.")
        self._hidden_section("COUNTRIES AND CATEGORIES", "Every channel in these.", [
            (self._category_text(code), "", lambda c=code: self._remove_hidden_category(c))
            for code in config.epg_hidden_prefixes or []],
            "None. Point at a show in On Now and click its Hide button.")
        self._hidden_section("REMOVED FROM YOUR CHANNELS", "", [
            (named(cid), "", lambda c=cid: self._restore_your_channel(c)) for cid in removed], "None.")
        self._hidden_section("CATEGORIES YOU SET", "Channels listed under a category you chose.", [
            (named(cid), self._category_text(code), lambda c=cid: self._remove_category_overrides([c]))
            for cid, code in overrides.items()],
            "None. Right-click a channel in On Now to choose its category.", last=True)

    def _category_text(self, code: str) -> str:
        full = resolve_category_name(code, self.config)
        return f"{full} ({code})" if full else code

    def _hidden_section(self, heading: str, hint: str, rows: Iterable[tuple[str, str, Callable]], none: str,
                        *, after: QWidget | None = None, last: bool = False) -> None:
        """A heading, its rows (text, detail, what bringing it back does), or *none*."""
        label = QLabel(heading)
        _theme.style(label, "SECTION_HDR_LG")
        self._hidden_layout.addWidget(label)
        rows = list(rows)
        if hint and (rows or after is not None):
            note = QLabel(hint)
            note.setWordWrap(True)
            _theme.style(note, "SECTION_HINT")
            self._hidden_layout.addWidget(note)
        for text, detail, undo in rows:
            self._hidden_layout.addWidget(self._make_hidden_row(text, detail, lambda _=False, u=undo: u()))
        if not rows:
            empty = QLabel(none)
            empty.setWordWrap(True)
            _theme.style(empty, "SECTION_ITEM")
            self._hidden_layout.addWidget(empty)
        if after is not None:
            self._hidden_layout.addWidget(after)
        if not last:
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            _theme.style(line, "SEPARATOR_H")
            self._hidden_layout.addWidget(line)

    def _make_pattern_row(self) -> QWidget:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        field = QLineEdit()
        field.setClearButtonEnabled(True)
        field.setPlaceholderText("Add words to hide…")
        add = QPushButton("Add")
        add.setToolTip("Hide programmes whose title contains this")
        add.setFixedWidth(50)
        for signal in (add.clicked, field.returnPressed):
            signal.connect(lambda *_: self._add_filler_pattern(field.text().strip()))
        row.addWidget(field, 1)
        row.addWidget(add)
        return host

    def _make_hidden_row(self, label: str, detail: str, on_remove) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(8)
        lbl = QLabel(label)
        _theme.style_fn(lbl, lambda: f"font-size: {_theme.FONT_LG}; color: {_theme.COLOR_TEXT};")
        h.addWidget(lbl, 1)
        det = QLabel(detail)
        _theme.style_fn(det, lambda: f"font-size: {_theme.FONT_MD}; color: {_theme.COLOR_TEXT};")
        h.addWidget(det)
        rm_btn = QPushButton()
        rm_btn.setFixedWidth(24)
        _icon_utils.set_button_icon(rm_btn, "close")
        rm_btn.setIconSize(QSize(13, 13))
        _theme.style_fn(rm_btn, lambda: f"border: none; color: {_theme.COLOR_TEXT}; font-size: {_theme.FONT_2XL}; font-weight: bold;")
        rm_btn.setToolTip(f"Bring back {label}")
        rm_btn.clicked.connect(on_remove)
        h.addWidget(rm_btn)
        return row

    def _remove_hidden_title(self, title: str) -> None:
        hidden = list(self.config.epg_hidden_titles or [])
        if title in hidden:
            hidden.remove(title)
            self.config.epg_hidden_titles = hidden
            _cfgsave.save_soon(self)
        self._render_hidden()
        self._update_filler_btn_label()

    def _remove_filler_pattern(self, pattern: str) -> None:
        patterns = list(self.config.epg_filler_patterns or [])
        if pattern in patterns:
            patterns.remove(pattern)
            self.config.epg_filler_patterns = patterns
            _cfgsave.save_soon(self)
        self._render_hidden()
        self._update_filler_btn_label()

    def _add_filler_pattern(self, pattern: str) -> None:
        if not pattern:
            return
        patterns = list(self.config.epg_filler_patterns or [])
        if pattern not in patterns:
            patterns.append(pattern)
            self.config.epg_filler_patterns = patterns
            _cfgsave.save_soon(self)
        self._render_hidden()
        self._update_filler_btn_label()

    # ── hiding ─────────────────────────────────────────────────────────────

    def _show_hide_dialog(self, title: str, ch_id: str | None, ch_name: str, category: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Hide from On Now")
        dlg.setModal(True)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(6)
        lay.setContentsMargins(12, 12, 12, 12)
        prompt = QLabel("What would you like to hide?")
        prompt.setStyleSheet("font-weight: bold;")
        lay.addWidget(prompt)
        if title:
            btn_show = QPushButton(f'Hide show: "{title}"')
            btn_show.clicked.connect(lambda: (self._hide_title(title), dlg.accept()))
            lay.addWidget(btn_show)
        if ch_id and ch_name:
            btn_ch = QPushButton(f'Hide channel: "{ch_name}"')
            btn_ch.clicked.connect(lambda: (self._hide_channel(ch_id), dlg.accept()))
            lay.addWidget(btn_ch)
        if category:
            btn_cat = QPushButton(f"Hide every channel in {self._category_text(category)}")
            btn_cat.clicked.connect(lambda: (self._hide_category(category), dlg.accept()))
            lay.addWidget(btn_cat)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close without hiding anything")
        _theme.style_fn(cancel, lambda: f"color: {_theme.COLOR_TEXT};")
        cancel.clicked.connect(dlg.reject)
        lay.addWidget(cancel)
        dlg.exec()

    def _hide_title(self, title: str) -> None:
        hidden = list(self.config.epg_hidden_titles or [])
        if title not in hidden:
            hidden.append(title)
            self.config.epg_hidden_titles = hidden
            _cfgsave.save_soon(self)
        self._reload_on_now()

    def _hide_channel(self, ch_id: str) -> None:
        hidden = list(self.config.epg_hidden_channels or [])
        if ch_id not in hidden:
            hidden.append(ch_id)
            self.config.epg_hidden_channels = hidden
            _cfgsave.save_soon(self)
        self._reload_on_now()

    def _hide_category(self, prefix: str) -> None:
        hidden = list(self.config.epg_hidden_prefixes or [])
        if prefix not in hidden:
            hidden.append(prefix)
            self.config.epg_hidden_prefixes = hidden
            _cfgsave.save_soon(self)
        self._reload_on_now()

    def _remove_hidden_channel(self, ch_id: str) -> None:
        hidden = list(self.config.epg_hidden_channels or [])
        if ch_id in hidden:
            hidden.remove(ch_id)
            self.config.epg_hidden_channels = hidden
            _cfgsave.save_soon(self)
        self._render_hidden()
        self._update_filler_btn_label()

    def _remove_hidden_category(self, prefix: str) -> None:
        hidden = list(self.config.epg_hidden_prefixes or [])
        if prefix in hidden:
            hidden.remove(prefix)
            self.config.epg_hidden_prefixes = hidden
            _cfgsave.save_soon(self)
        self._render_hidden()
        self._update_filler_btn_label()

    def _update_filler_btn_label(self) -> None:
        n = (len(self.config.epg_hidden_titles or [])
             + len(self.config.epg_filler_patterns or [])
             + len(self.config.epg_hidden_channels or [])
             + len(self.config.epg_hidden_prefixes or []))
        if self.filler_check_btn.isChecked():
            # Hiding is active — clicking will show everything
            self.filler_check_btn.setText("Show All")
            self.filler_check_btn.setToolTip(
                f"Show the {n} hidden channels and filler programmes too")
        else:
            # Hiding is off — clicking will re-enable hiding
            self.filler_check_btn.setText(f"Hide ({n})")
            self.filler_check_btn.setToolTip(
                f"Hide the {n} channels and filler programmes you chose to hide")
