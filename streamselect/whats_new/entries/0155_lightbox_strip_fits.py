from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=155,
    version="1.7.0",
    date="2026-12-01",
    title="The preview's Similar titles row fits again",
    items=(
        "In the preview opened from Similar titles, each title under its poster takes at "
        "most two lines (the full name is in its tooltip), so the language, rating, your "
        "marks and the year all show instead of being pushed out of the row.",
        "Language and region chips (EXYU, MULTI, DEN) are never cut short inside their "
        "border; the year moved to the right of the marks line, where there's always room.",
    ),
    test_steps=(
        "Open a title's details, then a Similar title, to bring up the preview.",
        "In SIMILAR TITLES along the bottom, a long title (Extended Edition…) shows two lines "
        "ending in …; hovering shows the full name.",
        "Every card's language chip reads in full, and the year sits at the right of the "
        "line with the like / Watch Later / favourite marks.",
    ),
)
