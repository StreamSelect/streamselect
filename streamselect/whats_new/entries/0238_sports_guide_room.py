from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=238,
    version="1.15.0",
    date="2026-12-26",
    title="The Sports guide shows games on now whole",
    items=(
        "The guide now begins when the games on now began, so each one shows whole and the green line shows how far along it is.",
        "Each stretch of time is only as wide as its games need to show their names, so quiet hours take less room.",
        "An open game has a close button in its corner, and Esc closes it too.",
    ),
    test_steps=(
        "Open Sports, Guide, while games are on: every game on now shows its league, start time and both teams, and the green line crosses it.",
        "Scroll right: no game's name is cut short once its whole box is in view, and hours with little on are narrow.",
        "Click a game on now, then the close button in the corner of its card: the card closes. Open it again and press Esc: it closes.",
    ),
)
