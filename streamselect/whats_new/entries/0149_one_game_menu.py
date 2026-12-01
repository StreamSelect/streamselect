from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=149,
    version="1.6.1",
    date="2026-12-01",
    title="Sports: one menu for a game's alerts and recording",
    items=(
        "A game's alert and recording options are one menu. It opens from the bell "
        "(right-click), from a right-click anywhere on the game, and from its RECORD ON or "
        "● REC tag, and it's the same everywhere: alerts first, then recording.",
        "Every game has it now, including upcoming cards and earlier days' games (team "
        "alerts and record rules; a finished game can't be recorded itself).",
        "Clicking the bell still just turns this game's alert on or off.",
    ),
    test_steps=(
        "Sports: right-click an upcoming card, then right-click its bell: the same items, "
        "alerts then Record this game and the Record every… rules.",
        "Right-click a game on now: Mark as finished and the reports first, then that same menu.",
        "Set a game to record; click its RECORD ON tag: the menu opens under it, with "
        "Don't record this game.",
        "Right-click a finished game from today: Not finished — still on, then team alerts and "
        "Record every… rules; no Record this game.",
    ),
)
