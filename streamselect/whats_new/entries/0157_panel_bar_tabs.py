from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=157,
    version="1.7.0",
    date="2026-12-02",
    title="Clearer bars between the panels",
    items=(
        "The bars between the sidebar, the list and the details panel are now a thin line "
        "with a small tab in the middle, in place of three faint dots.",
        "The tab's arrow shows what a click does: it points toward the panel to close it, "
        "and once the panel is closed it points back out, so a hidden panel is easy to find.",
        "Hovering a bar highlights its tab. Dragging, clicking and right-clicking work as before.",
    ),
    test_steps=(
        "Look at the bar left of the details panel: a full-height line with a tab whose "
        "arrow points right. Hover it: the tab turns the accent colour.",
        "Click the tab: the details panel closes and the tab, now at the window edge, points "
        "left. Click it again: the panel reopens at its old width.",
        "The sidebar's bar has the same tab, pointing left. Drag either bar: it resizes as before.",
        "Switch to Daylight in Settings: the line, tab and arrow are all still visible.",
    ),
)
