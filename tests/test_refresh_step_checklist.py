"""Behavioral tests for the source-refresh step checklist.

Covers:
- ``_advance_steps``: message→step-status mapper marks the right step active /
  prior steps done as the progress percentage increases.
- ``NotificationCard`` with steps renders a row per step with the right glyph.
- The card never carries guide steps: the guide has its own card.
- ``NotificationManager.set_steps`` updates the step list and notifies listeners.
"""

from __future__ import annotations

import pytest

from streamselect.core.notifications import Notification, NotificationManager, NotificationType, StepStatus
from streamselect.gui.main_window_providers import (
    _STEP_FETCH,
    _STEP_STORE,
    _STEP_PARSE,
    _advance_steps,
    _make_steps,
)


# ── Helper ────────────────────────────────────────────────────────────────────

def _status(steps: list, label: str) -> StepStatus:
    """Return the status for *label* in *steps*."""
    return dict(steps)[label]


# ── _make_steps ───────────────────────────────────────────────────────────────

class TestMakeSteps:
    def test_base_steps_no_epg(self):
        steps = _make_steps()
        labels = [lbl for lbl, _ in steps]
        assert labels == [_STEP_FETCH, _STEP_STORE, _STEP_PARSE]

    def test_all_start_pending(self):
        for _, status in _make_steps():
            assert status == StepStatus.PENDING

    def test_the_guide_is_not_a_step_on_this_card(self):
        """The guide shows on its own card, so this one completes with the channels."""
        labels = [lbl for lbl, _ in _make_steps()]
        assert labels == [_STEP_FETCH, _STEP_STORE, _STEP_PARSE]


class TestAdvanceSteps:
    """Tests execute the mapper and assert which step is active/done after each
    phase transition — these are the concrete regressions the mapper must not break.
    """

    def _base(self) -> list:
        return _make_steps()

    def test_early_fetch_phase_fetch_is_active(self):
        steps = _advance_steps(self._base(), "Connecting…", 5)
        assert _status(steps, _STEP_FETCH) == StepStatus.ACTIVE
        assert _status(steps, _STEP_STORE) == StepStatus.PENDING
        assert _status(steps, _STEP_PARSE) == StepStatus.PENDING

    def test_mid_fetch_phase(self):
        """pct=10 is mid-way through _BAND_FETCH=(0,15) — fetch still active."""
        steps = _advance_steps(self._base(), "Fetching VOD content…", 10)
        assert _status(steps, _STEP_FETCH) == StepStatus.ACTIVE
        assert _status(steps, _STEP_STORE) == StepStatus.PENDING

    def test_at_22_fetch_done_store_active(self):
        """pct=22 (_BAND_STORE[1]) means channels fetched and storing just completed."""
        steps = _advance_steps(self._base(), "Stored 10,000 channels", 22)
        assert _status(steps, _STEP_FETCH) == StepStatus.DONE
        assert _status(steps, _STEP_STORE) == StepStatus.ACTIVE
        assert _status(steps, _STEP_PARSE) == StepStatus.PENDING

    def test_storing_batch_progress(self):
        """In-progress store batches (pct 15-22) keep store active."""
        steps = _advance_steps(self._base(), "Storing channels (5,000/10,000)...", 18)
        assert _status(steps, _STEP_FETCH) == StepStatus.DONE
        assert _status(steps, _STEP_STORE) == StepStatus.ACTIVE
        assert _status(steps, _STEP_PARSE) == StepStatus.PENDING

    def test_at_38_detecting_prefixes_store_done_parse_active(self):
        """pct=38 (_BAND_PREFIX[0]) — prefix phase boundary."""
        steps = _advance_steps(self._base(), "Detecting channel prefixes…", 38)
        assert _status(steps, _STEP_FETCH) == StepStatus.DONE
        assert _status(steps, _STEP_STORE) == StepStatus.DONE
        assert _status(steps, _STEP_PARSE) == StepStatus.ACTIVE

    def test_categorizing_content_triggers_parse_active(self):
        steps = _advance_steps(self._base(), "Categorizing content (PPV/Events/Sports)…", 30)
        assert _status(steps, _STEP_PARSE) == StepStatus.ACTIVE

    def test_at_97_filter_stats_all_channel_steps_done(self):
        steps = _advance_steps(self._base(), "Updating filter statistics…", 97)
        assert _status(steps, _STEP_FETCH) == StepStatus.DONE
        assert _status(steps, _STEP_STORE) == StepStatus.DONE
        assert _status(steps, _STEP_PARSE) == StepStatus.DONE

    def test_at_100_loaded_all_done(self):
        steps = _advance_steps(self._base(), "Loaded 10,000 channels", 100)
        assert _status(steps, _STEP_FETCH) == StepStatus.DONE
        assert _status(steps, _STEP_STORE) == StepStatus.DONE
        assert _status(steps, _STEP_PARSE) == StepStatus.DONE


class TestNotificationManagerSetSteps:
    def test_set_steps_updates_notification_and_notifies(self):
        """set_steps mutates the step list and fires listeners."""
        received: list[list] = []
        mgr = NotificationManager()
        mgr.add_listener(lambda notifs: received.append(notifs))

        notif_id = mgr.show_progress(
            title="Refreshing MySource",
            steps=_make_steps(),
        )
        received.clear()  # discard the show() notification

        new_steps = _advance_steps(_make_steps(), "Fetching VOD content…", 10)
        mgr.set_steps(notif_id, new_steps)

        # Listener must have fired
        assert len(received) == 1

        # The notification's step list must reflect the new state
        notif = mgr.notifications[0]
        assert notif.steps is not None
        assert _status(notif.steps, _STEP_FETCH) == StepStatus.ACTIVE

    def test_show_progress_without_steps_backward_compatible(self):
        """show_progress without steps= still creates a plain progress notification."""
        mgr = NotificationManager()
        notif_id = mgr.show_progress(title="Test", total=100)
        notif = mgr.notifications[0]
        assert notif.steps is None
        assert notif.progress == 0.0


# ── NotificationCard rendering ────────────────────────────────────────────────

@pytest.fixture()
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class TestNotificationCardSteps:
    """Tests construct NotificationCard directly and assert widget state.

    The card is the main-thread-only half — this is what regressions affect.
    """

    @pytest.fixture(autouse=True)
    def _destroy_parents(self):
        from tests.conftest import destroy_widget

        self._parents = []
        yield
        destroy_widget(*self._parents)

    def _make_card(self, qapp, steps):
        from PyQt6.QtWidgets import QWidget
        from streamselect.core.config import Config
        from streamselect.gui.notification_widget import NotificationCard

        notif = Notification(
            title="Refreshing MySource",
            type=NotificationType.PROGRESS,
            steps=steps,
        )
        parent = QWidget()
        card = NotificationCard(notif, Config(), parent)
        card._parent_keepalive = parent
        self._parents.append(parent)
        return card

    def test_step_rows_created_for_each_step(self, qapp):
        """One _StepRow widget per step label."""
        steps = _make_steps()
        card = self._make_card(qapp, steps)
        assert len(card._step_rows) == 3  # FETCH, STORE, PARSE

    def test_pending_step_has_pending_glyph(self, qapp):
        """A PENDING step row carries the migration_pending_icon glyph."""
        steps = _make_steps()
        card = self._make_card(qapp, steps)
        assert _is_step(card._step_rows[0], "PENDING")

    def test_active_step_has_progress_glyph(self, qapp):
        """An ACTIVE step row carries the notification_progress_icon glyph."""
        steps = _advance_steps(_make_steps(), "Connecting…", 5)
        card = self._make_card(qapp, steps)
        # Step 0 = FETCH = ACTIVE at pct 5
        assert _is_step(card._step_rows[0], "ACTIVE")

    def test_done_step_has_done_glyph(self, qapp):
        """A DONE step row carries the migration_done_icon glyph."""
        steps = _advance_steps(_make_steps(), "Stored 10,000 channels", 70)
        card = self._make_card(qapp, steps)
        # Step 0 = FETCH = DONE at pct 70 (in_storing → True)
        assert _is_step(card._step_rows[0], "DONE")

    def test_no_steps_card_has_progress_bar_not_step_rows(self, qapp):
        """A card without steps renders the classic progress bar."""
        from PyQt6.QtWidgets import QWidget
        from streamselect.core.config import Config
        from streamselect.gui.notification_widget import NotificationCard

        notif = Notification(
            title="Plain progress",
            type=NotificationType.PROGRESS,
        )
        parent = QWidget()
        card = NotificationCard(notif, Config(), parent)

        assert hasattr(card, 'progress_bar'), "classic card must have a progress_bar"
        assert len(card._step_rows) == 0

    def test_steps_card_also_has_progress_bar(self, qapp):
        """A card with steps AND a progress value must render BOTH the progress bar
        and the step rows — they are no longer mutually exclusive.

        Regression: previously the ``if steps is not None`` branch skipped the
        progress bar entirely, so the overall percentage was hidden during refresh.
        """
        steps = _make_steps()
        card = self._make_card(qapp, steps)

        # Both must be present
        assert hasattr(card, 'progress_bar'), (
            "card with steps must still have a progress_bar widget"
        )
        assert len(card._step_rows) == 3, (
            "card with steps must still render one row per step"
        )

    def test_progress_bar_updates_when_steps_present(self, qapp):
        """update_notification advances the progress bar even when steps are present."""
        from PyQt6.QtWidgets import QWidget
        from streamselect.core.config import Config
        from streamselect.gui.notification_widget import NotificationCard

        notif = Notification(
            title="Refreshing MySource",
            type=NotificationType.PROGRESS,
            progress=0.0,
            steps=_make_steps(),
        )
        parent = QWidget()
        card = NotificationCard(notif, Config(), parent)

        assert card.progress_bar.value() == 0

        # Simulate progress arriving mid-refresh
        notif.progress = 0.5
        notif.steps = _advance_steps(_make_steps(), "Connecting…", 5)
        card.update_notification(notif)

        assert card.progress_bar.value() == 50, (
            "progress bar must advance when update_notification is called on a card "
            "that also has steps"
        )

    def test_three_step_rows(self, qapp):
        """Three step rows: the channel work only."""
        steps = _make_steps()
        card = self._make_card(qapp, steps)
        assert len(card._step_rows) == 3

    def test_update_notification_advances_row_glyph(self, qapp):
        """update_notification transitions a PENDING row to ACTIVE in-place."""

        steps = _make_steps()
        card = self._make_card(qapp, steps)

        # Initially the FETCH row is PENDING
        assert _is_step(card._step_rows[0], "PENDING")

        # Simulate progress update
        new_steps = _advance_steps(steps, "Connecting…", 5)
        card.notification.steps = new_steps
        card.update_notification(card.notification)

        # Now FETCH should show the ACTIVE (progress) glyph
        assert _is_step(card._step_rows[0], "ACTIVE")

    def test_update_notification_rebuilds_rows_on_count_change(self, qapp):
        """A step list of another length rebuilds the row list."""
        steps_3 = _make_steps()
        card = self._make_card(qapp, steps_3)
        assert len(card._step_rows) == 3

        steps_4 = steps_3 + [("Extra", StepStatus.PENDING)]
        card.notification.steps = steps_4
        card.update_notification(card.notification)
        assert len(card._step_rows) == 4


def _is_step(row, status_name: str) -> bool:
    """The row shows the icon for *status_name*: the same cached pixmap the
    widget draws (role + state colour), compared by cache key."""
    from streamselect.core.notifications import StepStatus
    from streamselect.gui import icon_utils, notification_widget as nw
    status = StepStatus[status_name]
    want = icon_utils.role_pixmap(nw._STEP_ROLE[status], nw._step_color()[status], 12)
    return row._glyph.pixmap().cacheKey() == want.cacheKey()
