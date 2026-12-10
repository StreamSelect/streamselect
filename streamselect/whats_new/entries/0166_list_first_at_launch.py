from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=166,
    version="1.8.0",
    date="2026-12-09",
    title="The channel list comes first at launch",
    items=(
        "The channel list, and a search you left open, now load before the guide download and "
        "the game finder start. Before, all three ran at once after a long break, and a search "
        "could take half a minute to appear.",
        "Loading the channel list no longer waits behind other background work.",
    ),
    test_steps=(
        "Close the app with a search typed in, then start it again: the search results appear "
        "in a few seconds, and the log shows the guide fetch starting after the line "
        "\"Loading N channels\".",
        "Scroll a long channel list to the bottom: more rows keep loading while the sidebar "
        "refreshes.",
    ),
)
