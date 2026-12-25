from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=201,
    version="1.10.0",
    date="2026-12-25",
    title="Sports: Australian soccer and cricket on trial",
    items=(
        "The Sports view now looks for A-League soccer and Big Bash cricket games. Both "
        "are on trial while their games are checked against the real schedule.",
        "Soccer and cricket have their own game lengths in Settings > Sports.",
        "Programmes marked \"Hlts\" (highlights) no longer count as games.",
    ),
    test_steps=(
        "Refresh your sources and open Sports: Soccer and Cricket sections appear.",
        "Turn on Less certain games: Big Bash games that only one channel lists show with "
        "a dashed outline, and team names read \"Sydney S\", not \"Sydneys\".",
        "Compare a listed A-League or Big Bash start time with the published fixtures: it "
        "is within about 5 minutes.",
        "Open Settings > Sports and pick Soccer: Usual length is 1 h 55 min. Cricket's is "
        "3 h 20 min.",
    ),
)
