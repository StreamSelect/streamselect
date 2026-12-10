from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=173,
    version="1.7.2",
    date="2026-12-10",
    title="Recipes and the filter counts open about twice as fast",
    items=(
        "Counting titles for each genre, collection, language and person used to check "
        "what you are allowed to see once for every label a title carries. It now checks "
        "each title once. On a large library the Recipes overview went from 6 seconds to "
        "about 3, and the filter panel's counts from about 3 seconds to under 2, with "
        "exactly the same numbers.",
        "When two values tie for the last place in a Recipes tile, the same one is shown "
        "every time (alphabetically first) instead of either at random.",
    ),
    test_steps=(
        "Open Recipes: the overview tiles appear noticeably sooner, with the same counts "
        "as before.",
        "Open the filter panel: the counts beside each value match what the list shows "
        "when you pick that value.",
        "Open Recipes twice: each tile lists the same values in the same order both times.",
    ),
)
