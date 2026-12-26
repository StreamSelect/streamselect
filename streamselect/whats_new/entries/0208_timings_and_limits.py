from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=208,
    version="1.10.2",
    date="2026-12-25",
    title="More of the app's fixed timings are now yours to set",
    items=(
        "Some Settings pages have a new Timings and limits group. Playback: how close to the end "
        "a movie counts as finished. Metadata: when a guide counts as running out. Interface: "
        "when a source may be out of date, and when a title's versions are grouped. System Tray: "
        "how many alerts the menu lists and how far ahead it looks.",
        "Anything you don't change follows our default. One you set shows the default and a Reset.",
    ),
    test_steps=(
        "Settings ▸ System Tray ▸ Timings and limits: set Alerts listed in the menu to 1 and "
        "click OK; the tray menu lists at most one of each kind.",
        "Open it again: the row says default 5 of each kind. Reset, OK: the menu lists up to five.",
        "Playback, Metadata and Interface each end with their own Timings and limits group.",
    ),
)
