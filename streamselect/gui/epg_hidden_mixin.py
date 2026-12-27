"""Hiding a show, a channel or a region from the guide, seeing what is hidden, and undoing it.

What is hidden is decided in :mod:`streamselect.core.guide_hidden`, the same for On Now and
Browse. "Show hidden", on both pages, lists it dimmed; a hidden row carries the button that
brings it back. Placeholders ("Off Air") are never listed; their words are in Settings.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QDialog, QLabel, QPushButton, QVBoxLayout

from streamselect.core.guide_hidden import CHANNEL, REGION, SHOW, GuideHidden
from streamselect.core.guide_shows import show_key
from streamselect.core.region_codes import one_code_per_place
from streamselect.gui import deferred_config_save as _cfgsave
from streamselect.gui import theme as _theme
from streamselect.gui.epg_channel_maps import _EpgChannelMaps


class _EpgHiddenMixin(_EpgChannelMaps):
    """What On Now and Browse share about hiding."""

    # ── what is hidden ─────────────────────────────────────────────────────

    def _why_hidden(self, title: str, channel_id: str, hidden: GuideHidden | None = None) -> tuple[str, ...]:
        """Why this programme is hidden; () when it is not. Pass *hidden* when asking often."""
        return (hidden or GuideHidden.of(self.config)).why(
            title, channel_id, self._channel_region_map.get(channel_id, ""),
            self._channel_prefix_map.get(channel_id, ""))

    def _country_code(self, channel_id: str, hidden: GuideHidden | None = None) -> str:
        """The region a channel is listed under (``GuideHidden.region_of``). Pass *hidden*
        when asking often."""
        return (hidden or GuideHidden.of(self.config)).region_of(
            channel_id, self._channel_region_map.get(channel_id, ""), self._channel_prefix_map.get(channel_id, ""))

    @property
    def _showing_hidden(self) -> bool:
        return not self.config.epg_hide_filler

    # ── the tick box ───────────────────────────────────────────────────────

    def _make_show_hidden_check(self) -> QCheckBox:
        """"Show hidden", one choice for the guide: On Now's and Browse's move together.
        Only there while you have something hidden."""
        check = QCheckBox("Show hidden")
        check.setToolTip("List what you hid too, dimmed, each with a way to bring it back")
        if not GuideHidden.of(self.config).chosen:
            check.hide()
        check.setChecked(self._showing_hidden)
        check.toggled.connect(self._on_show_hidden)
        self.__dict__.setdefault("_show_hidden_checks", []).append(check)
        return check

    def _on_show_hidden(self, on: bool) -> None:
        self.config.epg_hide_filler = not on
        for check in self._show_hidden_checks:
            check.blockSignals(True)
            check.setChecked(on)
            check.blockSignals(False)
        self._hidden_changed()

    def _hidden_changed(self) -> None:
        """Remember it, and redraw what shows it."""
        _cfgsave.save_soon(self)
        chosen = GuideHidden.of(self.config).chosen
        for check in self.__dict__.get("_show_hidden_checks", ()):
            check.setVisible(chosen)
        self._redraw_guide()

    # ── hiding ─────────────────────────────────────────────────────────────

    def _show_hide_dialog(self, title: str, ch_id: str | None, ch_name: str, category: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Hide from the guide")
        dlg.setModal(True)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(6)
        lay.setContentsMargins(12, 12, 12, 12)
        prompt = QLabel("What would you like to hide?")
        prompt.setStyleSheet("font-weight: bold;")
        lay.addWidget(prompt)
        if title:
            btn_show = QPushButton(f'Hide show: "{title}"')
            btn_show.clicked.connect(lambda: (self._hide_titles([title]), dlg.accept()))
            lay.addWidget(btn_show)
        if ch_id and ch_name:
            btn_ch = QPushButton(f'Hide channel: "{ch_name}"')
            btn_ch.clicked.connect(lambda: (self._hide_channels([ch_id]), dlg.accept()))
            lay.addWidget(btn_ch)
        if category:
            btn_cat = QPushButton(f"Hide every channel in {self._country_name(category)}")
            btn_cat.clicked.connect(lambda: (self._tick_region(category, False), dlg.accept()))
            lay.addWidget(btn_cat)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close without hiding anything")
        _theme.style_fn(cancel, lambda: f"color: {_theme.COLOR_TEXT};")
        cancel.clicked.connect(dlg.reject)
        lay.addWidget(cancel)
        dlg.exec()

    def _hide_titles(self, titles: list[str]) -> None:
        self.config.epg_hidden_titles = list(dict.fromkeys([*(self.config.epg_hidden_titles or []), *titles]))
        self._hidden_changed()

    def _hide_channels(self, channel_ids: list[str]) -> None:
        self.config.epg_hidden_channels = list(dict.fromkeys(
            [*(self.config.epg_hidden_channels or []), *(c for c in channel_ids if c)]))
        self._hidden_changed()

    # ── bringing it back ───────────────────────────────────────────────────

    def _unhide(self, programmes: list[tuple[str, str]]) -> None:
        """Take back every choice hiding these (title, channel id) programmes."""
        config, hidden = self.config, GuideHidden.of(self.config)
        for title, cid in programmes:
            why = self._why_hidden(title, cid, hidden)
            if SHOW in why:
                config.epg_hidden_titles = [t for t in config.epg_hidden_titles if show_key(t) != show_key(title)]
            if CHANNEL in why:
                config.epg_hidden_channels = [c for c in config.epg_hidden_channels if c != cid]
            if REGION in why:
                mine = {self._country_code(cid), one_code_per_place(self._channel_prefix_map.get(cid, ""))}
                config.epg_hidden_prefixes = [c for c in config.epg_hidden_prefixes
                                              if one_code_per_place(c) not in mine]
        self._hidden_changed()
