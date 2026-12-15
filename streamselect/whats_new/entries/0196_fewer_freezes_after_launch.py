from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=196,
    version="1.8.6",
    date="2026-12-15",
    title="Fewer short freezes after launch",
    items=(
        "When the filter counts update, the filter panel changes the numbers on the "
        "rows it already shows instead of rebuilding every row, which froze the window "
        "for up to three quarters of a second.",
        "Watch Alerts no longer searches the whole TV guide every time it looks for "
        "your alert words. It remembers what it found until the guide is downloaded "
        "again or changes.",
        "The Watch Alerts movie list checks which matched titles are still available "
        "in the background, instead of pausing the window just after launch.",
        "Discover builds its collapsed shelves a few at a time, so the window keeps "
        "responding while the page fills in, and each shelf's posters and title count "
        "come from one database read instead of two.",
    ),
    test_steps=(
        "Start the app and wait for the filter counts to fill in: the log has no "
        "\"phase filter_panel.update_data took\" line, or only a short one.",
        "Change a filter selection, then refresh a source: the filter rows keep your "
        "selection and show the new counts.",
        "Leave the app open for a few minutes with Watch Alerts showing: the log has "
        "at most one \"slow query\" line from epg_watchlist.py, at launch.",
        "Refresh the TV guide: a programme matching one of your alert words that was "
        "just added shows in Watch Alerts.",
        "Start the app: Watch Alerts lists your movie alerts and series with new "
        "episodes as before, and the log has no stall naming alerts_vod.py.",
        "Open Discover and scroll while it fills in: the page keeps scrolling, every "
        "shelf appears, and each collapsed shelf shows four posters and a title count.",
    ),
)
