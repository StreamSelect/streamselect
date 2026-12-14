from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=184,
    version="1.8.1",
    date="2026-12-13",
    title="Not interested, right on the poster",
    items=(
        "Posters in Discover and in search results have a Not interested button beside the "
        "bookmark. It shows when you point at a poster, and stays visible once set. Marking "
        "a title offers Undo.",
        "Discover and search results now share one set of poster actions, so every poster "
        "button and click works the same in both.",
    ),
    test_steps=(
        "In Discover, point at a poster: a Not interested button appears left of the "
        "bookmark. Click it: a message says Marked Not interested, with Undo.",
        "The button stays on the poster after you move away. Click Undo: the title is no "
        "longer marked and the button hides when you move away.",
        "Search for a film, switch to Posters, and repeat: the button, the bookmark and the "
        "right-click menu work the same as in Discover.",
    ),
)
