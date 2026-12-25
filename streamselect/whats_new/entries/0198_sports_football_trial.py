from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=198,
    version="1.10.0",
    date="2026-12-25",
    title="Sports: American football, with the NFL and college on trial",
    items=(
        "The Sports view now finds NFL and college football games, under an American "
        "Football section of its own. Both are on trial while their games are checked "
        "against the real schedule.",
        "Football has its own game length in Settings > Sports, longer than hockey's.",
        "Last week's games, which the TV guide repeats for days, are recognised as "
        "replays, and highlights programmes no longer count as games in any sport.",
        "Channel names that write the date like 12/26 before the time are now read as "
        "that day.",
    ),
    test_steps=(
        "Refresh your sources, then open Sports on a day with NFL games: an American "
        "Football section lists them, with start times that match the real schedule.",
        "Look at the team names: no \"Week\", \"SNF\", station names or bowl names in them.",
        "On a Friday, Sunday's games are not listed as on now or later today.",
        "Open Settings > Sports and pick American Football: Usual length is 3 h 15 min "
        "and Longest a game runs is 4 h 15 min.",
        "Hockey and basketball games are listed as before.",
    ),
)
