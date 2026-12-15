from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=197,
    version="1.9.0",
    date="2026-12-15",
    title="Discover opens on what you're watching",
    items=(
        "Discover's first rows are now Watch Alerts (series with new episodes and "
        "films your alert words found), Continue Watching (titles from your queue "
        "that you have started, most recent first) and Up Next (the rest of your "
        "queue, in order). They replace the single Watch Queue row.",
        "A row with nothing in it is not shown, and titles that cannot play right "
        "now are left out.",
        "New setting, Settings > Content > Start in: the view StreamSelect opens "
        "on. Automatic, the default, opens Discover once your queue or alerts have "
        "titles in them, and Browse until then. You can also pick Discover, Browse, "
        "the Guide, or the last view you used.",
    ),
    test_steps=(
        "Start the app with titles in your watch queue: it opens on Discover, with "
        "Continue Watching and Up Next at the top.",
        "Play a few minutes of a queued film you have not started, then reopen "
        "Discover: it has moved from Up Next to the front of Continue Watching.",
        "A series with new episodes shows in Watch Alerts and not in Continue Watching.",
        "Settings > Content > Start in: choose Last view used, switch to the Guide, "
        "quit and start again: the app opens on the Guide.",
        "Choose Browse: the app opens on Browse as before.",
    ),
)
