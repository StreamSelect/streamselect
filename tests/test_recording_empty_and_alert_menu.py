"""A recording whose channel sends nothing, and the recording verbs on alert rows.

Owner, 2026-12-03: a game's channel answered every connection with nothing. The
recorder reconnected every 2 s for 25 minutes, wrote 0 bytes and logged none;
"watch the recording" opened mpv on the empty file and it vanished at once; and
a Sports alert row had no right-click at all ("it should be a standard menu").
"""
from __future__ import annotations

import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from loguru import logger

from streamselect.core.connection_accountant import ConnectionAccountant
from streamselect.core.database import Database
from streamselect.core.epg_utils import now_utc
from streamselect.core.recording_manager import (EMPTY_RETRY_CAP_SECONDS, RETRY_SECONDS,
                                                 RecordingManager)


class _SilentHandler(BaseHTTPRequestHandler):
    """A channel that answers and sends nothing."""

    def do_GET(self):                                # noqa: N802 - BaseHTTPRequestHandler API
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):                    # noqa: D102 - silence the server
        pass


@pytest.fixture
def silent_url():
    server = HTTPServer(("127.0.0.1", 0), _SilentHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/live.ts"
    server.shutdown()


@pytest.fixture
def manager(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'rec.db'}")
    db.create_tables()
    config = SimpleNamespace(download_dir=str(tmp_path / "library"),
                             recording_pad_start_seconds=0, recording_pad_end_seconds=0,
                             recording_failover_seconds=30)
    return RecordingManager(db, config, ConnectionAccountant(capacity_resolver=lambda _pid: 1))


def test_an_empty_answer_is_logged_and_not_asked_again_every_poll(manager, silent_url):
    start = now_utc() - timedelta(minutes=1)
    rid = manager.schedule("c1", "p1", "Ch", silent_url, start, start + timedelta(hours=1)).recording_id
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(str(m)), level="WARNING")
    try:
        manager._record(manager._next_due())
        assert manager._next_due() is None, "an empty channel was due again at the next 2 s poll"
        first_wait = manager._empty[rid][1] - time.monotonic()
        assert RETRY_SECONDS - 1 < first_wait <= RETRY_SECONDS

        manager._empty[rid] = (manager._empty[rid][0], 0.0)      # the wait has passed
        manager._record(manager._next_due())
        second_wait = manager._empty[rid][1] - time.monotonic()
        assert second_wait > first_wait + 1, "the wait did not grow after a second empty answer"
    finally:
        logger.remove(sink)
    said = " ".join(lines)
    assert "got nothing from the source" in said and "HTTP 200" in said and "video/mp2t" in said, said

    row = {"id": rid, "channel_id": "c1", "channel_name": "Ch", "programme_start": start}
    manager.config.recording_failover_seconds = 0
    manager._empty[rid] = (30, 0.0)
    manager._note_empty(row, "x", False, time.monotonic())
    assert manager._empty[rid][1] - time.monotonic() <= EMPTY_RETRY_CAP_SECONDS
    manager._note_empty(row, "x", True, time.monotonic())
    assert rid not in manager._empty, "bytes arriving did not clear the wait"


# ── watching a recording that has nothing in it ───────────────────────────────

def _host(tmp_path, size: int):
    from streamselect.gui.main_window_downloads import _DownloadsMixin
    path = tmp_path / "rec.ts"
    path.write_bytes(b"\x47" * size)
    row = SimpleNamespace(recording_id="r1", channel_id="ch1", state="recording", dest_path=str(path),
                          programme_title="Wild at Kings", channel_name="Ch")
    manager = MagicMock()
    manager.progress.return_value = [row]
    manager.finished.return_value = []
    host = SimpleNamespace(recording_manager=manager, status=MagicMock(), player_manager=MagicMock())
    host._watch_recording = lambda rid: _DownloadsMixin._watch_recording(host, rid)
    host.__dict__["recording_manager"] = manager
    return host


def test_an_empty_recording_says_so_instead_of_opening_the_player(tmp_path):
    from streamselect.gui.recording_playback import play_recording_instead
    host = _host(tmp_path, 0)
    assert play_recording_instead(host, SimpleNamespace(id="ch1")) is True
    host.player_manager.play.assert_not_called()
    said = host.status.call_args[0][0]
    assert "Nothing recorded yet" in said and "Wild at Kings" in said, said


def test_a_recording_with_bytes_still_plays(tmp_path):
    host = _host(tmp_path, 188)
    assert host._watch_recording("r1") is True
    host.player_manager.play.assert_called_once()


# ── the recording verbs in the standard menu ─────────────────────────────────

def _labels(ctx):
    from streamselect.gui.channel_menu import build_channel_menu
    ids = ("record", "record_programme", "watch_recording", "stop_recording", "extend_recording")
    menu = build_channel_menu(ctx, {i: (lambda: None) for i in ids})
    return [a.text() for a in menu.actions() if a.text()]


def test_a_row_being_recorded_offers_watch_stop_and_extend_not_record_again(qapp):
    from streamselect.gui.channel_menu import ChannelMenuContext
    from streamselect.gui.recording_playback import recording_fields
    start = now_utc()
    running = SimpleNamespace(recording_id="r1", channel_id="ch1", state="recording",
                              starts_at=start - timedelta(minutes=5), ends_at=start + timedelta(hours=2))
    host = SimpleNamespace(recording_manager=MagicMock(**{"progress.return_value": [running]}))
    window = (start, start + timedelta(hours=2), "Wild at Kings")

    ctx = ChannelMenuContext(channel_ids=["ch1"], surface="alerts", media_type="live",
                             programme_start=window[0], programme_end=window[1],
                             **recording_fields(host, "ch1", window))
    labels = _labels(ctx)
    assert {"Watch the recording", "Stop recording", "Extend the recording"} <= set(labels), labels
    assert "Record this programme" not in labels

    later = (start + timedelta(days=1), start + timedelta(days=1, hours=2), "Next game")
    ctx = ChannelMenuContext(channel_ids=["ch1"], surface="alerts", media_type="live",
                             programme_start=later[0], programme_end=later[1],
                             **recording_fields(host, "ch1", later))
    labels = _labels(ctx)
    assert "Record this programme" in labels and "Stop recording" not in labels, labels


def test_a_scheduled_recording_is_cancelled_not_watched(qapp):
    from streamselect.gui.channel_menu import ChannelMenuContext
    ctx = ChannelMenuContext(channel_ids=["ch1"], surface="epg_on_now", media_type="live",
                             recording_id="r1", recording_state="scheduled")
    labels = _labels(ctx)
    assert "Cancel recording" in labels and "Watch the recording" not in labels, labels



# ── moving a silent recording to another channel ─────────────────────────────

class _StreamHandler(BaseHTTPRequestHandler):
    """A channel that plays: a few hundred KB of TS packets, then it ends."""

    def do_GET(self):                                # noqa: N802 - BaseHTTPRequestHandler API
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.end_headers()
        try:
            for _ in range(8):
                self.wfile.write(b"\x47" + b"\x00" * (64 * 1024 - 1))
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):                    # noqa: D102 - silence the server
        pass


@pytest.fixture
def playing_url():
    server = HTTPServer(("127.0.0.1", 0), _StreamHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/live.ts"
    server.shutdown()


def test_after_the_limit_a_silent_recording_moves_to_the_next_channel_and_keeps_its_file(
        manager, silent_url, playing_url, monkeypatch):
    from streamselect.core import recording_fallback
    from streamselect.core.database import RecordingDB
    switched = []
    manager._on_switch = lambda rid, old, new: switched.append((old, new))
    manager.config.recording_failover_seconds = 30
    asked = []

    def backup(session, config, channel_id, programme_start, tried):
        asked.append((channel_id, set(tried)))
        return SimpleNamespace(id="c2", provider_id="p2", name="Backup Ch", stream_url=playing_url)
    monkeypatch.setattr(recording_fallback, "next_channel", backup)

    start = now_utc() - timedelta(minutes=1)
    rid = manager.schedule("c1", "p1", "Silent Ch", silent_url, start, start + timedelta(hours=1)).recording_id
    manager._record(manager._next_due())
    assert not switched, "switched before the limit"

    manager._silent_since[rid] = time.monotonic() - 31            # nothing for 31 s
    manager._empty[rid] = (manager._empty[rid][0], 0.0)
    manager._record(manager._next_due())
    assert switched == [("Silent Ch", "Backup Ch")]
    assert asked == [("c1", {"c1"})]
    with manager.db.session_scope() as s:
        row = s.get(RecordingDB, rid)
        assert (row.channel_id, row.provider_id, row.source_url) == ("c2", "p2", playing_url)
        dest = row.dest_path

    row = manager._next_due()
    assert row is not None, "the backup was not tried at once"
    manager._record(row)
    from pathlib import Path
    assert Path(dest).stat().st_size > 0, "the backup's video did not land in the same file"


def test_never_means_the_recording_stays_on_its_channel(manager, silent_url, monkeypatch):
    from streamselect.core import recording_fallback
    monkeypatch.setattr(recording_fallback, "next_channel", lambda *a: pytest.fail("asked for a backup"))
    manager.config.recording_failover_seconds = 0
    start = now_utc() - timedelta(minutes=1)
    rid = manager.schedule("c1", "p1", "Ch", silent_url, start, start + timedelta(hours=1)).recording_id
    manager._silent_since[rid] = time.monotonic() - 3600
    manager._record(manager._next_due())


def test_a_games_backups_come_in_the_order_its_card_lists_them(db):
    """The order a click plays in: the preferred collection first, the rest after."""
    from streamselect.core.games.read import arrange_feeds, load_games, load_watch_history
    from streamselect.core.games.store import refresh_games, sport_settings
    from streamselect.core.recording_fallback import candidates, next_channel
    from tests.test_game_finder import NOW, _seed_db

    from streamselect.core.database import ChannelDB
    _seed_db(db)
    refresh_games(db, NOW)
    with db.session_scope() as s:
        for ch in s.query(ChannelDB):
            ch.stream_url = f"http://example.com/live/{ch.id}.ts"
    with db.session_scope() as s:
        game = next(g for g in load_games(s, "hockey", set(), 1, 2) if g.team_a == "Buffalo Sabres")
        settings = sport_settings()
        last = arrange_feeds(game, {}, load_watch_history(s, settings), now_utc(), settings["hockey"]).playable[-1]
        prefs = {game.league_key: {"preferred": last.collection_key}}
        config = SimpleNamespace(sport_settings_overrides=None, game_channel_prefs=prefs)
        order = candidates(s, config, game.playable[0].channel_id, game.start_utc)
        assert order[0] == last.channel_id, "the preferred collection is not tried first"
        assert set(order) == {f.channel_id for f in game.playable}
        nxt = next_channel(s, config, order[0], game.start_utc, {order[0]})
        assert nxt is not None and nxt.id == order[1] and nxt.stream_url


def test_a_programmes_backups_are_the_same_guide_channel_on_other_active_sources(db):
    from streamselect.core.database import ChannelDB, ProviderDB
    from streamselect.core.recording_fallback import candidates
    with db.session_scope() as s:
        for pid, active in (("p1", True), ("p2", True), ("off", False)):
            s.add(ProviderDB(id=pid, name=pid, type="xtream", url="http://example.com",
                             username="u", password="p", is_active=active))
        for cid, pid, epg in (("a", "p1", "news.one"), ("b", "p2", "news.one"),
                              ("c", "off", "news.one"), ("d", "p2", "other")):
            s.add(ChannelDB(id=cid, source_id=cid, provider_id=pid, name=cid, media_type="live",
                            epg_channel_id=epg))
    with db.session_scope() as s:
        config = SimpleNamespace(sport_settings_overrides=None, game_channel_prefs={})
        assert candidates(s, config, "a", now_utc()) == ["b"]


def test_a_call_from_a_worker_thread_runs_on_the_main_thread(qapp):
    from streamselect.gui.main_thread_call import MainThreadCall
    hop, ran = MainThreadCall(), []
    t = threading.Thread(target=lambda: hop.hop(lambda: ran.append(threading.current_thread())))
    t.start()
    t.join()
    deadline = time.monotonic() + 2
    while not ran and time.monotonic() < deadline:
        qapp.processEvents()
    assert ran == [threading.main_thread()], "the notice never reached the main thread"
