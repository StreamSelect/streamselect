from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=213,
    version="1.10.3",
    date="2026-12-26",
    title="Searching and Discover find things faster",
    items=(
        "Finding a person's movies and series takes less than half the time.",
        "Searching a large library takes about half the time.",
        "What you exclude is worked out once per search instead of once per channel, which speeds up "
        "the channel list, filter counts and Discover.",
    ),
    test_steps=(
        "Search a word such as wild: the same results as before, sooner.",
        "Click an actor in the details pane: their titles list, as before.",
        "Discover: the actor row, genres and decades fill in as before.",
    ),
)
