from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=154,
    version="1.7.0",
    date="2026-12-01",
    title="Discover: an opened shelf stays where you clicked, fully in view",
    items=(
        "Opening a shelf near the bottom of the window left most of it below the screen. "
        "It still opens right where its tile was, and the page now moves up just enough "
        "to show the whole row, never so far that the spot you clicked leaves the screen.",
    ),
    test_steps=(
        "Discover: scroll so a row of shelf tiles sits at the bottom of the window, and "
        "click one to open it.",
        "The shelf opens in the tile's place; the page moves up just enough that the whole "
        "row, with its titles, is on screen, and where you clicked is still visible.",
        "Open a tile near the top of the window: the page doesn't move at all.",
    ),
)
