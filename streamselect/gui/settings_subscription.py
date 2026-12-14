"""Settings ▸ Sidebar ▸ Subscriptions: when a subscription counts as running out.

Its own module, like ``settings_text_size``, so the settings files (pinned at
their size) gain one call each rather than a block. The two values colour a
subscription everywhere it is shown — the Sources count in the sidebar, the
Sources manager and the source editor — through ``subscription_status``.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QFormLayout, QGroupBox, QSpinBox


def build_widgets(dlg) -> None:
    """Create the two spin boxes on *dlg* (no layout; see :func:`group`)."""
    dlg._sub_late_spin = QSpinBox()
    dlg._sub_late_spin.setRange(10, 99)
    dlg._sub_late_spin.setSuffix(" %")
    dlg._sub_late_spin.setToolTip(
        "A source's count outline turns purple once this much of its subscription "
        "period has passed.")
    dlg._sub_urgent_spin = QSpinBox()
    dlg._sub_urgent_spin.setRange(1, 90)
    dlg._sub_urgent_spin.setSuffix(" days")
    dlg._sub_urgent_spin.setToolTip(
        "A source's count outline turns pink in the last this-many days before it "
        "expires.")


def group(dlg) -> QGroupBox:
    """The Subscriptions group, its widgets built on *dlg*. On the Sidebar page
    because the sidebar's Sources count is where it shows first (the Interface
    page was already at its height limit)."""
    build_widgets(dlg)
    box = QGroupBox("Subscriptions")
    form = QFormLayout(box)
    form.setSpacing(8)
    form.addRow("Warn when this much has passed:", dlg._sub_late_spin)
    form.addRow("Urgent in the last:", dlg._sub_urgent_spin)
    return box


def load(dlg, config) -> None:
    """Show *config*'s values."""
    for spin, value in ((dlg._sub_late_spin, config.subscription_late_percent),
                        (dlg._sub_urgent_spin, config.subscription_urgent_days)):
        spin.blockSignals(True)
        spin.setValue(int(value))
        spin.blockSignals(False)


def save(dlg, config) -> None:
    """Write the shown values to *config*."""
    config.subscription_late_percent = dlg._sub_late_spin.value()
    config.subscription_urgent_days = dlg._sub_urgent_spin.value()
