from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=188,
    version="1.8.1",
    date="2026-12-13",
    title="New episodes are checked after each catalog refresh",
    items=(
        "Series you follow are checked for new episodes right after each catalog refresh, "
        "and only the ones your source marks as changed are looked up, so the check "
        "rarely uses your connection at all.",
        "The 'Check monitored series every' setting is gone: a timed check could not "
        "find anything a refresh had not already found.",
    ),
    test_steps=(
        "Open Settings ▸ Watch Alerts: there is no 'Check monitored series every' control; "
        "a line says new episodes are checked after each catalog refresh.",
        "Follow a series (Alert me on new episodes), then refresh the source: the "
        "check runs after the refresh, and a series with a new episode shows it in Watch "
        "Alerts.",
        "Refresh again with nothing new: no new-episode alert appears.",
    ),
)
