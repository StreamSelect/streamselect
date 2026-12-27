from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=229,
    version="1.12.2",
    date="2026-12-26",
    title="More channels for each game, and more ways to narrow On Now",
    items=(
        "Many guides call every game \"Live: NFL Football\" and only say which one in the description. Those channels are now listed under their game, by its teams or its stadium.",
        "When nothing says which game it is, the channels are listed once per start time as \"NFL football, game not listed\", below the games of that time. It never sets off an alert.",
        "Podcasts, league names and \"TBC\" no longer turn up as teams, and games start at the listed kickoff rather than a few minutes off.",
        "On Now can be narrowed by language, and to live shows only. The language comes from the channel's name or its region.",
        "On Now can put the channels you watch most first in each region, and its regions go by most watched or A to Z.",
    ),
    test_steps=(
        "Sports, American Football, on a Sunday: the early games each list many channels, and no game has \"National Football League\" or \"Tbc\" as a team.",
        "Same day, under the 1:00 PM games: \"NFL football, game not listed\" with a channel count. Point at it: the channels are named. It has no bell.",
        "On Now: open All Languages, untick all but Spanish. Only Spanish channels are left.",
        "On Now: click Live only. Only shows marked Live are left; click again and the rest are back.",
        "On Now: choose Channels you watch most. In your top region a show on a channel you play often is above the rest, after any green ones.",
        "On Now: click \"Regions: most watched\". It reads \"Regions: A–Z\" and the regions are in that order, also after a restart.",
        "Make the window narrow: On Now's filters move to a second line and none is cut off.",
    ),
)
