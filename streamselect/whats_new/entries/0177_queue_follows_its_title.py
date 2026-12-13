from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=177,
    version="1.8.1",
    date="2026-12-13",
    title="The Watch Queue keeps the title you queued",
    items=(
        "When a source reuses a movie or series number for a different title, the queued "
        "entry follows its title to the source's new number when it can find it, and "
        "otherwise shows as unavailable. The new title never takes its place in your queue.",
        "A queued live channel stays available whatever it is airing: an event channel "
        "that shows a different game each day is still the channel you queued.",
    ),
    test_steps=(
        "Queue a movie, refresh its source, and open the Watch Queue: the entry still names "
        "that movie and plays it.",
        "Queue a live event channel (e.g. one named after today's game), refresh the source "
        "after its game changes: the queue entry stays available and plays the channel.",
    ),
)
