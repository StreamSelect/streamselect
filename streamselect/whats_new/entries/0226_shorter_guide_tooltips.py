from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=226,
    version="1.12.1",
    date="2026-12-26",
    title="Readable titles on your channels' timeline, and shorter tooltips",
    items=(
        "The guide's first tab is called Watchlist again: it is what you watch for, not what you are watching.",
        "Half-hour programmes on your channels' timeline are wide enough to read, with long titles on two lines.",
        "Scroll sideways to see later programmes: the bar at the bottom, Shift and the mouse wheel, or the left and right arrow keys.",
        "Pointing at a programme on your channels' timeline shows its title and times, without the long description.",
        "In On Now, a description in the tooltip runs over several short lines instead of one very long one.",
        "The channels suggested under yours are now headed \"Suggested channels\"; point at the heading to see why they are there.",
    ),
    test_steps=(
        "Open the guide's Watchlist tab: half-hour programmes show their titles, long ones on two lines.",
        "Drag the bar at the bottom, or hold Shift and scroll over the timeline: later programmes slide in while the channel names stay put.",
        "Open the guide's Watchlist tab and point at a programme on the timeline: title, times and \"Double-click to play\", no description.",
        "Open On Now and point at a show with a description: it wraps onto several lines and stays narrow.",
    ),
)
