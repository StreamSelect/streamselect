from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=151,
    version="1.7.0",
    date="2026-12-01",
    title="Library breakdown: sport names are never cut short",
    items=(
        "In the Sports card, every sport's name shows in full (no more \"Ba...ll\"). When the "
        "\"Decided by\" explanation doesn't fit, it continues on a second line, breaking between "
        "its parts rather than in the middle of one.",
    ),
    test_steps=(
        "Open Library breakdown ▸ Sports with the window at its usual width: Basketball, "
        "Wrestling, American football and Volleyball read in full.",
        "Make the window narrower: a long Decided by (Soccer's) wraps onto a second line, each "
        "part (\"a shared league (guess) 12%\") kept whole, and the sport's name lines up with "
        "its first line.",
    ),
)
