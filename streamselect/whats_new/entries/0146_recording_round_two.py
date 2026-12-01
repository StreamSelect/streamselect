from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=146,
    version="1.6.0",
    date="2026-12-01",
    title="Sports shows what's recording, and recorded games play from Sports",
    items=(
        "A game you've set to record says RECORD ON; while it records it shows a red ● REC; "
        "once it's done it shows SAVED. Click SAVED to play the recording.",
        "Playing a channel while it's being recorded plays the recording (a few seconds "
        "behind live) instead of asking the source for a second connection.",
        "Settings ▸ Recording shows the folder recordings are saved in, with Open folder.",
    ),
    test_steps=(
        "Sports: right-click a game later today ▸ Record this game: it shows RECORD ON.",
        "When it starts recording: ● REC in red. Double-click a channel showing it: the "
        "recording plays, and the status bar says so.",
        "After it ends: the game shows SAVED; click it: the recording plays.",
        "Settings ▸ Recording: the folder path, and Open folder opens it.",
    ),
)
