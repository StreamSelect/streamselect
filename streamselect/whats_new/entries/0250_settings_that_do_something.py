from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=250,
    version="1.17.0",
    date="2026-12-27",
    title="Every box in Settings does something, and one Order button everywhere",
    items=(
        "Settings gained limits that were fixed before: how long messages stay, how many streams "
        "may play at once, the size of the endless buffer, the usual recording length, the words "
        "that mark adult titles, and how many failures dim or hide a channel.",
        "Two boxes that did nothing are gone: network timeout and reconnect attempts. "
        "\"Look a recent title up again after\" now works.",
        "What's On, Always On and Sports use the same Order button and the same words.",
        "Marking something unwatched now always clears how it was last played.",
    ),
    test_steps=(
        "Settings: search for \"messages\", set the time they stay to 200%, then do something that "
        "shows a message: it stays about twice as long.",
        "Settings: search for \"streams at once\" and check the choice is still there after a restart.",
        "Open EPG What's On, EPG Always On and Sports: each has a button that starts with \"Order:\".",
        "Mark an episode watched, then unwatched: it leaves History and has no progress bar.",
    ),
)
