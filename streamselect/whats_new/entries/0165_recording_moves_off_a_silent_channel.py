from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=165,
    version="1.7.1",
    date="2026-12-03",
    title="A recording moves to another channel when its channel sends nothing",
    items=(
        "If a recording's channel sends no video for 30 seconds, the recording moves to "
        "another channel showing the same thing and carries on in the same file. A commercial "
        "break or a black screen still counts as video, so neither sets it off.",
        "A game tries its channels in the order its card lists them: your preferred package "
        "first, then what you've watched, with channels you reported last. Anything else tries "
        "the same channel on your other sources.",
        "A notice tells you which channel the recording moved to. Change the wait, or turn the "
        "switch off, in Settings ▸ Recording ▸ When a channel sends nothing.",
        "The notices a recording gives (\"Recording … in 5 minutes\", \"Waiting to record …\") "
        "now appear. Before, they were dropped without showing.",
    ),
    test_steps=(
        "Open Settings ▸ Recording: \"Try another channel after\" shows 30 s. Set it to 0: it "
        "reads Never. Set it back to 30 and press OK.",
        "Record a game whose first channel shows nothing when played (with another channel "
        "carrying the game). Within about 30 seconds a notice says the recording moved to the "
        "other channel, and Watch in Recordings plays the game.",
        "Schedule a recording a few minutes ahead on the source you are watching: the "
        "\"Recording … in 5 minutes\" notice appears.",
    ),
)
