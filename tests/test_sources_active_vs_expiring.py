"""The Sources count: one box, the number of ACTIVE sources, its outline the
stage of the one nearest its date (owner, 2026-12-13).

A source can be active AND running out — different questions. An earlier
count used exclusive branches, so two working sources near renewal read
"No active sources" on an install that was working fine; the number here is
every enabled source whatever its subscription is doing.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from streamselect.gui import subscription_status as sub
from streamselect.gui.sidebar.sources_strip import source_badge

pytest.importorskip("PyQt6")

NOW = datetime(2026, 8, 25)


@pytest.fixture(autouse=True)
def _defaults():
    sub.apply_subscription_window(SimpleNamespace(subscription_late_percent=80,
                                                  subscription_urgent_days=7))


def _p(name="A", *, active=True, left=None, period=100):
    exp = NOW + timedelta(days=left) if left is not None else None
    return SimpleNamespace(name=name, is_active=active, account_exp_date=exp,
                           account_created_at=(exp - timedelta(days=period)) if exp else None)


@pytest.mark.parametrize("left, stage", [
    (50, "ok"),          # half the period gone
    (19, "late"),        # 81% gone, 19 days left
    (6, "urgent"),       # last 7 days
    (-1, "expired"),
])
def test_the_stage_follows_the_share_passed_and_the_days_left(left, stage):
    p = _p(left=left)
    assert sub.subscription_stage(p.account_exp_date, p.account_created_at, NOW) == stage


def test_with_no_start_date_only_the_days_apply():
    assert sub.subscription_stage(NOW + timedelta(days=10), None, NOW) == "ok"
    assert sub.subscription_stage(NOW + timedelta(days=3), None, NOW) == "urgent"


def test_the_thresholds_come_from_settings():
    sub.apply_subscription_window(SimpleNamespace(subscription_late_percent=40,
                                                  subscription_urgent_days=30))
    p = _p(left=50)
    assert sub.subscription_stage(p.account_exp_date, p.account_created_at, NOW) == "late"
    p = _p(left=25)
    assert sub.subscription_stage(p.account_exp_date, p.account_created_at, NOW) == "urgent"


def test_the_number_is_every_active_source_and_the_outline_the_worst():
    count, stage, tip = source_badge(
        [_p("A", left=50), _p("B", left=19), _p("C", left=6), _p("D", active=False, left=1)],
        NOW)
    assert count == 3, "an active source running out still counts as active"
    assert stage == "urgent", "the most urgent active source sets the outline"
    assert "B: expires" in tip and "C: expires" in tip
    assert "D" not in tip, "a disabled source running out needs nothing from you"


def test_an_enabled_source_past_its_date_is_the_worst_stage():
    assert source_badge([_p("A", left=19), _p("B", left=-2)], NOW)[1] == "expired"


def test_all_well_is_the_plain_box():
    assert source_badge([_p(left=50), _p(left=None)], NOW)[:2] == (2, "")


def test_none_active_is_the_alarm_and_none_at_all_is_quiet():
    assert source_badge([_p(active=False, left=50)], NOW) == (0, "expired", "No active sources")
    assert source_badge([], NOW) == (0, "", "No sources yet")


@pytest.mark.parametrize("left, token", [(50, "COLOR_BORDER"), (19, "COLOR_SUB_LATE"),
                                         (6, "COLOR_SUB_URGENT"), (-1, "COLOR_ERR")])
def test_the_box_outline_is_painted_in_the_stage_colour(qapp, monkeypatch, owned_widgets, left, token):
    from streamselect.gui import theme
    from streamselect.gui.sidebar import sources_strip

    monkeypatch.setattr(sources_strip, "datetime", SimpleNamespace(now=lambda: NOW))
    rows = [_p(left=left)]
    monkeypatch.setattr(sources_strip, "Data",
                        lambda db: SimpleNamespace(sources=SimpleNamespace(rows=lambda: rows)))
    strip = owned_widgets.own(sources_strip.SourcesStatusStrip(SimpleNamespace(), db=None))
    try:
        sheet = strip._count_lbl.styleSheet()
        assert f"border: 1px solid {getattr(theme, token)}" in sheet
        clock = "Material Design Icons" in strip._count_lbl.text()
        assert clock == (token != "COLOR_BORDER"), "a clock beside the number, never colour alone"
        assert strip._count_lbl.text().endswith("1")
    finally:
        strip.deleteLater()


def test_the_late_and_urgent_outlines_differ_from_the_plain_one_in_every_palette():
    from streamselect.gui.theme_palettes import PALETTES
    for name, pal in PALETTES.items():
        outlines = {pal["COLOR_BORDER"], pal["COLOR_SUB_LATE"], pal["COLOR_SUB_URGENT"], pal["COLOR_ERR"]}
        assert len(outlines) == 4, name
