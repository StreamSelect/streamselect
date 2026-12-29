"""Correcting a wrong audio language: read the tracks, ask, store, show it.

Asked for by the right-click menus and the details pane's Audio line. *host* is the
MainWindow; the reading and storing happen off the UI thread.
"""
from __future__ import annotations

from typing import Any

from loguru import logger
from PyQt6.QtCore import Qt

from streamselect.gui.audio_language_dialog import AudioLanguageDialog


def open_for(host: Any, content_id: str) -> None:
    """Open the window for a movie's, channel's or episode's audio."""
    if not content_id:
        return
    host._run_data(lambda data: data.details.audio_languages(content_id),
                   lambda audio: _ask(host, audio),
                   on_error=lambda e: _failed(host, "Audio languages not read", e))


def _ask(host: Any, audio) -> None:
    if audio is None:
        host.status("Play it once, or press Get stream details, so its audio tracks are known",
                    ms=6000, level="warn")
        return
    dialog = AudioLanguageDialog(audio, host)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.accepted.connect(lambda: _store(
        host, audio.content_id, dialog.languages(), dialog.whole_series.isChecked()))
    dialog.open()


def _store(host: Any, content_id: str, languages: list, whole_series: bool) -> None:
    def stored(_none) -> None:
        host.status("Audio language corrected" if any(languages) else "Using the file's audio languages",
                    ms=4000)
        _show(host, content_id)

    host._run_data(lambda data: data.details.correct_audio(content_id, languages, whole_series),
                   stored, on_error=lambda e: _failed(host, "Audio language not stored", e))


def _show(host: Any, content_id: str) -> None:
    """Redraw what is on screen: the title's facts and tags, and its versions' buttons."""
    pane = host.details_pane
    if getattr(pane.current_episode, "id", None) == content_id:
        host._load_stream_info(content_id)
    elif pane.current_channel is not None:
        host._on_channel_tags_requested(pane.current_channel.id)
        host._fetch_channel_versions(pane.current_channel.id)


def _failed(host: Any, what: str, error: Exception) -> None:
    logger.warning("{}: {}", what, error)
    host.status("Couldn't save that. Try again in a moment" if "stored" in what
                else "Couldn't read the audio languages", ms=6000, level="warn")
