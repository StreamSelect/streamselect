"""A progress notification: no "41 / 100 (41%)" line, and its percentage beside the bar.

Owner, 2026-12-10: the line repeated the bar, and the percentage drawn INSIDE the
bar vanished past 50% (light text on the light fill). Rendered check: the card is
shown at 53% and its labels and their painted geometry are read.
"""

from __future__ import annotations

import re

import pytest


@pytest.fixture()
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_a_refresh_at_53_percent_shows_its_percentage_beside_the_bar(qapp):
    from dataclasses import replace

    from PyQt6.QtWidgets import QLabel, QProgressBar

    from streamselect.core.config import Config
    from streamselect.core.notifications import Notification, NotificationType
    from streamselect.gui.notification_widget import NotificationCard
    from tests.conftest import destroy_widget

    n = Notification(title="Refreshing One (live, movies and series)",
                     type=NotificationType.PROGRESS, progress=0.0,
                     progress_current=0, progress_total=100)
    card = NotificationCard(n, Config())
    try:
        card.update_notification(replace(n, progress=0.53, progress_current=53))
        card.resize(420, card.sizeHint().height())
        card.show()
        qapp.processEvents()

        bar = card.findChild(QProgressBar)
        assert bar.isVisible() and bar.value() == 53
        assert not bar.isTextVisible(), "text on the bar is unreadable over the fill"
        shown = {w.text(): w for w in card.findChildren(QLabel) if w.isVisible()}
        assert not [t for t in shown if re.search(r"\d+\s*/\s*\d+", t)], list(shown)
        percent = shown.get("53%")
        assert percent is not None, list(shown)
        bar_rect = bar.geometry()
        pct_rect = percent.geometry()
        assert pct_rect.left() >= bar_rect.right(), (bar_rect, pct_rect)
        assert pct_rect.width() > 0 and pct_rect.height() > 0
    finally:
        destroy_widget(card)


def test_the_metadata_scan_shows_its_count_beside_the_bar(qapp):
    """Same bar, same problem: the scan's "done / total" was drawn on the bar."""
    from types import SimpleNamespace

    from PyQt6.QtWidgets import QProgressBar

    from streamselect.gui.metadata_enrichment_view import MetadataEnrichmentView
    from tests.conftest import destroy_widget

    view = MetadataEnrichmentView(SimpleNamespace(config=SimpleNamespace()))
    try:
        view._render_progress(530, 1000, "")
        view.resize(700, 500)
        view.show()
        qapp.processEvents()
        bar = view.findChild(QProgressBar)
        assert not bar.isTextVisible() and bar.value() == 530
        count = view._progress_count
        assert count.isVisible() and count.text() == "530 / 1,000"
        assert count.mapTo(view, count.rect().topLeft()).x() >= \
            bar.mapTo(view, bar.rect().topRight()).x()
    finally:
        destroy_widget(view)


def test_a_progress_with_no_total_yet_is_a_busy_bar_not_zero_percent(qapp):
    """The guide download, its parse and clearing the old guide have no fraction yet:
    the bar is busy, with no "0%" beside it, until the first real fraction."""
    from PyQt6.QtWidgets import QProgressBar

    from streamselect.core.config import Config
    from streamselect.core.notifications import NotificationManager
    from streamselect.gui.notification_widget import NotificationCard
    from tests.conftest import destroy_widget

    nm = NotificationManager()
    nid = nm.show_progress(title="EPG: One", total=None)
    n = next(x for x in nm.notifications if x.id == nid)
    card = NotificationCard(n, Config())
    try:
        card.show()
        qapp.processEvents()
        bar = card.findChild(QProgressBar)
        assert bar.maximum() == 0, "no fraction yet must be a busy bar"
        assert card.progress_percent.isHidden()
    finally:
        destroy_widget(card)
