from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=144,
    version="1.5.1",
    date="2026-11-29",
    title="Finished recordings stay in the Recordings section",
    items=(
        "A recording no longer disappears from the Recordings section when it finishes: it "
        "stays listed as Recorded for two weeks (while its file is there), so you can play it.",
    ),
    test_steps=(
        "Let a short recording finish: it stays in the Recordings section, marked Recorded. "
        "Right-click it ▸ Watch plays the file.",
    ),
)
