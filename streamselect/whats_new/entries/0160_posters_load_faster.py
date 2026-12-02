from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=160,
    version="1.7.0",
    date="2026-12-02",
    title="Posters show sooner, and you choose how much disk they use",
    items=(
        "Posters already saved on your computer now appear much sooner. They were opened "
        "one at a time while the app waited, so a screen of them trickled in even though "
        "nothing was being downloaded. Several now open at once in the background.",
        "The app keeps about three times as many posters ready in memory, so going back to "
        "Discover usually shows them straight away.",
        "Settings ▸ Interface ▸ Posters sets how much disk space saved posters may use. The "
        "default is now 1 GB (it was 500 MB, which held about 2,000 posters). Set it to "
        "None to keep no posters at all.",
        "When that space is full, the posters you have not seen for longest make room. "
        "Before, the oldest downloads went first, even ones you look at every day.",
    ),
    test_steps=(
        "Settings ▸ Interface: a Posters group shows \"Keep posters on disk: 1024 MB\" (or "
        "the value you chose before, if it was not 500).",
        "Open Discover, quit, reopen straight into Discover: posters fill in quickly, with "
        "no long trickle.",
        "Switch to another view and back to Discover: the posters you just saw show at once.",
        "Set the poster space to None and click Apply: the poster folder empties. Posters "
        "still show while you browse.",
    ),
)
