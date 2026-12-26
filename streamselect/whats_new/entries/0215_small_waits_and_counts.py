from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=215,
    version="1.10.4",
    date="2026-12-26",
    title="Truer counts, and fewer waits",
    items=(
        "The line above the channel list no longer calls titles \"filtered out\" when they are only "
        "further down the list, and its total leaves out sources you have turned off.",
        "Hiding a channel takes that one row away and keeps your place, instead of reloading the list.",
        "Favorites open sooner, and clearing the unavailable ones no longer freezes the window.",
        "Opening the Guide again no longer matches every channel to it when nothing has changed.",
        "Refreshing a source keeps your own changes to the Adult group, and finishes a little sooner.",
    ),
    test_steps=(
        "Tools, Library Breakdown: click a count above 1,000. The line reads \"Showing 1,000 of N "
        "channels\" with nothing \"filtered out\".",
        "Scroll well down the channel list, right-click a channel and hide it: that row goes and the "
        "list stays where it was.",
        "Hide a channel from Watch Alerts, then from History: the channel list does not reload.",
        "Open the Guide, leave it and open it again: On Now and the watchlist show as before.",
        "Right-click a row in On Now and in Browse: Play, Favorite and Queue work as before.",
        "Double-click a queue row, a favorite and a series: a film plays, a series opens its seasons.",
        "Right-click a recommendation, Show separately: it stays apart from its other copies.",
    ),
)
