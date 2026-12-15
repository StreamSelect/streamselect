from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=192,
    version="1.8.4",
    date="2026-12-14",
    title="Fewer short freezes while the app is open",
    items=(
        "The Recordings section redrew all its rows every few seconds even when nothing "
        "had changed, which froze the window for up to a second each time. It now redraws "
        "only when a recording changes.",
        "The warning that a source is about to run out has its own calendar icon instead "
        "of the clock used for scheduled recordings.",
    ),
    test_steps=(
        "With finished recordings listed in Recordings, scroll the channel list for a "
        "minute: no pauses every few seconds.",
        "Start a recording: its progress bar and size still update as it records.",
        "With a source near its expiry, the Sources count shows a calendar icon, not a clock.",
    ),
)
