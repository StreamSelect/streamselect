"""The two-second look at what is downloading and recording.

One read on a worker, handed to every place that shows it. It used to run on the UI
thread, where a slow recordings disk stalled the whole window.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, NamedTuple

from loguru import logger

from streamselect.core.recording_manager import recordings_dir
from streamselect.gui.source_label import source_label

if TYPE_CHECKING:                                    # pragma: no cover
    from streamselect.core.recording_manager import RecordingProgress


class TransferSnapshot(NamedTuple):
    """One read of everything transferring, for every place that shows it."""

    downloads: list
    gate_lines: list
    recordings: "list[RecordingProgress]"
    finished: "list[RecordingProgress]"
    source_names: dict[str, str]
    free_bytes: int


class _TransferRefreshMixin:
    """Reading and showing transfers; part of ``_DownloadsMixin``."""

    def _refresh_transfer_sections(self) -> None:
        """Read what is transferring off the UI thread, then show it.

        One read at a time: a tick that finds one still running (a slow disk) lets it
        finish, and a change made meanwhile (a Pause click) is read right after it.
        """
        if self.__dict__.get("_transfers_reading"):
            self._transfers_changed = True
            return
        self._transfers_reading, self._transfers_changed = True, False
        self._run_data(self._read_transfers, self._show_transfers,
                       on_error=self._on_transfers_unread)

    def _read_transfers(self, data) -> TransferSnapshot:
        """Worker: the managers' rows, and whether their files are still there."""
        # Downloads only when its section is built (developer mode).
        shown = "downloads" in (self.__dict__.get("sidebar_sections") or {})
        active = self.recording_manager.progress()
        recording = {r.provider_id for r in active if r.state == "recording"}
        free = 0
        if recording:
            try:
                free = shutil.disk_usage(recordings_dir(self.config)).free
            except OSError:
                pass    # silent: the notice then says 0.0 GB free, as a full disk would
        cards = {pid: data.sources.card(pid) for pid in recording}
        return TransferSnapshot(
            downloads=self.download_manager.progress() if shown else [],
            gate_lines=self.download_manager.connection_gate_lines() if shown else [],
            recordings=active, finished=self.recording_manager.finished(),
            source_names={pid: source_label(card["name"] if card else None)
                          for pid, card in cards.items()},
            free_bytes=free)

    def _on_transfers_unread(self, exc: Exception) -> None:
        # The sections keep their last rows; the next tick reads again.
        logger.error("could not read the downloads and recordings: {}", exc)
        self._transfers_reading = False

    def _show_transfers(self, read: TransferSnapshot) -> None:
        """Hand one read to everything that shows transfers: the two sidebar sections,
        Watch Alerts, the guide, Sports, and the notice of a running recording.

        A section the user hid is simply not built, so each is looked up.
        """
        self._transfers_reading = False
        sections = self.__dict__.get("sidebar_sections") or {}
        downloads = sections.get("downloads")
        if downloads is not None:
            try:
                downloads.refresh_progress(read.downloads, gate_lines=read.gate_lines)
            except Exception:
                logger.exception("could not refresh the Downloads section")

        recording_rows, finished_rows = read.recordings, read.finished
        recordings = sections.get("recordings")
        if recordings is not None:
            try:
                recordings.refresh_progress(recording_rows + finished_rows)
            except Exception:
                logger.exception("could not refresh the Recordings section")
        alerts = sections.get("alerts")
        if alerts is not None:
            try:
                alerts.refresh_recording_indicators(recording_rows)
            except Exception:
                logger.exception("could not refresh Watch Alerts recording indicators")
        epg_view = self.__dict__.get("epg_view")
        if epg_view is not None:
            try:
                epg_view.refresh_recording_indicators(recording_rows)
            except Exception:
                logger.exception("could not refresh EPG recording indicators")
        sports_view = self.__dict__.get("sports_view")
        if sports_view is not None:      # REC / SAVED on its games: active and finished
            try:
                sports_view.refresh_recording_indicators(recording_rows + finished_rows)
            except Exception:
                logger.exception("could not refresh Sports recording tags")
        try:
            self._refresh_recording_notifications(
                recording_rows, read.source_names, read.free_bytes)
        except Exception:
            logger.exception("could not refresh the persistent recording notice")
        if self.__dict__.get("_transfers_changed"):
            self._refresh_transfer_sections()
