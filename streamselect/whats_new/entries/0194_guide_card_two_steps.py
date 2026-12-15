from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=194,
    version="1.8.5",
    date="2026-12-15",
    title="The guide update shows its two steps",
    items=(
        "A source's guide update now lists its steps, like a catalog refresh: "
        "Downloading guide, then Saving guide. Downloading shows a moving bar, since the "
        "guide's size is not known in advance; saving shows a percentage.",
    ),
    test_steps=(
        "Refresh a source's guide: the 'EPG: <source>' card lists Downloading guide "
        "(running, moving bar) and Saving guide (waiting).",
        "When downloading finishes, Downloading guide is ticked and Saving guide runs "
        "with a percentage that climbs to 100%.",
        "When it finishes, both steps are ticked and the card says how many programmes loaded.",
    ),
)
