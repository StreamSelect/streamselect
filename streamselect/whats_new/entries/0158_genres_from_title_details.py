from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=158,
    version="1.7.0",
    date="2026-12-02",
    title="Every genre a title lists now counts",
    items=(
        "Genres from a title's details now reach the genre lists, filters and recipes. Before, "
        "a film the source listed as Science Fiction, Action and Adventure was found only "
        "under Science Fiction, and about 3,000 titles were under no genre at all.",
        "When two places agree on a genre, the app records both, so the genre counts as "
        "better supported.",
        "The first launch after updating spends about 15 seconds on this in the background.",
    ),
    test_steps=(
        "Launch once and let the background task \"Indexing genres\" finish.",
        "Search for a film whose details list several genres (e.g. a Star Trek film): its "
        "details pane shows them, and Browse ▸ Genres ▸ Action now includes it.",
        "Browse ▸ Genres: the counts are equal to or higher than before; none dropped.",
    ),
)
