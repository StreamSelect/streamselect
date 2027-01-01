"""The leagues you added to Sports: "Add a league or tournament…" at the end of the side list while
editing, and a pencil on each one you added.

Mixed into :class:`~streamselect.gui.sports_view.SportsView`. The window is
``own_league_dialog.OwnLeagueDialog``; what a league is, ``core/own_leagues.py``. A change
ends in ``leaguesChanged``: the host runs the finder and every Sports surface re-reads.
"""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QDialog

from streamselect.core import own_leagues, sports_catalog
from streamselect.data.games_alerts import league_rule
from streamselect.gui.own_league_dialog import OwnLeagueDialog
from streamselect.gui.side_list import PickerRow

ADD_KEY = ("add",)


class SportsOwnLeaguesMixin:
    """See the module docstring. The host supplies ``config``, ``_run_data``, ``_clock``,
    ``_state``, ``_write_failed``, ``leaguesChanged``."""

    def _add_row(self) -> PickerRow:
        return PickerRow(ADD_KEY, "Add a league or tournament…", icon="add",
                         tip="Add one Sports does not have, by the words your channel lists use for it")

    def _own_keys(self) -> set[str]:
        return {own_leagues.key_of(e) for e in self.config.own_leagues}

    def _open_add_league(self) -> None:
        QTimer.singleShot(0, lambda: self._own_league_dialog(None))      # not inside the row's own click

    def _on_edit_row(self, key: tuple) -> None:
        entry = next((e for e in self.config.own_leagues if own_leagues.key_of(e) == "/".join(key[1:])), None)
        if entry is not None:
            QTimer.singleShot(0, lambda: self._own_league_dialog(entry))

    def _own_league_dialog(self, entry) -> None:
        others = [e for e in self.config.own_leagues if e is not entry]
        dialog = OwnLeagueDialog(self._run_data, others, self._clock, self.config.sport_settings_overrides,
                                 entry, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._keep_own_leagues(others if dialog.removed else [
                dialog.entry if e is entry else e for e in self.config.own_leagues] if entry else [*others, dialog.entry])
            if dialog.removed:
                self._forget_league(own_leagues.key_of(entry))
            else:
                opened = self._state().setdefault("picker_open", [])
                self._state()["picker_open"] = sorted({*opened, dialog.entry["sport"]})
                self._save()
                self.leaguesChanged.emit()
        dialog.deleteLater()

    def _keep_own_leagues(self, entries: list) -> None:
        self.config.own_leagues = entries
        sports_catalog.use_own(entries)
        self.config.save()

    def _forget_league(self, key: str) -> None:
        """Take a removed league's games, teams and alert out at once; the next finder run
        would do the games."""
        def write(data) -> None:
            data.games.forget_league(key)
            data.sports.set_alert(league_rule(key), False)
        self._run_data(write, lambda _r: self.leaguesChanged.emit(),
                       on_error=lambda exc: self._write_failed("the league", exc))
