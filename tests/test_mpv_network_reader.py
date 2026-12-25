"""mpv 0.42's own network code ignores the reconnect options, so playback turns it off,
but only for an mpv that knows the flag: an unknown one stops mpv from starting."""

from __future__ import annotations

import pytest

from streamselect.core.players import mpv_args, mpv_binary
from streamselect.core.players.mpv_args import FFMPEG_NETWORK_FLAG, RECONNECT_FLAG, stream_args


@pytest.fixture
def fake_mpv(tmp_path, monkeypatch):
    """An executable that accepts or refuses ``--curl-enabled`` as mpv does, counting its runs."""
    def make(knows_flag: bool):
        script, runs = tmp_path / f"mpv-{knows_flag}", tmp_path / "runs"
        refuse = "" if knows_flag else 'for a in "$@"; do case "$a" in --curl-*) exit 1;; esac; done\n'
        script.write_text(f'#!/bin/sh\necho run >> "{runs}"\n{refuse}exit 0\n')
        script.chmod(0o755)
        monkeypatch.setattr(mpv_binary, "_MPV_BINARY_CACHE", str(script))
        monkeypatch.setattr(mpv_args, "accepts_flag", mpv_binary.accepts_flag)
        return runs
    return make


def test_a_new_mpv_is_told_to_use_the_reader_that_reconnects(fake_mpv):
    runs = fake_mpv(True)
    args = stream_args()
    assert FFMPEG_NETWORK_FLAG in args and RECONNECT_FLAG in args
    stream_args()
    assert runs.read_text().count("run") == 1, "asked once, not on every play"


def test_an_older_mpv_never_gets_a_flag_it_does_not_know(fake_mpv):
    fake_mpv(False)
    assert FFMPEG_NETWORK_FLAG not in stream_args()


def test_a_missing_mpv_is_not_an_error_here(monkeypatch, tmp_path):
    monkeypatch.setattr(mpv_binary, "_MPV_BINARY_CACHE", str(tmp_path / "none"))
    assert mpv_binary.accepts_flag(FFMPEG_NETWORK_FLAG) is False
