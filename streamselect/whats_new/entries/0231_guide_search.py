from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=231,
    version="1.12.2",
    date="2026-12-26",
    title="Search the guide, now or later",
    items=(
        "A search works in the list and in the guide. The list goes by time, on now first. The guide keeps the channels that match, with the matching programmes highlighted at their time and the rest as empty outlines.",
        "Shows with your words in the title come first at each time. The others show the part of the description that matched, or the region. The matching letters are highlighted.",
        "A search covers any time. Click On now or Later to search only that, and again for any time. Switching between List and Guide keeps the search.",
    ),
    test_steps=(
        "What's On, Guide: search for a channel. Its name is highlighted and all its programmes are there. Search for a film that is on later: the guide moves to it, highlighted, and the other programmes are empty outlines.",
        "Click List: the same search by time. At a time with several matches, the one with your words in its title is first, and the others quote their description after the time. Your words are highlighted wherever they were found.",
        "Click the × in the search box: every channel or show is back.",
        "Search, then click On now: only matches on now are left and your words stay. Click it again: matches at any time. Later does the same from the time you pick.",
    ),
)
