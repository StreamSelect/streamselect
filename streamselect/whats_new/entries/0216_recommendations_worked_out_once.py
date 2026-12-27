from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=216,
    version="1.11.0",
    date="2026-12-26",
    title="Recommended no longer starts over at every click",
    items=(
        "The sidebar and Discover share one set of recommendations, kept between launches, instead "
        "of each working out its own.",
        "They are worked out again when your taste changes, not when you queue something, and "
        "several quick likes count as one change.",
        "The titles you have stay on screen until the new ones are ready.",
    ),
    test_steps=(
        "Queue a recommended title from the sidebar: it leaves Recommended and the rest stay put.",
        "Like three titles quickly: Recommended keeps its rows, then changes once.",
        "Restart the app: Recommended fills at once.",
        "Recommended, the ... menu, Refresh recommendations: the list is worked out again.",
    ),
)
