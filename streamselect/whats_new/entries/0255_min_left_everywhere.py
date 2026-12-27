from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=255,
    version="1.17.1",
    date="2026-12-27",
    title="\u201c8 min left\u201d, everywhere",
    items=(
        "Watch Alerts, the TV guide and downloads all say how long is left the same way: "
        "\u201c8 min left\u201d or \u201c1 h 5 min left\u201d, to match \u201cin 5 min\u201d.",
    ),
    test_steps=(
        "Look at something on now in Watch Alerts and in the guide's What's On: both say \u201cN min left\u201d.",
        "Find a programme with more than an hour to go: it says \u201c1 h N min left\u201d.",
    ),
)
