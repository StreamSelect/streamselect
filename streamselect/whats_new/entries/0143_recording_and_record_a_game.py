from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=143,
    version="1.5.1",
    date="2026-11-29",
    title="Recording is on: record a live channel, or a game from Sports",
    items=(
        "Recording live channels is now offered to everyone: right-click a live channel ▸ "
        "Record, or Record a window… to pick the times, or record a programme from the guide. "
        "Recordings go to a Recordings folder beside Downloads, and the Recordings section in "
        "the sidebar lists them.",
        "In Sports, right-click an upcoming or live game ▸ Record this game: it records the "
        "channel the game's card plays, from the start until the sport's usual game length "
        "(with a couple of minutes before and a quarter-hour after, because games overrun).",
        "StreamSelect has to be running while it records. If you're watching something on the "
        "same source when a recording starts, a countdown lets you cancel the recording first.",
    ),
    test_steps=(
        "Sports: right-click a game later today ▸ Record this game: a notice says it will "
        "record until about the end time. The Recordings section lists it as scheduled.",
        "At the start time (app running): the Recordings section shows it recording, and a "
        "file grows in the Recordings folder (Settings ▸ Recording shows the folder).",
        "After the end: it shows as finished; right-click it ▸ Watch plays the file.",
        "Right-click a live channel: Record and Record a window… are there; Download is not "
        "(downloads still need developer mode).",
    ),
)
