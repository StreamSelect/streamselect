from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=206,
    version="1.10.2",
    date="2026-12-25",
    title="Sports: a click in the side list always goes there",
    items=(
        "Clicking a sport, league or team just as the games refreshed could leave the games "
        "where they were, mostly on slower computers. It goes there every time now.",
    ),
    test_steps=(
        "Open Sports and click sports and leagues in the side list quickly, one after another: "
        "the games go to each one.",
    ),
)
