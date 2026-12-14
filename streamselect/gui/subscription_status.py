"""How urgent a provider's subscription expiry is: a stage, and its theme colour.

Lived in ``provider_editor.py`` under its own "Subscription time helper" banner
and was used by NOTHING in that file — all four callers are elsewhere
(``sources_manager_view``, ``provider_editor_tabs``, ``sidebar/sources_strip``,
``sidebar/sources``). A pure function with no dialog dependency, misfiled in a
many-line dialog module.

Moved while giving it an injectable ``now``: ``summarize_providers`` passes a
reference time and this reached for the real clock instead, so half the
classification followed each. The test that caught it had pinned a fixed date
since it was written and still went red earlier, taking three unrelated
PRs with it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from streamselect.gui import theme as _theme


#: The two thresholds, from Settings ▸ Sidebar ▸ Subscriptions. Held here and set by
#: :func:`apply_subscription_window` (at launch and on OK), like the time style,
#: because the rows that colour a subscription hold no Config.
_late_fraction = 0.8
_urgent_days = 7

#: Stage -> colour token NAME, read live so a theme switch re-colours.
STAGE_TOKENS = {"ok": "COLOR_OK", "late": "COLOR_SUB_LATE",
                "urgent": "COLOR_SUB_URGENT", "expired": "COLOR_MUTED"}


def apply_subscription_window(config) -> bool:
    """Take the two thresholds from *config*. Returns True when either changed."""
    global _late_fraction, _urgent_days
    late = max(1, min(99, int(getattr(config, "subscription_late_percent", 80)))) / 100
    urgent = max(0, int(getattr(config, "subscription_urgent_days", 7)))
    changed = (late, urgent) != (_late_fraction, _urgent_days)
    _late_fraction, _urgent_days = late, urgent
    return changed


def subscription_stage(exp_date: Optional[datetime], created_at: Optional[datetime],
                       now: Optional[datetime] = None) -> str:
    """``""`` (no date), ``ok``, ``late``, ``urgent`` or ``expired``.

    *late* once the set share of the subscription period has passed; *urgent* in
    its last set number of days. A source with no start date has no period, so
    only the days apply. ``now`` defaults to the real clock; a caller with its
    own reference point MUST pass it.
    """
    if exp_date is None:
        return ""
    now = now or datetime.now()
    if exp_date <= now:
        return "expired"
    if (exp_date - now).total_seconds() <= _urgent_days * 86400:
        return "urgent"
    if created_at and created_at < exp_date:
        if (now - created_at) / (exp_date - created_at) >= _late_fraction:
            return "late"
    return "ok"


def subscription_color(exp_date: Optional[datetime], created_at: Optional[datetime],
                       now: Optional[datetime] = None) -> str:
    """The stage's colour as a CSS value, or ``""`` when there is no date."""
    stage = subscription_stage(exp_date, created_at, now)
    return getattr(_theme, STAGE_TOKENS[stage]) if stage else ""


def source_status_dot(is_active: bool, is_expired: bool) -> tuple[str, str, str]:
    """The one source-status dot: ``(icon role, colour token NAME, tooltip)``.

    Expired is a red filled dot and wins over disabled; active is green; disabled
    is a grey hollow dot — so the state reads by shape as well as colour. The
    editor's name-row dot, the source rows and the Sources chip strip all draw
    from this; it was hand-copied in two of them. The token is returned by NAME
    so a caller that re-styles on a theme switch reads the live value.
    """
    if is_expired:
        return "status_dot", "COLOR_ERR", "Subscription expired"
    if is_active:
        return "status_dot", "COLOR_OK", "Active"
    return "inactive_dot", "COLOR_MUTED_2", "Disabled"
