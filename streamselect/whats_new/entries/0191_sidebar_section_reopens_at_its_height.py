from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=191,
    version="1.8.3",
    date="2026-12-13",
    title="A sidebar section reopens at the height you left it",
    items=(
        "Closing a sidebar section and opening it again brings it back at the height it "
        "had. Watch Alerts used to jump back to its full default height instead.",
    ),
    test_steps=(
        "Drag Watch Alerts shorter, then click its header to close it and again to open "
        "it: it opens at the shorter height you set.",
    ),
)
