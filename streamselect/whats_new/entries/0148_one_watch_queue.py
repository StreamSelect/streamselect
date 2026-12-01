from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=148,
    version="1.6.1",
    date="2026-12-01",
    title="One Watch Queue: menus say where a title goes",
    items=(
        "Right-click menus now say Add to Watch Queue / Remove from Watch Queue, and the "
        "poster bookmark's tooltip says the same, because that's where the title goes. The "
        "short Watch Later buttons are unchanged.",
        "The Watch Later quick-pick is gone from the category dialog and the multi-select "
        "menu: it made a separate list with the same name as the queue.",
        "Discover's Your Shelves start with Recommended and your Watch Queue; your own "
        "category lists follow.",
    ),
    test_steps=(
        "Right-click a movie anywhere: the item reads Add to Watch Queue; after clicking it, "
        "right-click again: Remove from Watch Queue. It's on Discover's Watch Queue shelf.",
        "Select several channels, right-click: quick-picks are Trash and Explore only.",
        "Category ▸ Add to category dialog: the Quick row has Trash and Explore, no Watch Later.",
        "Discover: no Watch Later shelf; Your Shelves leads with Recommended, then Watch Queue.",
    ),
)
