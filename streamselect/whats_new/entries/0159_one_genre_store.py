from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=159,
    version="1.7.0",
    date="2026-12-02",
    title="Similar Content works, and every screen agrees on a title's genres",
    items=(
        "Similar Content in the details panel now lists titles. It was empty for almost "
        "every title: it asked the wrong question of the recommender, and it only looked "
        "at genres from title details, which few titles have.",
        "A title's genres are now kept in one place. The list rows, the details panel, "
        "Discover's genre shelves, Browse, recipes, recommendations, the lightbox and "
        "Explore all read the same genres, so they can no longer disagree.",
        "The details panel shows every genre a title has, in the order its source listed "
        "them, not just the ones from the title's details.",
    ),
    test_steps=(
        "Select a movie that has a genre in its list row, open the details panel and expand "
        "Similar Content: it lists other titles, led by ones in the same genre.",
        "Compare a title's genres in its list row, its details panel and its lightbox: the "
        "same genres, the row's first genre first everywhere.",
        "Discover ▸ open a genre shelf (e.g. Horror): it fills, and the genre's count matches "
        "Browse ▸ Genres.",
        "Click a genre chip in the details panel: the list shows that genre's titles.",
    ),
)
