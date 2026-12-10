from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=170,
    version="1.8.0",
    date="2026-12-10",
    title="Titles you've marked are never cleared away",
    items=(
        "When a source stops listing a title, or you delete a source, the app keeps the "
        "titles you've done something with. It used to keep only favorites, played, queued "
        "and rated titles, so a title you had put in one of your own categories left its "
        "shelf, and a title you marked Not Interested could show up again from another "
        "source.",
        "Now everything you set counts: your categories, Not Interested, hidden, marked "
        "watched, started, and favorite episodes.",
    ),
    test_steps=(
        "Add a movie to one of your categories, then Refresh its source: the movie is still "
        "on that category's shelf.",
        "Mark a title Not Interested in Discover, then Refresh: other sources' copies of "
        "that title still show it as Not Interested.",
    ),
)
