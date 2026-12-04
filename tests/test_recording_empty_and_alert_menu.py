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
                             recording_pad_start_seconds=0, recording_pad_end_seconds=0)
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

    manager._empty[rid] = (30, 0.0)
    manager._note_empty(rid, "x", got_bytes=False)
    assert manager._empty[rid][1] - time.monotonic() <= EMPTY_RETRY_CAP_SECONDS
    manager._note_empty(rid, "x", got_bytes=True)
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

