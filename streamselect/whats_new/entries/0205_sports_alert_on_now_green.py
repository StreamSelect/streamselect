from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=205,
    version="1.10.1",
    date="2026-12-25",
    title="Sports: green shows where your alerted game is on",
    items=(
        "While a game you have an alert on is on, its sport and league in the side list and the "
        "game itself are outlined in green. The collapsed list's sport buttons are too.",
        "A collapsed heading in the games is outlined when such a game is under it.",
    ),
    test_steps=(
        "Set an alert on a game that is on now: its card, its sport and its league in the side "
        "list are outlined in green.",
        "Collapse the side list: that sport's button has a green outline. Other sports don't.",
        "Collapse the sport's heading in the games: the heading is outlined in green.",
        "Remove the alert: the green goes away.",
    ),
)
