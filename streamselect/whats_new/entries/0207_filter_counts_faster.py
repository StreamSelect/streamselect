from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=207,
    version="1.10.2",
    date="2026-12-25",
    title="The filter panel's numbers fill in faster",
    items=(
        "The count beside each filter, and each Untagged count, are now worked out together "
        "instead of one after the other: about half the wait on a big library.",
    ),
    test_steps=(
        "Start the app and open the filter panel: every section shows its values with counts, "
        "and sections that don't describe every channel end in an Untagged row.",
        "Change a Global Exclusion: the counts update to match the list.",
    ),
)
