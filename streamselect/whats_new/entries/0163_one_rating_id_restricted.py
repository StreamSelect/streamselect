from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=163,
    version="1.7.0",
    date="2026-12-02",
    title="One rating, one TMDb id and one adult setting per title",
    items=(
        "Each title keeps one rating: the one your source lists, or the one from its details "
        "when the list has none. The details panel, lightbox, Explore and recommendations all "
        "show and use the same number.",
        "Each title keeps one TMDb id, the one your source sends. A stale second copy in some "
        "titles' details is gone.",
        "Hiding adult content now hides the same titles everywhere. Favorites, the Watch Queue "
        "and History used to hide only channels the source flags, and let through ones whose "
        "names mark them as adult.",
        "The first launch after updating spends a few seconds tidying the old copies.",
    ),
    test_steps=(
        "Settings ▸ Content ▸ Adult content: Hide. Open History and Favorites: no channel whose "
        "name marks it as adult (XXX, ADULT, 18+) appears.",
        "Open a movie's details, its lightbox and its row: the ★ rating is the same in all three.",
        "Open a movie's details and click its TMDb chip: the id copied is the one the row's title "
        "matches across sources.",
    ),
)
