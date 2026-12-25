from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=207,
    version="1.10.2",
    date="2026-12-25",
    title="Filter counts and Discover's Recently added fill in faster",
    items=(
        "The count beside each filter, and each Untagged count, are now worked out together "
        "instead of one after the other: about half the wait on a big library.",
        "Discover's Recently added row goes straight to the newest titles instead of checking "
        "the whole library first.",
    ),
    test_steps=(
        "Start the app and open the filter panel: every section shows its values with counts, "
        "and sections that don't describe every channel end in an Untagged row.",
        "Open Discover: Recently added shows the newest films and series first, as before.",
        "Change a Global Exclusion: the counts update to match the list.",
    ),
)
