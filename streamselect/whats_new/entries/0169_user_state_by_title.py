from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=169,
    version="1.7.2",
    date="2026-12-10",
    title="Your favorites stay with the title",
    items=(
        "Sources sometimes give a movie's or series' number to something else. Your "
        "favorite, hidden mark, progress and play history used to move with the number, so "
        "a favorite film could turn into a news channel. Now they stay with the title: if the "
        "source moved the title to a new number, they follow it there; if not, they are kept "
        "aside and the new title starts clean.",
        "A title the source stops listing and lists again later gets your favorite and "
        "progress back, and so do episodes.",
        "Live channels keep theirs as before: an event channel shows a different game every "
        "day and is still the same channel.",
    ),
    test_steps=(
        "Favorite a movie and play a few minutes of it, then Refresh its source: it is still "
        "a favorite with the same resume point.",
        "Favorite a live event channel (e.g. \"NHL | 01\"), refresh the next day after its "
        "title changed: it is still a favorite.",
        "After a refresh, search the log for \"User state let go\": each line names a movie "
        "or series whose number now carries a different title, and that row in the list is "
        "no longer a favorite or marked watched.",
    ),
)
