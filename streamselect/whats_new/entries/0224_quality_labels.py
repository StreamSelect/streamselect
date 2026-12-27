from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=224,
    version="1.12.0",
    date="2026-12-26",
    title="Library breakdown: quality labels against what plays",
    items=(
        "Kinds and formats now counts, per source, how many channels and titles you played look worse than their name says, better, or as promised.",
    ),
    test_steps=(
        "Open Tools, Library breakdown, Kinds and formats: a \"Quality labels against what plays\" card has a row per source.",
        "Press a number under Plays below: those channels open in Search.",
    ),
)
