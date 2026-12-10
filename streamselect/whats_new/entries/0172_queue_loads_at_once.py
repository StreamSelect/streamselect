from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=172,
    version="1.7.2",
    date="2026-12-10",
    title="A long Watch Queue loads in one go",
    items=(
        "The Watch Queue looked up each of its titles separately: a queue of 870 titles "
        "meant 870 lookups every time it loaded, at launch, on Discover and during "
        "refreshes. It now loads them all at once.",
    ),
    test_steps=(
        "With many titles in the Watch Queue, launch the app: the Watch Queue section "
        "fills with every title, in the same order as before.",
        "Queue an episode of a series: it shows its season and episode, and sorts by when "
        "that episode was last played.",
    ),
)
