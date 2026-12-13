from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=179,
    version="1.8.1",
    date="2026-12-13",
    title="The Watchlist and Watch Alerts load several times faster",
    items=(
        "The guide's Watchlist tab and the Watch Alerts list now search the guide once for "
        "all your watch rules instead of several times per rule. With six rules on a large "
        "guide, the Watchlist went from about two seconds or more to about half a second.",
    ),
    test_steps=(
        "Open the guide's Watchlist tab: it fills in well under a second, with the same "
        "programmes as before under each rule (on now, and coming up).",
        "Expand a watch rule: its counts (found, hidden by excludes, and how many more "
        "Description would find) are shown.",
        "Look at Watch Alerts in the sidebar: the same live and upcoming rows as before.",
    ),
)
