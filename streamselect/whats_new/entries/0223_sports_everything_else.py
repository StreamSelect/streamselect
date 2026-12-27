from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=223,
    version="1.12.0",
    date="2026-12-26",
    title="Sports: everything else that is on",
    items=(
        "The guide's Events tab is gone. Its events are the last section in Sports, Everything else, without the games Sports already lists.",
        "By sport groups them by network; By time puts them in one list. How far ahead it looks is in Settings.",
    ),
    test_steps=(
        "Open Sports and press Everything else in the side list: it scrolls to the section, with a heading per network.",
        "Press a card that is on now: it plays. Press a later event: its channel shows in the details.",
        "Switch to By time: the events are one list, each naming its network.",
    ),
)
