from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=189,
    version="1.8.2",
    date="2026-12-13",
    title="Finished recordings stay in the list",
    items=(
        "The Recordings section lists every finished recording whose file is still on "
        "disk. It used to drop them after 14 days, though the files were kept.",
    ),
    test_steps=(
        "Open the Recordings section: recordings finished more than two weeks ago are "
        "listed, newest first, and play on double-click.",
    ),
)
