from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=174,
    version="1.7.2",
    date="2026-12-10",
    title="Discover's Recommended shelf checks for changes in an instant",
    items=(
        "Before showing the Recommended shelf, Discover checks whether anything it is "
        "based on has changed (your ratings, favourites, plays, new titles). That check "
        "read the whole library twice, about half a second each time you opened Discover; "
        "it now takes a few milliseconds and gives the same answer, so your kept "
        "recommendations stay as they were.",
    ),
    test_steps=(
        "Open Discover: the Recommended shelf shows the same titles as before the update.",
        "Favourite a title, then open Discover again: the Recommended shelf is worked out "
        "again (it may change).",
    ),
)
