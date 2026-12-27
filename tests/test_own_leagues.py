"""Leagues the user adds to Sports: what the finder makes of them, correcting their teams,
the window, and taking one out again."""

from __future__ import annotations

from datetime import timedelta

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialogButtonBox

from streamselect.core import own_leagues, sports_catalog
from streamselect.core.config import Config
from streamselect.core.database import ChannelDB
from streamselect.core.games.store import refresh_games
from streamselect.data.layer import Data
from streamselect.gui import own_league_dialog as old
from streamselect.gui.own_league_dialog import OwnLeagueDialog
from tests.conftest import inline_run_data
from tests.test_game_finder import NOW, START, _seed_db

MINE = {"sport": "hockey", "name": "Prairie League", "words": ["PRHL"]}


@pytest.fixture(autouse=True)
def _no_own_leagues():
    yield
    sports_catalog.use_own([])


@pytest.fixture
def lib(db):
    """The stored NHL games, and channels of a league the app does not have: one game in
    two collections, one in a single collection."""
    _seed_db(db)
    with db.session_scope() as s:
        pid = "p1"
        when = "| Fri 13 Nov 02:05 CET"
        for i, (cat, name) in enumerate([
                ("PRHL A", f"PRHL: Moose Jaw Bears vs Red Deer Foxes {when}"),
                ("PRHL B", f"PRHL | Moose Jaw Bears vs Red Deer Foxes {when}"),
                ("PRHL A", f"PRHL: Tonight Show vs Swift Current Owls {when}")]):
            s.add(ChannelDB(id=f"own{i}", source_id=f"own{i}", provider_id=pid, name=name, category=cat,
                            media_type="live"))
    return db


def _look(db, entry=MINE):
    return own_leagues.preview(Data(db), entry, NOW, None, 4)


def _pairs(found):
    return {frozenset(e[:2]) for e in found.examples}


def test_the_preview_finds_its_games_and_stores_nothing(lib):
    found = _look(lib)
    assert (found.games, found.certain) == (2, 1), "one is in two collections"
    assert found.examples[0][:2] == ("Moose Jaw Bears", "Red Deer Foxes") and found.examples[0][3] == 2
    assert "Swift Current Owls" in found.teams
    with lib.session_scope(commit=False) as s:
        from streamselect.core.games.models import GameDB, SportTeamDB
        assert not s.query(GameDB).count() and not s.query(SportTeamDB).count()


def test_a_corrected_team_is_read_that_way_from_then_on(lib):
    entry = {**MINE}
    own_leagues.rename_team(entry, "Moose Jaw Bears", "Moose Jaw Warriors")
    own_leagues.not_a_team(entry, "Tonight Show")
    found = _look(lib, entry)
    assert _pairs(found) == {frozenset(("Moose Jaw Warriors", "Red Deer Foxes"))}
    assert not {"Tonight Show", "Moose Jaw Bears"} & set(found.teams)
    own_leagues.undo_correction(entry, "Tonight Show")
    own_leagues.undo_correction(entry, "Moose Jaw Bears")
    assert _look(lib, entry) == _look(lib)


def test_a_second_rename_carries_the_first_and_renaming_back_undoes_it():
    entry = {**MINE}
    own_leagues.rename_team(entry, "Casper", "Casper Town")
    own_leagues.rename_team(entry, "Casper Town", "Casper City")
    assert own_leagues.corrections(entry) == [("Casper", "Casper City"), ("Casper Town", "Casper City")]
    own_leagues.rename_team(entry, "Casper City", "Casper")
    assert dict(own_leagues.corrections(entry)) == {"Casper Town": "Casper", "Casper City": "Casper"}


@pytest.mark.parametrize("change, says", [
    ({"name": ""}, "name"), ({"words": []}, "word"), ({"name": "A/B"}, "slash"), ({"words": ["x"]}, "two letters"),
    ({"words": ["nhl"]}, "NHL"), ({"name": "nhl"}, "NHL"), ({"words": ["other"]}, MINE["name"])])
def test_what_cannot_be_added_says_why(change, says):
    others = [MINE] if says == MINE["name"] else []
    assert says in own_leagues.problem({**MINE, **change}, others)
    assert own_leagues.problem(MINE, []) == ""


def test_an_added_league_is_found_and_a_removed_one_leaves_nothing(lib):
    sports_catalog.use_own([MINE])
    counts = refresh_games(lib, NOW)
    assert counts["hockey/Prairie League"] == 1 and counts["hockey/NHL"] > 0
    nhl = counts["hockey/NHL"]
    from streamselect.core.games.models import GameDB, GameFinderMemoryDB, SportTeamDB
    sports_catalog.use_own([])
    assert refresh_games(lib, NOW)["hockey/NHL"] == nhl
    with lib.session_scope(commit=False) as s:
        assert {g.league for g in s.query(GameDB)} == {"NHL"}
        assert not [r for r in s.query(SportTeamDB) if "Prairie" in r.league_key]
        assert not [r for r in s.query(GameFinderMemoryDB) if "Prairie" in r.finder]


def test_the_finders_own_process_is_told_about_them(lib):
    from streamselect.core.games.worker import refresh_games_apart
    sports_catalog.use_own([MINE])
    assert "hockey/Prairie League" in refresh_games_apart(lib)


def test_yours_stands_in_for_the_apps_own_version_until_you_choose():
    nhl = {"sport": "hockey", "name": "My NHL", "words": ["NHL"]}
    sports_catalog.use_own([nhl])
    names = [lg.name for lg in sports_catalog.finder_leagues() if lg.sport == "hockey"]
    assert "My NHL" in names and "NHL" not in names
    assert [(e["name"], lg.name) for e, lg in own_leagues.now_built_in([nhl, MINE])] == [("My NHL", "NHL")]
    kept = {**nhl, "kept": "NHL"}
    assert own_leagues.now_built_in([kept]) == [] and own_leagues.problem(kept, []) == ""


# ── the window ──────────────────────────────────────────────────────────────

def _dialog(db, qapp, owned_widgets, entry=None, others=()):
    d = owned_widgets.own(OwnLeagueDialog(inline_run_data(db), list(others), lambda: NOW, None, entry))
    d.show()
    qapp.processEvents()
    return d


def _ok(d):
    return d.buttons.button(QDialogButtonBox.StandardButton.Ok)


def _type(d, qapp, name, words):
    d.sport.setCurrentIndex(d.sport.findData("hockey"))
    d.name.setText(name)
    d.words.setText(words)
    QTest.qWait(old.LOOK_DEBOUNCE_MS + 100)
    qapp.processEvents()


def test_the_window_says_what_it_would_find_before_you_add(lib, qapp, owned_widgets):
    d = _dialog(lib, qapp, owned_widgets)
    assert not _ok(d).isEnabled() and not d.teams_box.isVisible()
    _type(d, qapp, "NHL", "NHL")
    assert "already has this league" in d.result_label.text() and not _ok(d).isEnabled()
    _type(d, qapp, "Prairie League", "PRHL, prhl")
    assert d.entry["words"] == ["prhl"] or d.entry["words"] == ["PRHL"]
    assert "2 games found" in d.result_label.text() and "1 of them" in d.result_label.text()
    assert "Moose Jaw Bears vs Red Deer Foxes" in d.examples.text() and "2 channels" in d.examples.text()
    assert _ok(d).isEnabled()
    parts = [d.words, d.result_label, d.examples, d.teams, d.buttons]
    tops = [w.mapTo(d, w.rect().topLeft()).y() for w in parts]
    assert tops == sorted(set(tops)) and d.examples.height() >= d.examples.sizeHint().height()


def test_a_team_is_corrected_and_the_correction_undone(lib, qapp, owned_widgets):
    d = _dialog(lib, qapp, owned_widgets, MINE)
    assert not d.name.isEnabled() and not d.sport.isEnabled()
    QTest.qWait(old.LOOK_DEBOUNCE_MS + 100)

    def click(text):
        item = next(i for i in map(d.teams.item, range(d.teams.count())) if i.text().startswith(text))
        d.teams.scrollToItem(item)
        QTest.mouseClick(d.teams.viewport(), Qt.MouseButton.LeftButton, pos=d.teams.visualItemRect(item).center())
    click("Tonight Show")
    assert d.fix_name.isVisible() and d.fix_name.currentText() == "Tonight Show" and not d.undo_button.isVisible()
    d.nobody_button.click()
    qapp.processEvents()
    assert "1 game found" in d.result_label.text()
    click("Tonight Show is not a team")
    assert d.undo_button.isVisible() and not d.nobody_button.isVisible()
    d.undo_button.click()
    assert "2 games found" in d.result_label.text()
    assert MINE.keys() == {"sport", "name", "words"}, "the stored league is untouched until Save"


def test_an_answer_for_words_since_changed_is_dropped(lib, qapp, owned_widgets):
    waiting = []
    d = owned_widgets.own(OwnLeagueDialog(lambda fn, cb, **_: waiting.append(cb), [], lambda: NOW))
    _type(d, qapp, "Prairie League", "PRHL")
    d.words.setText("PRHLX")
    waiting[0](own_leagues.Found(9, 9, (), ()))
    assert d.found is None and "9 games" not in d.result_label.text()


def test_adding_changing_and_removing_from_the_side_list(lib, qapp, owned_widgets, monkeypatch):
    from streamselect.gui import sports_view_own_leagues as host
    from streamselect.gui.sports_view import SportsView
    refresh_games(lib, NOW)
    cfg = Config()
    view = owned_widgets.own(SportsView(lib, cfg, inline_run_data(lib), clock=lambda: START - timedelta(hours=1)))
    view.leaguesChanged.connect(lambda: (refresh_games(lib, NOW), view.settings_changed()))
    view.resize(1000, 800)
    view.show()
    view.on_activate()
    assert ("add",) not in view.picker.rows
    view.picker.set_editing(True)
    qapp.processEvents()
    keys = list(view.picker.rows)
    assert keys[-1] == ("add",), "the list ends with it"

    def answer(act):
        def run(dialog):
            act(dialog)
            return 1
        monkeypatch.setattr(host.OwnLeagueDialog, "exec", run)

    answer(lambda d: d.entry.update(MINE))
    QTest.mouseClick(view.picker.rows[("add",)], Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    qapp.processEvents()
    row = view.picker.rows[("league", "hockey", "Prairie League")]
    assert row.isVisible()
    assert cfg.own_leagues == [MINE] and "Prairie League" in {g.league for g in view._raw}
    assert row.pencil.geometry().left() > row.name.geometry().right() and row.pencil.isVisible()
    assert view.picker.rows[("league", "hockey", "NHL")].pencil is None, "only on the ones you added"

    answer(lambda d: setattr(d, "removed", True))
    QTest.mouseClick(row.pencil, Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    assert cfg.own_leagues == [] and "Prairie League" not in {g.league for g in view._raw}
    assert ("league", "hockey", "Prairie League") not in view.picker.rows


def test_the_app_asks_once_when_it_has_the_league_itself(monkeypatch):
    from streamselect.gui import main_window_sports as mws

    class Host(mws._SportsViewMixin):
        def __init__(self, cfg):
            self.config, self.applied = cfg, 0

        def _apply_sports_settings(self):
            self.applied += 1

    class Box:
        Icon, ButtonRole = mws.QMessageBox.Icon, mws.QMessageBox.ButtonRole
        asked, pick = 0, "Keep mine"

        def __init__(self, *_a, **_k):
            self._buttons = {}

        def setInformativeText(self, _t):
            pass

        def addButton(self, text, _role):
            return self._buttons.setdefault(text, object())

        def setEscapeButton(self, _b):
            pass

        def exec(self):
            Box.asked += 1

        def clickedButton(self):
            return self._buttons[Box.pick]
    monkeypatch.setattr(mws, "QMessageBox", Box)
    cfg = Config()
    cfg.own_leagues = [MINE, {"sport": "hockey", "name": "My NHL", "words": ["NHL"]}]
    host = Host(cfg)
    host._offer_built_in_leagues()
    host._offer_built_in_leagues()
    assert Box.asked == 1 and cfg.own_leagues[1]["kept"] == "NHL" and host.applied == 1
    cfg.own_leagues = [MINE, {"sport": "hockey", "name": "My NHL", "words": ["NHL"]}]
    Box.pick = "Use the app's"
    host._offer_built_in_leagues()
    assert cfg.own_leagues == [MINE] and Box.asked == 2
