from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=183,
    version="1.8.1",
    date="2026-12-13",
    title="The bookmark on a search poster adds it to the Watch Queue",
    items=(
        "In search results shown as posters, clicking a poster's bookmark now adds the "
        "title to the Watch Queue, as it does in Discover. Before, the click did nothing.",
    ),
    test_steps=(
        "Search for a film and switch the results to Posters.",
        "Hover a poster and click the bookmark in its top-right corner: the title appears "
        "in the Watch Queue in the sidebar.",
        "Click the bookmark again: the title leaves the Watch Queue.",
    ),
)
