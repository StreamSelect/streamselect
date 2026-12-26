from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=217,
    version="1.10.4",
    date="2026-12-26",
    title="The channel list shows before its hidden counts",
    items=(
        "With filters, keywords or Hide watched on, the list appears as soon as it is read. The "
        "\"hidden by\" buttons and the counts beside it follow when they are ready.",
        "Typing a new search stops the counting for the last one.",
    ),
    test_steps=(
        "Turn on a tag filter and search: the rows appear first, then the \"hidden by search "
        "filters\" button.",
        "Search, then open Discover at once: no \"hidden by\" button appears over Discover.",
        "Search for something your filters hide completely: the empty list still says how many "
        "are hidden, with the buttons to show them.",
    ),
)
