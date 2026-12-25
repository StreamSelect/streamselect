from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=204,
    version="1.10.1",
    date="2026-12-25",
    title="Dropped streams reconnect again",
    items=(
        "With the newest versions of the mpv player, a stream that dropped just stopped, and one "
        "that was refused at first was never tried again. Both reconnect by themselves again.",
    ),
    test_steps=(
        "Play a live channel, then turn the network off for ten seconds and on again: playback "
        "resumes by itself, at most about a minute later.",
        "Play a second channel on a one-connection source right after stopping the first: it "
        "starts, if not at once then within a minute.",
    ),
)
