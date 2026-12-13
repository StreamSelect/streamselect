from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=181,
    version="1.8.1",
    date="2026-12-13",
    title="The guide update shows it is working",
    items=(
        "While a guide downloads and is read, its card shows a moving busy bar instead of "
        "sitting at 0%. Saving the guide then counts up in 1% steps instead of 5%.",
    ),
    test_steps=(
        "Refresh a source's guide: the 'EPG: <source>' card shows a moving busy bar while "
        "it says Downloading and Parsing, with no percentage beside it.",
        "When it says Saving, the bar shows a percentage that climbs steadily to 100%.",
    ),
)
