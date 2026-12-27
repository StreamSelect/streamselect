from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=233,
    version="1.13.0",
    date="2026-12-26",
    title="Sports lists everything again",
    items=(
        "In 1.12.2 the Sports page stopped partway down the list when a league had a broadcast on that wasn't one of its listed games. It lists every sport again.",
    ),
    test_steps=(
        "Open Sports while a league shows other broadcasts on now: On now has Games and All beside it, the broadcasts are listed, and the sports below that league are there too.",
    ),
)
