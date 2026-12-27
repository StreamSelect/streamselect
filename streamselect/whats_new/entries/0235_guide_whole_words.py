from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=235,
    version="1.14.0",
    date="2026-12-26",
    title="Search the guide by whole words",
    items=(
        "While you search What's On, All and Word appear at the end of the controls, as in the main search. Word finds whole words only: \"news\" finds BBC News but not 10News.",
        "It works in List and in Guide, and stays as you left it.",
    ),
    test_steps=(
        "Open EPG, What's On, and search for \"hook\": All and Word appear, with All lit, and titles like \"Shook\" are listed.",
        "Click Word: only titles, descriptions and channels with the word hook are left, and only that word is marked. Switch to Guide: the same matches.",
        "Clear the search: All and Word go away. Search again: Word is still lit.",
    ),
)
