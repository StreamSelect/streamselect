from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=186,
    version="1.8.1",
    date="2026-12-13",
    title="Poster buttons show when they are on",
    items=(
        "On a poster in Discover or in search results, the bookmark turns solid and filled "
        "when the title is in the Watch Queue, and the Not interested button fills when it "
        "is set. Both change the moment you click them.",
    ),
    test_steps=(
        "In Discover, find a poster whose title is in the Watch Queue: its bookmark shows "
        "without pointing at it, solid and filled.",
        "Point at another poster and click its bookmark: it turns solid and filled at once, "
        "and the title appears in the Watch Queue. Click again: it goes back to an outline.",
        "Do the same in search results shown as posters.",
    ),
)
