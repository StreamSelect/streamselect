from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=195,
    version="1.8.5",
    date="2026-12-15",
    title="The channel list arrives sooner at launch",
    items=(
        "At launch the channel list loads first. The sidebar sections, the filter "
        "counts and the app's own maintenance checks start once it is on screen, "
        "instead of slowing it down.",
        "Checking whether a source still lists a title no longer reads the whole channel "
        "table each time; the app builds a small index for it once, in the background.",
    ),
    test_steps=(
        "Start the app: the channel list appears, then the sidebar sections and the "
        "filter counts fill in.",
        "Check the log: \"startup: first channel list\" shows a shorter time than before, "
        "and no \"slow query\" lines mention availability.py.",
        "Favorites, History and the Watch Queue still dim titles their source stopped listing.",
    ),
)
