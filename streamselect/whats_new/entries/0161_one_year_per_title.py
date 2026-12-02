from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=161,
    version="1.7.0",
    date="2026-12-02",
    title="Each title has one year, and every screen uses it",
    items=(
        "Discover's year and decade shelves no longer file a title under a number in its "
        "name: \"1962 Halloween Massacre (2023)\" is a 2023 film, \"Wonder Woman 1984 (2020)\" "
        "a 2020 one.",
        "A title's year now comes from its release date, then its details, then the year in "
        "its name. About 1,900 titles that had no year now have one.",
        "The decade filters in Browse and recipes use the same year as Discover's shelves, "
        "so the two always agree.",
        "The details panel, the lightbox, Explore and the sidebar's Recommended list show "
        "that same year. Recommended now shows years at all; it never found them before.",
        "The first launch after updating spends a few seconds on this in the background.",
    ),
    test_steps=(
        "Launch once and let \"Settling each title's year\" finish.",
        "Search \"Halloween Massacre\" or \"Wonder Woman 1984\": the details panel shows 2023 "
        "and 2020, and Discover ▸ Decades files each under the 2020s.",
        "Browse ▸ Decade ▸ 2010s and Discover's 2010s shelf: the same titles are counted.",
        "Open a title's lightbox and its Explore trail: the year matches the details panel.",
        "Sidebar ▸ Recommended: each row shows a year where the title has one.",
    ),
)
