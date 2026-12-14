"""Sources status strip — compact, always-visible summary above Settings.

Wave 6: Sources leaves the reorderable sidebar section stack.  This one-line
strip (NOT a ``CollapsibleSection``) is pinned above the Settings button and
shows the active-source count in an outlined box; clicking it opens the full
:class:`~streamselect.gui.sources_manager_view.SourcesManagerView`.  The old
per-provider list/actions moved there — this widget only ever shows the
aggregate.

Reuses the SAME subscription stage the provider rows use
(``subscription_status.subscription_stage`` — single source of truth), so the
box's outline always agrees with the colour a source shows in the manager.
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from streamselect.data.layer import Data
from streamselect.gui import cursor_affordance
from streamselect.gui import icon_utils as _icon_utils
from streamselect.gui import theme as _theme

if TYPE_CHECKING:
    from streamselect.core.config import Config
    from streamselect.core.database import Database


#: Worst first: the stage that sets the box's outline.
_RANK = ("expired", "urgent", "late")
#: Outline colour token NAME per stage; "" is the plain box.
_OUTLINE = {"expired": "COLOR_ERR", "urgent": "COLOR_SUB_URGENT", "late": "COLOR_SUB_LATE",
            "": "COLOR_BORDER"}


def source_badge(providers: list, now: datetime) -> tuple[int, str, str]:
    """``(active count, worst stage, tooltip)`` for the strip's one box.

    The number is every ACTIVE source; the outline says how near the most
    urgent of them is to its date (owner, 2026-12-13: one box, "the outline
    changes based on the status"). Only active sources count: a disabled one
    running out needs nothing from you. None active while sources exist is
    the alarm, drawn like an expired one.
    """
    from streamselect.core.time_display import date_text
    from streamselect.gui.subscription_status import subscription_stage

    active = [p for p in providers if p.is_active]
    lines, worst = [], ""
    for p in active:
        stage = subscription_stage(p.account_exp_date, p.account_created_at, now)
        if stage not in _RANK:
            continue
        if not worst or _RANK.index(stage) < _RANK.index(worst):
            worst = stage
        when = date_text(p.account_exp_date)
        days = (p.account_exp_date - now).days
        lines.append(f"{p.name}: expired {when}" if stage == "expired" else
                     f"{p.name}: expires {when} ({days} day{'s' if days != 1 else ''})")
    if providers and not active:
        return 0, "expired", "No active sources"
    if not providers:
        return 0, "", "No sources yet"
    head = f"{len(active)} active source{'s' if len(active) != 1 else ''}"
    return len(active), worst, "\n".join([head, *lines])


class SourcesStatusStrip(QWidget):
    """One-line "Sources" summary + Refresh All, pinned above Settings.

    Emits ``clicked`` when the strip itself (not the Refresh button) is
    pressed — the host wires this to open the Sources manager view.
    """

    clicked = pyqtSignal()
    refreshAllClicked = pyqtSignal()

    def __init__(self, config: "Config", db: "Database", parent=None):
        super().__init__(parent)
        self.config = config
        self.db = db

        self.setObjectName("sourcesStatusStrip")
        _theme.style(self, "SOURCES_STRIP")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip("Open the Sources manager")
        cursor_affordance.set_clickable(self)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 8, 7)
        layout.setSpacing(6)

        title = QLabel(f"{_icon_utils.role_html('provider')} Sources")
        title.setTextFormat(Qt.TextFormat.RichText)
        _theme.style(title, "SOURCES_STRIP_TITLE")
        # Never narrower than its own text: at the sidebar's width the layout
        # squeezed it to "Sourc" (user report, Q12). The summary gives way instead.
        title.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        layout.addWidget(title)

        layout.addStretch(1)
        # The count, right-aligned in the outlined box every section header uses;
        # the outline (and a clock) says a source is running out.
        self._stage = ""
        self._count_lbl = QLabel("")
        self._count_lbl.setTextFormat(Qt.TextFormat.RichText)   # carries the clock
        self._count_lbl.setFixedHeight(20)                       # structural — matches its peers
        _theme.style_fn(self._count_lbl, self._count_sheet)
        layout.addWidget(self._count_lbl)

        self._refresh_btn = _icon_utils.icon_button(
            "refresh", "Refresh all sources", style="RECIPE_SAVED_ICON_BTN"
        )
        self._refresh_btn.setFixedSize(22, 20)
        self._refresh_btn.setFlat(True)
        cursor_affordance.set_clickable(self._refresh_btn)
        self._refresh_btn.clicked.connect(self._on_refresh_clicked)
        layout.addWidget(self._refresh_btn)

        self.refresh()

    # ------------------------------------------------------------------ #
    # Interaction                                                          #
    # ------------------------------------------------------------------ #
    def _on_refresh_clicked(self) -> None:
        self.refreshAllClicked.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 — Qt override
        """A click anywhere on the strip except the Refresh button opens the
        manager. Qt routes the press to the button first when it's the target,
        so this only fires for the rest of the strip."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    # ------------------------------------------------------------------ #
    # State                                                                #
    # ------------------------------------------------------------------ #
    def set_busy(self, busy: bool) -> None:
        """Disable the Refresh All button while a refresh sweep is in flight
        (wired to ``RefreshQueueManager.queue_changed`` by the host)."""
        self._refresh_btn.setEnabled(not busy)
        self._refresh_btn.setToolTip("Refreshing sources…" if busy else "Refresh all sources")

    def refresh(self) -> None:
        """Recompute the active/expiring summary from live provider state.

        A synchronous small read (the ``providers`` table is a handful of rows,
        not a large corpus scan) — matches the existing sidebar-section
        precedent for this exact query.
        """
        providers = Data(self.db).sources.rows()
        count, self._stage, tip = source_badge(providers, datetime.now())
        clock = f"{_icon_utils.role_html('subscription_expiring')} " if self._stage else ""
        self._count_lbl.setText(f"{clock}{count}")
        self._count_lbl.setToolTip(tip)
        _theme.style_fn(self._count_lbl, self._count_sheet)

    def _count_sheet(self) -> str:
        """The header count box, its outline in the worst stage's colour."""
        outline = getattr(_theme, _OUTLINE[self._stage])
        return (f"background: {_theme.COLOR_BG_CARD}; color: {_theme.COLOR_TEXT};"
                f" border: 1px solid {outline}; border-radius: {_theme.RADIUS_SM};"
                f" padding: 0px 7px; font-size: {_theme.FONT_SM}; font-weight: 600;")
