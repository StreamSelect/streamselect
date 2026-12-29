from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=263,
    version="1.18.1",
    date="2026-12-29",
    title="The app opens where you left off",
    items=(
        "StreamSelect now opens on the view you had open when you closed it: Browse, Discover, the EPG, Sports or "
        "Recipe. Before, it opened on Discover as soon as your lists had something in them.",
        "To always open on one view, use Settings > Startup & Updates > Open on startup. It was called "
        "\u201cStart in\u201d and sat under Content. The update check moved to the same page, from Interface.",
    ),
    test_steps=(
        "Open Sports, close the app and open it again: it opens on Sports.",
        "Do the same with Recipe, the EPG, Discover and Browse.",
        "In Settings > Startup & Updates, set Open on startup to Browse, close the app in Discover and open it again: it "
        "opens on Browse.",
    ),
)
