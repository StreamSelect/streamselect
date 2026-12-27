"""Settings → Playback → Network: streams at once and stream re-checking.

Its own module because it is one cohesive group — how hard StreamSelect keeps trying a
source — and the tabs module was at its size pin when the re-check switch joined it.
"""
from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGroupBox

#: ``(what it says, Config.max_player_instances)``.
_AT_ONCE = (("One", 1), ("Two", 2), ("Three", 3), ("Four", 4),
            ("As many as the source says it allows", 0), ("No limit", -1))


def streams_at_once_combo() -> QComboBox:
    """How many streams the app opens from one source at the same time."""
    combo = QComboBox()
    for says, count in _AT_ONCE:
        combo.addItem(says, count)
    combo.setToolTip(
        "How many streams StreamSelect opens from one source at the same time: watching, "
        "recording and downloading all count. A source refuses more than your account allows.")
    return combo


def load_streams_at_once(dlg, config) -> None:
    """Show the stored number, adding one the list doesn't have rather than changing it."""
    combo, count = dlg._streams_at_once_combo, int(config.max_player_instances)
    if combo.findData(count) < 0:
        combo.addItem(str(count), count)
    combo.setCurrentIndex(combo.findData(count))


def build_network_group(dlg) -> QGroupBox:
    """Build the Network group, setting its controls as attributes on *dlg*."""
    net_group = QGroupBox("Network")
    net_form = QFormLayout(net_group)
    net_form.setSpacing(8)

    dlg._streams_at_once_combo = streams_at_once_combo()
    net_form.addRow("Streams at once from one source:", dlg._streams_at_once_combo)

    dlg._stream_retry_checks_check = QCheckBox(
        "Re-check streams that failed to play"
    )
    dlg._stream_retry_checks_check.setToolTip(
        "Keep re-trying streams that failed, in the background, and tell you\n"
        "in Watch Alerts when one plays again. Each re-check is a real stream\n"
        "connection: on an account with one connection it can block your own\n"
        "playback, so this is off by default."
    )
    net_form.addRow(dlg._stream_retry_checks_check)

    dlg._recheck_failed_on_refresh_check = QCheckBox(
        "Re-check failed streams on source refresh"
    )
    dlg._recheck_failed_on_refresh_check.setToolTip(
        "When a source finishes refreshing, immediately re-probe any of its\n"
        "streams that previously failed (flagged/degraded/dead) instead of\n"
        "waiting for the background retry checker's own schedule. Recovered\n"
        "streams are restored to full visibility right away."
    )
    net_form.addRow(dlg._recheck_failed_on_refresh_check)
    # Depends on the switch above: no re-checking means none on refresh either.
    dlg._stream_retry_checks_check.toggled.connect(
        dlg._recheck_failed_on_refresh_check.setEnabled)

    return net_group
