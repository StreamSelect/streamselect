"""The guide card has two steps, like a catalog refresh (owner, 2026-12-15).

"why not just have two sub tasks then like the regular refreshes do? [ ] download
guide (with the spinning or moving bar that has no %) and then the second task
that actually progresses". Downloading has no size to measure, so a busy bar;
saving counts up.
"""

from __future__ import annotations

from types import SimpleNamespace

from streamselect.core.config import Config
from streamselect.core.epg_fetch import GUIDE_STEPS
from streamselect.core.epg_manager import EpgManager
from streamselect.core.notifications import NotificationManager, StepStatus


def _get(nm, notif_id):
    return next(n for n in nm.notifications if n.id == notif_id)


def _card_for(qtbot, nm, notif_id):
    from streamselect.gui.notification_widget import NotificationCard
    card = NotificationCard(_get(nm, notif_id), Config())
    qtbot.addWidget(card)
    return card


def _statuses(nm, notif_id):
    return [status for _label, status in _get(nm, notif_id).steps]


def test_downloading_is_a_busy_first_step_and_saving_counts_up(qtbot):
    from streamselect.core.epg_fetch import guide_steps

    nm = NotificationManager()
    notif_id = nm.show_progress("EPG: Source", total=None, steps=guide_steps(0))
    host = SimpleNamespace(notifications=nm)
    assert [label for label, _s in _get(nm, notif_id).steps] == list(GUIDE_STEPS)

    EpgManager._do_progress_update(host, notif_id, 40_000, -1, "Parsing… 40,000 programmes")
    assert _statuses(nm, notif_id) == [StepStatus.ACTIVE, StepStatus.PENDING]
    card = _card_for(qtbot, nm, notif_id)
    assert card.progress_bar.maximum() == 0, "downloading draws a busy bar"

    EpgManager._do_progress_update(host, notif_id, 0, -1, "Matching channels to your streams…")
    assert _statuses(nm, notif_id) == [StepStatus.DONE, StepStatus.ACTIVE]

    EpgManager._do_progress_update(host, notif_id, 139_000, 278_000, "Saving 278,000 programmes…")
    card.update_notification(_get(nm, notif_id))
    assert card.progress_bar.maximum() == 100 and card.progress_bar.value() == 50

    EpgManager._do_progress_done(host, notif_id, "278,000 programmes loaded")
    assert _statuses(nm, notif_id) == [StepStatus.DONE, StepStatus.DONE]
