from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=220,
    version="1.11.0",
    date="2026-12-26",
    title="Smoother with recordings in the sidebar",
    items=(
        "The app no longer stops to look up your recordings and their files every two seconds; "
        "that happens in the background, so a slow recordings disk cannot make it stutter.",
        "Lists that leave out turned-off sources find them quicker.",
    ),
    test_steps=(
        "Start a recording: it shows in Recordings and its notice counts up, as before.",
        "Stop it from the notice: the row changes within a couple of seconds.",
        "Turn a source off: its channels leave the list, Discover and the guide.",
    ),
)
