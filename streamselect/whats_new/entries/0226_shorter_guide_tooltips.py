from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=226,
    version="1.12.1",
    date="2026-12-26",
    title="Shorter tooltips in the guide",
    items=(
        "Pointing at a programme on your channels' timeline shows its title and times, without the long description.",
        "In On Now, a description in the tooltip runs over several short lines instead of one very long one.",
    ),
    test_steps=(
        "Open the guide's Watching tab and point at a programme on the timeline: title, times and \"Double-click to play\", no description.",
        "Open On Now and point at a show with a description: it wraps onto several lines and stays narrow.",
    ),
)
