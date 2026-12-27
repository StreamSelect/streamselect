"""Pieces the Guide's tabs share: the record handlers, the category dialog, and :class:`ProgrammeRef`. Imports nothing from ``epg_view``."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from PyQt6.QtCore import Qt

from PyQt6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from streamselect.gui.dialog_chrome import dialog_buttons

# ---------------------------------------------------------------------------
# Qt item-data roles shared across all EPG tree widgets
# ---------------------------------------------------------------------------

#: A programme row's raw UTC-naive start/stop on a tree item: what the channel menu
#: records is THIS row, not "now". +8/+9, clear of the tree's other roles.
_PROG_START_ROLE   = Qt.ItemDataRole.UserRole + 8
_PROG_STOP_ROLE    = Qt.ItemDataRole.UserRole + 9


# ---------------------------------------------------------------------------
# Delegate — progress bar in the Remaining column
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ProgrammeRef:
    """One programme on one channel, for the right-click menu: what to record, track or hide."""

    channel_id: str
    title: str
    start: "datetime | None"
    stop: "datetime | None"


# ---------------------------------------------------------------------------
# "record_programme"/"record_window" handlers
# ---------------------------------------------------------------------------

def add_record_programme_handler(handlers: dict, ctx, host, cid: str) -> None:
    """Register the EPG surfaces' record handlers — one block for every guide list.

    "record_window" (Option B) needs no programme identity at all, so it is
    registered unconditionally; "record_programme" (REC-3) only when *ctx*
    actually carries a programme window — a channel with no
    programme under the pointer has none.

    Direct calls, not ``hasattr``: both ``record_channel_window`` and
    ``schedule_recording_from_programme`` are real ``MainWindow`` methods
    (``main_window_downloads.py``); a skeleton test host gets them from the
    shared conftest factory (the project rules: never a ``hasattr`` guard in
    production to satisfy a skeleton — wire the shared factory instead).

    Args:
        handlers: The surface's handler dict, mutated in place.
        ctx: The built ``ChannelMenuContext`` — read for
            ``programme_start``/``programme_end``/``programme_title``.
        host: The resolved menu host (``self._host()``), carrying
            ``record_channel_window``/``schedule_recording_from_programme``.
        cid: The single selected channel id.
    """
    handlers["record_window"] = lambda c=cid: host.record_channel_window(c)

    if ctx.programme_start is None or ctx.programme_end is None:
        return

    def _record_h(c=cid, s=ctx.programme_start, e=ctx.programme_end,
                  t=ctx.programme_title):
        host.schedule_recording_from_programme(c, s, e, t)

    handlers["record_programme"] = _record_h


class _AssignCategoryDialog(QDialog):
    """Lets the user pick or type a category code to assign to selected channels."""

    def __init__(self, known: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Assign Category")
        self.setModal(True)
        self.setMinimumWidth(300)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.setContentsMargins(12, 12, 12, 12)

        lay.addWidget(QLabel("Category code (e.g. BEIN, US, UK, NHL):"))

        self._edit = QLineEdit()
        self._edit.setClearButtonEnabled(True)
        self._edit.setPlaceholderText("Type a code or pick from list below…")
        lay.addWidget(self._edit)

        from PyQt6.QtWidgets import QComboBox
        combo = QComboBox()
        combo.addItem("— pick existing —")
        combo.addItems(known)
        combo.currentIndexChanged.connect(
            lambda i: self._edit.setText(combo.currentText()) if i > 0 else None
        )
        lay.addWidget(combo)

        lay.addWidget(dialog_buttons(self))

    def category_code(self) -> str:
        return self._edit.text().strip().upper()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_iso(ts_str: str) -> datetime:
    """Parse ISO timestamp string to naive datetime (UTC)."""
    try:
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except (ValueError, TypeError):
        return datetime.min
