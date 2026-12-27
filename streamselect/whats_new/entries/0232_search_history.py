from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=232,
    version="1.13.0",
    date="2026-12-26",
    title="Your earlier searches, one click away",
    items=(
        "Click into a search box to see your latest searches, with the earlier ones below them. Pick one to run it again. As you type, the list narrows to what matches.",
        "The search box at the top, What's On and Sports each keep their own list, so a search for a team doesn't get in the way of a search for a film.",
        "A search is remembered once you press Enter or open something it found. The earlier ones go by newest or by most used: click the order to switch it.",
        "The × on a line forgets that search. Settings ▸ Interface has the switch to turn this off, which also forgets them all, and how many searches are listed.",
    ),
    test_steps=(
        "Search for a film at the top and press Enter. Clear the box and click into it: the film is under Recent. Click it: the search runs again.",
        "In the guide's What's On, search for a show and click one of the results. Clear the box and click into it: that show is listed, and the film is not. Do the same in Sports with a team.",
        "Make more than five searches: the oldest are under Earlier. Click Newest first there: it says Most used first and the order changes. No search is listed twice.",
        "Point at a search and click its ×: it is gone. Use the down arrow and Enter to pick one, and Escape to close the list.",
        "Settings ▸ Interface: untick Remember searches and click OK. Clicking into the boxes lists nothing, and still nothing from before once it is on again.",
    ),
)
