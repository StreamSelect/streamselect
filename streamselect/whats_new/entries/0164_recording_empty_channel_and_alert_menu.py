from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=164,
    version="1.7.1",
    date="2026-12-03",
    title="Recordings: a silent channel is noticed, and alerts offer recording",
    items=(
        "When a recording's channel sends nothing, the recording no longer reconnects every "
        "two seconds. It waits longer between tries, up to a minute, and the log says what "
        "the channel answered.",
        "Watching a recording that has nothing in it yet now says so, instead of the player "
        "opening and closing at once. Playing a channel while it records does the same.",
        "Right-click a Sports event in Watch Alerts for the usual menu: record the game, or "
        "watch, stop or extend the recording already running.",
        "Anywhere a channel's menu offers recording (Watch Alerts, On Now, the guide, channel "
        "lists), a channel already recording offers Watch, Stop and Extend instead of "
        "recording it again.",
    ),
    test_steps=(
        "Set a Sports bell on a game in Sports, then right-click the game in Watch Alerts ▸ "
        "Sports: the menu shows Record this programme, Play, Favorite and the rest.",
        "Choose Record this programme on a game that is on now, then right-click it again: the "
        "menu shows Watch the recording, Stop recording and Extend the recording, and no Record.",
        "Stop recording from that menu: the Recordings panel shows it stopped.",
        "Record a channel that shows nothing when played. In Recordings, choose Watch: the "
        "status bar says nothing has been recorded yet, and no player window flashes.",
    ),
)
