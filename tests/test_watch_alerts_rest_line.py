"""The Watch Alerts heading counts every channel a programme is on, so the list under it must
account for them: past the user's limit, a last line says how many are left (2026-12-27).
It listed ten and stopped, with nothing to say so."""

from __future__ import annotations

from datetime import timedelta

from PyQt6.QtCore import Qt

from streamselect.gui.sidebar.alerts_common import _Airing
from tests.test_epg_upcoming_group import NOW, section  # noqa: F401


def _airings(live, later):
    on = [_Airing(3, "3m left", f"On {i}", f"l{i}", NOW + timedelta(minutes=20), NOW - timedelta(minutes=27), "")
          for i in range(live)]
    return on, [_Airing(i, "9:00 PM", f"Later {i}", f"u{i}", NOW + timedelta(hours=i + 1), None, "")
                for i in range(later)]


def _children(sec):
    top = sec.alerts_tree.topLevelItem(0)
    return [top.child(i) for i in range(top.childCount())]


def test_what_the_list_leaves_out_is_counted(section, tuned):  # noqa: F811
    on, later = _airings(4, 3)
    payload = {"empty_reason": "", "upcoming_only": {},
               "live_groups": {"g": {"title": "Hook", "live": on, "upcoming": later}}}
    tuned({"alert_channels": [5, 15]})
    section.alerts_tree.clear()  # as the loading seam does before it calls this
    section._populate_rows(payload)
    rows = _children(section)
    assert [r.data(0, Qt.ItemDataRole.UserRole) for r in rows] == ["l0", "l1", "l2", "l3", "u0", None]
    rest = rows[-1]
    assert rest.text(0) == "and 2 more" and not rest.flags() & Qt.ItemFlag.ItemIsSelectable
    assert section.alerts_tree.itemWidget(rest, 0) is None
    tuned({})
    section.alerts_tree.clear()  # as the loading seam does before it calls this
    section._populate_rows(payload)
    assert len(_children(section)) == 7 and not _children(section)[-1].text(0)
