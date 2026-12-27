from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=248,
    version="1.16.0",
    date="2026-12-27",
    title="Tours: the TV guide has one, and the Sports tour covers what is new",
    items=(
        "The TV guide has a tour of its four tabs. It shows once, the next time you open the guide.",
        "The Sports tour now covers replays, alerts for a whole league, your own order and adding "
        "a league. It shows once more, so you see what changed.",
        "Take either again from Tools, Take the tour.",
    ),
    test_steps=(
        "Open EPG: once the guide has loaded, a tour starts and rings each of the four tabs in turn.",
        "Go to the end: the last stops ring the search box or side list of the tab you are on.",
        "Open EPG again: no tour. Tools, Take the tour, TV guide starts it again.",
        "Open Sports: its tour shows once more. The side list, the league and the toolbar stops "
        "speak of dragging, the league's bell, My order and Show replays.",
    ),
)
