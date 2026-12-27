from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=231,
    version="1.12.2",
    date="2026-12-26",
    title="Searching the guide shows when it is on",
    items=(
        "A search in What's On is always a list by time, on now first and then later. Clear it and the guide is back if that is where you were.",
        "Shows with your words in the title come first at each time. The others show the part of the description that matched.",
        "While you search, neither On now nor Later is lit, because the search covers both.",
    ),
    test_steps=(
        "What's On, Guide: search for a film that is on later. The page turns into a list with the film under its time.",
        "In that list, at a time with several matches, the one with your words in its title is first, and the others quote their description after the time.",
        "While searching, neither On now nor Later is lit. Clear the search: the guide is back, with On now lit.",
    ),
)
