"""Record a game from the Sports view (owner, 2026-11-29).

A game's right-click menu offers "Record this game": the channel the card plays,
from the game's start to start + the sport's usual length; the main window's
programme-recording path does the rest (padding, conflicts, the notice).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from PyQt6.QtWidgets import QMenu

from streamselect.core.games.read import GameDTO, GameFeedDTO
from streamselect.gui.sports_game_record import add_record_action, record_choice, record_window

START = datetime(2026, 11, 29, 19, 0)


def _game(*feeds):
    return GameDTO(id=1, sport="hockey", league="NHL", team_a="Chicago Blackhawks",
                   team_b="Minnesota Wild", start_utc=START, level=1, replay=False, collections=2,
                   feeds=tuple(feeds))


def _feed(cid, coll):
    return GameFeedDTO(cid, cid, coll, False, "zone", "p1", coll)


def test_the_window_is_the_game_start_plus_the_sports_usual_length():
    settings = SimpleNamespace(usual_length=timedelta(minutes=165))
    assert record_window(_game(), settings) == (START, START + timedelta(minutes=165))
    assert record_window(_game(), None) == (START, START + timedelta(hours=3)), "no settings: 3 h"


def test_it_records_the_channel_the_card_plays():
    g = _game(_feed("best", "A"), _feed("pref", "B"), GameFeedDTO(None, "guide only", "G", True))
    assert record_choice(g, None).channel_id == "best", "the best-ranked feed"
    assert record_choice(g, "p1|B").channel_id == "pref", "the league's preferred package wins"


def test_the_menu_entry_asks_the_host_to_record(qapp, owned_widgets):
    got = []
    view = SimpleNamespace(
        _prefs=lambda key: {}, sports={"hockey": SimpleNamespace(usual_length=timedelta(minutes=165))},
        recordGameRequested=SimpleNamespace(emit=lambda *a: got.append(a)))
    menu = owned_widgets.own(QMenu())
    add_record_action(menu, view, _game(_feed("ch1", "CA| SN+ PPV")))
    [act] = menu.actions()
    assert act.text().startswith("Record this game")
    act.trigger()
    assert got == [("ch1", START, START + timedelta(minutes=165), _game().matchup)]


def test_a_game_with_no_channel_offers_nothing(qapp, owned_widgets):
    view = SimpleNamespace(_prefs=lambda key: {}, sports={}, recordGameRequested=None)
    menu = owned_widgets.own(QMenu())
    add_record_action(menu, view, _game(GameFeedDTO(None, "guide only", "G", True)))
    assert menu.isEmpty()


def test_the_main_window_records_a_requested_game(qapp, tmp_path):
    """The view's request reaches the recorder through the programme path (the window,
    unpadded; the manager pads it)."""
    from unittest.mock import MagicMock

    from streamselect.gui.main_window_downloads import _DownloadsMixin

    host = MagicMock()
    host._resolve_playable_channel.return_value = SimpleNamespace(
        id="ch1", provider_id="p1", name="CA| SN+ PPV", stream_url="http://203.0.113.5/live/1.ts")
    _DownloadsMixin.schedule_recording_from_programme(host, "ch1", START, START + timedelta(hours=2), "Game")
    host._schedule_and_announce.assert_called_once()
    args = host._schedule_and_announce.call_args
    assert args.args[1:4] == (START, START + timedelta(hours=2), "Game") and args.kwargs == {"pad": True, "auto": False, "is_game": False}
