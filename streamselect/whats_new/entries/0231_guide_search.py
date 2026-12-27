from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=231,
    version="1.12.2",
    date="2026-12-26",
    title="Searching the guide shows when it is on",
    items=(
        "A search in What's On is always a list by time, on now first and then later. Clear it and the guide is back if that is where you were.",
        "Shows with your words in the title come first at each time. The others show the part of the description that matched, or the region. The matching letters are highlighted.",
        "A search covers any time. Click On now or Later to search only that, and again for any time. Click Guide to clear the search and go back to the guide.",
    ),
    test_steps=(
        "What's On, Guide: search for a film that is on later. The page turns into a list with the film under its time.",
        "In that list, at a time with several matches, the one with your words in its title is first, and the others quote their description after the time. Your words are highlighted wherever they were found.",
        "Clear the search: the guide is back, with On now lit. Search again and click Guide: the search box is empty and the guide is shown.",
        "Search, then click On now: only matches on now are left and your words stay. Click it again: matches at any time. Later does the same from the time you pick.",
    ),
)
