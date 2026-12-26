from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=219,
    version="1.10.4",
    date="2026-12-26",
    title="Refreshing a source is quicker",
    items=(
        "A refresh works out the language, quality, year and region of new and changed titles only, "
        "instead of every title each time.",
        "The first refresh of each source after an update, or after you change the settings that "
        "decide them, still goes through every title.",
    ),
    test_steps=(
        "Refresh a source twice: the second time, \"Detecting prefixes\" is over almost at once.",
        "Check a few titles after the second refresh: names, years and regions are as before.",
    ),
)
