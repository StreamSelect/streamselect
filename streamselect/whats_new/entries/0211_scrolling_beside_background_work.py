from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=211,
    version="1.10.3",
    date="2026-12-26",
    title="The window stays responsive while the app works in the background",
    items=(
        "Scrolling and clicking were slow for the first minute after launch, while games and "
        "recommendations were being sorted. The window now goes first.",
        "Scrolling the new Settings page does much less work per step.",
    ),
    test_steps=(
        "Start the app, open Settings right away and scroll from top to bottom with the wheel: it "
        "moves smoothly and the menu highlight follows.",
        "Close Settings and scroll Discover while it is still filling: no long freezes.",
    ),
)
