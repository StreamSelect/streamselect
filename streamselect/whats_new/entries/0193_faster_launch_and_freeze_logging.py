from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=193,
    version="1.8.5",
    date="2026-12-14",
    title="The window opens without its short freezes",
    items=(
        "The Sources editor is built the first time you open Sources instead of every "
        "time the app starts, which froze the window for about a second at launch.",
        "The sidebar sections start loading once the window is up, so they no longer "
        "slow down the window while it is being built.",
        "The log now records slow database reads, slow screen updates and how long the "
        "window and the first channel list took to appear, so a slowdown can be traced.",
    ),
    test_steps=(
        "Start the app: the window appears and the sidebar sections fill in shortly "
        "after, with no pause of a second or so while it opens.",
        "Open Sources: the editor appears with the selected source loaded; editing, "
        "saving, adding and refreshing a source still work.",
        "After launch, the log has lines starting \"startup: window shown\" and "
        "\"startup: first channel list\".",
    ),
)
