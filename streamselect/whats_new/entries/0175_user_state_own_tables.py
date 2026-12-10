from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=175,
    version="1.7.2",
    date="2026-12-11",
    title="Your favourites, history and watch progress are stored apart from the catalog",
    items=(
        "Everything you set on a title (favourites, hidden, Not Interested, watch history, "
        "where you stopped, your own lists) is now kept in its own place in the library, "
        "instead of on each channel's row. A source that reuses a stream number for a "
        "different title no longer hands your state to the new one.",
        "On the first launch the old copies were moved over and checked, then removed in "
        "the background (\"Removing old copies of your favorites and history\"). An older "
        "version of StreamSelect can no longer open this library, so stay on this version "
        "or newer.",
    ),
    test_steps=(
        "Launch after updating: your favourites, hidden titles, Watch History and Continue "
        "Watching all show what they showed before.",
        "Favourite a title and hide another, quit and relaunch: both are still set.",
        "Play a movie for a minute and stop: it resumes from there and appears in History.",
        "The background task \"Removing old copies of your favorites and history\" runs "
        "once and finishes; nothing changes on screen.",
    ),
)
