from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=240,
    version="1.15.1",
    date="2026-12-26",
    title="Discover: click anywhere along a row's top line",
    items=(
        "In Discover, a click anywhere along an open row's top line now closes the row, not just a click on its name.",
        "The Discover tour and a few tooltips now say Watch Queue where they mean the Watch Queue.",
    ),
    test_steps=(
        "Open Discover and click the empty space between an open row's name and See all: the row closes. The pointer is a hand there.",
        "Click pin, hide or See all on an open row: only that button's action happens.",
    ),
)
