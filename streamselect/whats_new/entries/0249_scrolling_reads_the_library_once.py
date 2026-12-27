from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=249,
    version="1.17.0",
    date="2026-12-27",
    title="Scrolling a long list no longer waits for the whole library each time",
    items=(
        "With copies of a title grouped, every thousand rows you scrolled re-read the whole "
        "library: about a second each on a large one. The order is now worked out once, on the "
        "first scroll, and the rest come almost at once.",
        "Watch Alerts, the tray menu and the guide's Watchlist share one search of the guide, "
        "instead of one each.",
        "Many copies of the same database code were merged into one, and code nothing used is gone.",
    ),
    test_steps=(
        "Show all channels with copies grouped and scroll far down with the scroll bar: after the "
        "first pause, further rows arrive without a noticeable wait.",
        "Hide a title from the sidebar, then scroll the list to where it would be: it is not there, "
        "and the list goes on past it.",
        "Check Watch Alerts, the tray menu and EPG, Watchlist: each lists the shows it did before.",
        "Right-click a channel, Exclude collection: each collection has its number of channels.",
    ),
)
