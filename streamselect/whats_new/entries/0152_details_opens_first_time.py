from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=152,
    version="1.7.0",
    date="2026-12-01",
    title="The details panel opens properly the first time",
    items=(
        "On a new install the details panel starts closed. Clicking the bar beside it now "
        "opens it at its normal width; before, it opened squeezed (or seemed not to open) "
        "until it had been resized once.",
    ),
    test_steps=(
        "With a fresh profile, start the app: the details panel on the right is closed.",
        "Click the bar at the right edge once: the details panel opens at its full width "
        "(about 450 px). Click again: it closes; again: it reopens at the same width.",
    ),
)
