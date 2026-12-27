from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=239,
    version="1.15.0",
    date="2026-12-26",
    title="Settings: Remember searches has its own line",
    items=("In Settings, Interface, Remember searches now lines up with the other check boxes.",),
    test_steps=(
        "Open Settings, Interface, Search: Remember last search and Remember searches are on separate lines, at the same left edge.",
    ),
)
