from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=150,
    version="1.6.1",
    date="2026-12-01",
    title="Recording fixes: a readable SAVED tag, and Settings opens with any folder",
    items=(
        "A recorded game's SAVED tag is green, so it reads clearly in every theme "
        "(it was too faint in Graphite and Daylight).",
        "Settings ▸ Recording no longer fails to open when the downloads folder can't be "
        "created; it shows where recordings will go without making the folder.",
    ),
    test_steps=(
        "Switch to the Graphite theme; on Sports, a recorded game's SAVED tag is green and "
        "easy to read; clicking it plays the recording.",
        "Settings ▸ Recording: Where recordings go shows the folder path; Open folder opens it "
        "once a recording exists.",
    ),
)
