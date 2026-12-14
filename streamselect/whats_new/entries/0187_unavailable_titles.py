from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=187,
    version="1.8.1",
    date="2026-12-13",
    title="Titles that will not play show as unavailable",
    items=(
        "Favorites, History and the Watch Queue now agree on which titles will not play, "
        "and dim them: a source that is off, expired or deleted, and now also a title your "
        "source has stopped listing.",
        "History dims these too. Double-click a dimmed row to look for the title on your "
        "other sources.",
        "A favourite or a play whose number the source gave to a different title now shows, "
        "dimmed, under the title you saved, instead of disappearing.",
    ),
    test_steps=(
        "After a source refresh, find a title in the Watch Queue or History that the source "
        "no longer lists: its row is dimmed, and pointing at it says it is not available.",
        "Double-click that dimmed row in History: the search box fills with its title and "
        "shows any copies on your other sources.",
        "Double-click a normal History row: it plays as before.",
        "Use 'Clear unavailable' in Favorites or the Watch Queue: the dimmed rows go, the "
        "others stay.",
    ),
)
