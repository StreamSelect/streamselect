from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=230,
    version="1.12.2",
    date="2026-12-26",
    title="What's On: one page for now and later",
    items=(
        "On Now and Browse are one tab, What's On. Choose On now or Later, and see either as a list or as a guide like My Channels.",
        "Type, quality and language are behind one Filters button, and what you ticked is shown above the list. They apply to now, later, a search and the guide alike.",
        "What you excluded in Global Exclusions no longer turns up in what is on later.",
        "Ticking a language brings its kinds: Spanish includes Latin American Spanish.",
        "A search looks through what is on now and everything after it, titles and descriptions.",
        "One Order menu for the regions and the shows. With the Compact row size you can also click the column headings.",
        "Later loads as you scroll, and the end of the list says so. The time slider is gone, and with it the Scrubber snap and Allow browsing back settings.",
        "The hours stay in view as you scroll down My Channels.",
    ),
    test_steps=(
        "EPG: there are three tabs, My Channels, Watchlist and What's On. What's On opens on what is on now, by region.",
        "Scroll to the end of the list: it says that's everything on now. Click it: the list goes to Later, from the next half hour.",
        "Later: pick another time, then keep scrolling. More half hours are added, and no region you excluded in Global Exclusions is listed.",
        "Search for a team: what is on now comes first, then later showings under their times. Clear it: you are back where you were.",
        "Filters: tick Spanish. Its kinds are ticked with it, a Spanish chip appears above the list, and Later and Guide show only those channels. Click the chip's ×: everything is back.",
        "Click Guide: every channel is on the timeline, and programmes fill in as you scroll. Later goes to the time you pick, On now back to the current time.",
        "Order: choose Ends soonest, then Regions A to Z. Both hold after a restart.",
        "Set the row size to Compact: Ends, Show, Channel and Quality head the columns, and clicking one orders by it.",
        "Right-click a region's heading, Collapse all: only the headings are left. Expand all brings the shows back.",
    ),
)
