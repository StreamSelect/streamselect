from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=242,
    version="1.16.0",
    date="2026-12-26",
    title="Sports: Premier League, EFL and SHL on trial",
    items=(
        "Sports now finds games of the Premier League, the EFL (all three divisions) and the "
        "SHL, Sweden's top hockey league. They are on trial while their games are checked "
        "against the real fixtures.",
        "Other countries' Premier Leagues are left out.",
        "Teams that start with West keep it: West Virginia Tech was listed as Virginia Tech.",
        "The channel list is sorted into sports once more after this update.",
    ),
    test_steps=(
        "Refresh your sources and open Sports: Soccer has Premier League and EFL, and Hockey "
        "has SHL.",
        "Compare a listed Premier League game with the published fixtures: the teams and the "
        "day match, and the start is within about 20 minutes.",
        "Look through Soccer with Less certain games on: no Sierra Leone clubs are listed.",
        "Look through the SHL: no junior teams are listed.",
    ),
)
