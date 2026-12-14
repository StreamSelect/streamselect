from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=182,
    version="1.8.1",
    date="2026-12-13",
    title="A removed watch rule stays removed",
    items=(
        "Removing a rule from the guide's Watchlist no longer brings it back the next time "
        "the app starts. Rules saved by an older version were being copied in again at "
        "every launch; they are now moved across once and the old list is cleared.",
    ),
    test_steps=(
        "Open the guide's Watchlist and remove a rule.",
        "Quit and restart the app: the rule is still gone from the Watchlist and from "
        "Watch Alerts in the sidebar.",
    ),
)
