from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=218,
    version="1.10.4",
    date="2026-12-26",
    title="The guide stays filled while it refreshes",
    items=(
        "A guide refresh changes over a few channels at a time, instead of clearing the whole "
        "guide and filling it again.",
        "If the app closes part-way, every channel still has a schedule, and the guide is "
        "fetched again next time.",
    ),
    test_steps=(
        "Open the guide and press Refresh: On Now and Browse keep their programmes the whole time.",
        "Close the app while the guide is saving, then open it: the guide is still filled.",
    ),
)
