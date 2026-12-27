from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=222,
    version="1.12.0",
    date="2026-12-26",
    title="On Now lists each show once",
    items=(
        "On Now looks like the search list: a heading per country, the ones you watch most first, and one row per show with \"+7 channels\" to open the rest. Shows you watch for are green and on top.",
        "Rows follow the list size you chose for search. Hide and Record appear when you point at a row; the right-click menu has everything else.",
        "Channels whose guide only says \"To Be Announced\" and the like are in one collapsed line at the end of their country.",
        "The picture quality is the real one, marked ✓, once you have played a channel. Point at it to see when the name says something else. 50 and 60 fps are shown too.",
        "What you hid is behind the Hidden button on On Now and Browse.",
    ),
    test_steps=(
        "Open On Now: countries are headings with a count, the one you watch most is first, and no show is listed twice in a country.",
        "Press \"+N channels\" on a row: the channels open under it. Press a heading: the country collapses, and is still collapsed after a restart.",
        "Type in the search box: only matching shows are left, all of them open. Double-click a show: it plays.",
        "Point at a ✓ quality chip: the tooltip says what the name claims and what it plays at.",
        "Hide a show, press Hidden, press × beside it: it is back in On Now.",
    ),
)
