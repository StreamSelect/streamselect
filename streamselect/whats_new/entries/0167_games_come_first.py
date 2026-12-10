from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=167,
    version="1.7.2",
    date="2026-12-09",
    title="Games can come first when two recordings clash",
    items=(
        "A source with one connection can record only one thing at a time. New in Settings ▸ "
        "Recording: \"When two recordings clash\". Keep the one set first (as before), or "
        "Prefer games.",
        "With Prefer games, a game you record from Sports, or one a record rule finds, replaces "
        "a recording at the same time on the same source that isn't a game. The notice says "
        "which one it replaced and has an Undo button.",
        "Two games that clash still keep the one set first.",
    ),
    test_steps=(
        "Settings ▸ Recording ▸ When two recordings clash: choose Prefer games and press OK. "
        "Reopen Settings: it still says Prefer games.",
        "Record a programme from the TV guide, then from Sports record a game at the same time "
        "on the same source: a notice says \"Recording <game> instead of <programme>\", and "
        "Recordings shows the programme cancelled.",
        "Press Undo on that notice: the programme is scheduled again and the game is cancelled.",
        "Set it back to Keep the one set first and repeat: the clash dialog asks which to keep.",
    ),
)
