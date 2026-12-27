from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=244,
    version="1.16.0",
    date="2026-12-26",
    title="Sports: replays",
    items=(
        "A finished game now says when its replay is on. Click it to see the channels, or to "
        "play the replay if it is on now.",
        "Show replays, beside Less certain games, adds the replays that are on now after the "
        "live games. They say REPLAY in grey, and no count includes them. It starts off.",
    ),
    test_steps=(
        "Open Sports and expand a league's Finished list: a game with a replay to come says "
        "\"Replay\" and when.",
        "Click that: the channels that will show the replay are listed under the game. Click it "
        "again: they are collapsed.",
        "Click Show replays: replays that are on now come after the live games in On now, with "
        "REPLAY in grey and no progress bar. The numbers beside the leagues stay the same.",
        "Click a replay's channel line: it plays.",
        "Restart the app: Show replays is as you left it.",
    ),
)
