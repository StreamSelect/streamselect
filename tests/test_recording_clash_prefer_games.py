"""Games come first: a sports game replaces a clashing recording that isn't one.

Owner, 2026-12-09: Settings ▸ Recording ▸ "When two recordings clash" — keep the
one set first (the default, and how a record rule's clash always went) or prefer
games, where the game takes the source's one connection and the notice offers Undo.
Driven against a real RecordingManager on a real database file.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from streamselect.core.connection_accountant import ConnectionAccountant
from streamselect.core.database import Database, RecordingDB
from streamselect.core.epg_utils import now_utc
from streamselect.core.recording_manager import RecordingManager
from streamselect.gui.main_window_downloads import _DownloadsMixin


@pytest.fixture
def host(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'rec.db'}")
    db.create_tables()
    config = SimpleNamespace(
        download_dir=str(tmp_path / "library"), recording_pad_start_seconds=0,
        recording_pad_end_seconds=0, recording_failover_seconds=30,
        recording_clash_prefer_games=True)
    manager = RecordingManager(db, config, ConnectionAccountant(capacity_resolver=lambda _p: 1))
    return SimpleNamespace(db=db, config=config, recording_manager=manager,
                           notification_manager=MagicMock(),
                           _resolve_recording_conflict=MagicMock(return_value="keep_both"))


def _schedule(host, name, *, is_game, auto=False):
    start = (now_utc() + timedelta(hours=1)).replace(microsecond=0)
    channel = SimpleNamespace(id=f"ch-{name}", provider_id="p1", name=name, stream_url="http://x/1")
    _DownloadsMixin._schedule_and_announce(host, channel, start, start + timedelta(hours=2),
                                           name, pad=True, auto=auto, is_game=is_game)


def _states(host):
    with host.db.session_scope(commit=False) as s:
        return {r.channel_name: r.state for r in s.query(RecordingDB).all()}


def test_a_game_replaces_a_recording_that_is_not_one(host):
    _schedule(host, "News", is_game=False)
    _schedule(host, "Wild at Jets", is_game=True, auto=True)

    assert _states(host) == {"News": "cancelled", "Wild at Jets": "scheduled"}
    host._resolve_recording_conflict.assert_not_called()
    notice = host.notification_manager.show.call_args.kwargs
    assert notice["title"] == "Recording Wild at Jets instead of News"
    assert [label for label, _fn in notice["actions"]] == ["Undo"]


def test_undo_puts_the_other_recording_back(host):
    _schedule(host, "News", is_game=False)
    _schedule(host, "Wild at Jets", is_game=True, auto=True)

    _label, undo = host.notification_manager.show.call_args.kwargs["actions"][0]
    undo()

    assert _states(host) == {"News": "scheduled", "Wild at Jets": "cancelled"}


def test_a_game_against_a_game_keeps_the_first(host):
    _schedule(host, "Kings at Ducks", is_game=True)
    _schedule(host, "Wild at Jets", is_game=True, auto=True)

    assert _states(host) == {"Kings at Ducks": "scheduled", "Wild at Jets": "cancelled"}


def test_with_the_setting_off_the_first_set_wins(host):
    host.config.recording_clash_prefer_games = False
    _schedule(host, "News", is_game=False)
    _schedule(host, "Wild at Jets", is_game=True, auto=True)

    assert _states(host) == {"News": "scheduled", "Wild at Jets": "cancelled"}


def test_a_game_set_by_hand_also_wins_without_asking(host):
    _schedule(host, "News", is_game=False)
    _schedule(host, "Wild at Jets", is_game=True)

    assert _states(host) == {"News": "cancelled", "Wild at Jets": "scheduled"}
    host._resolve_recording_conflict.assert_not_called()


def test_a_game_recorded_from_the_sports_view_is_marked_a_game(monkeypatch):
    from streamselect.gui import main_window_sports

    monkeypatch.setattr(main_window_sports, "SportsView", MagicMock())
    window = SimpleNamespace(
        db=None, config=None, _run_data=None, image_cache=None, _list_layout=MagicMock(),
        game_tracker=MagicMock(), refresh_queue_manager=MagicMock(),
        schedule_recording_from_programme=MagicMock(),
        channel_state_bus=MagicMock())
    for name in ("play_channel_by_id", "_watch_recording", "_cancel_recording",
                 "show_channel_details_by_id", "_refresh_sports_alerts", "_offer_sports_tips",
                 "_offer_league_hidden_tip", "_apply_sports_settings", "_refresh_sports_listings",
                 "_note_sports_source_refreshed", "_show_sports_listings_time"):
        setattr(window, name, MagicMock())
    view = main_window_sports._SportsViewMixin._ensure_sports_view(window)

    record = view.recordGameRequested.connect.call_args.args[0]
    record("ch1", "start", "end", "Wild at Jets")

    window.schedule_recording_from_programme.assert_called_once_with(
        "ch1", "start", "end", "Wild at Jets", is_game=True)
