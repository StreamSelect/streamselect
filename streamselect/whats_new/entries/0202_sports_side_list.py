from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=202,
    version="1.10.0",
    date="2026-12-25",
    title="Sports: a side list with every sport and league",
    items=(
        "A list beside the games has your sports and their leagues, with how many games each "
        "has and how many are on now.",
        "The arrow collapses it to a strip of icons. In a narrow window it collapses by itself.",
        "The league buttons in each sport's heading are gone: the list replaces them. Leagues "
        "you had hidden stay hidden.",
    ),
    test_steps=(
        "Open Sports: the list is on the left of the games, and each sport's arrow shows its "
        "leagues.",
        "Click the arrow at the top of the list: it becomes a strip of icons. Restart the app: "
        "it is still a strip.",
        "Expand it, then make the window narrow: it collapses. Widen the window: it is back.",
    ),
)
