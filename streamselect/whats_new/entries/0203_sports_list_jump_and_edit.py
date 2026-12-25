from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=203,
    version="1.10.0",
    date="2026-12-25",
    title="Sports: click to jump, Edit to choose",
    items=(
        "Click a sport or league in the side list to go to its games. The one on screen is "
        "highlighted as you scroll.",
        "Search finds sports, leagues, teams, broadcasts and channels, and a click goes to the "
        "match. The games stay as they are while you search.",
        "Edit adds tick boxes to choose which sports and leagues are listed.",
    ),
    test_steps=(
        "Open Sports and click a sport lower in the list: the games scroll to it, nothing is "
        "hidden, and its row is highlighted.",
        "Scroll the games: the highlight follows the sport on screen.",
        "Click Edit: every sport has a tick box. Untick one and click Done: it leaves both the "
        "list and the games.",
        "Search for a team in the sport you unticked: it is marked \"hidden\". Click the team: its "
        "league shows. Clear the search: it is hidden again.",
        "Search for a team with a game today and click it: the games scroll to that game.",
        "Click By sport to change to By time, then click a sport: the games scroll to its first "
        "game on now or coming up.",
    ),
)
