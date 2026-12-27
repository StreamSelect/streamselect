from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=231,
    version="1.12.2",
    date="2026-12-26",
    title="Searching the guide shows when it is on",
    items=(
        "A search in What's On is always a list by time, on now first and then later. Clear it and the guide is back if that is where you were.",
        "Shows with your words in the title come first at each time. The others show the part of the description that matched.",
        "A search covers both now and later, so neither is lit. Click On now, Later or Guide to clear the search and go straight there.",
    ),
    test_steps=(
        "What's On, Guide: search for a film that is on later. The page turns into a list with the film under its time.",
        "In that list, at a time with several matches, the one with your words in its title is first, and the others quote their description after the time.",
        "Clear the search: the guide is back, with On now lit. Search again and click Guide, then the same with On now and with Later: each time one click empties the search box and shows what you clicked.",
    ),
)
