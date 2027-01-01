from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=270,
    version="1.19.0",
    date="2026-12-31",
    title="College hockey, and clearer college names",
    items=(
        "Men's and women's college hockey are in Sports, as NCAA (Men's) and NCAA (Women's) under Hockey.",
        "College basketball now reads NCAA (Men's) and NCAA (Women's) instead of NCAAB and NCAAW. Your alerts and "
        "hidden leagues stay as they were.",
        "An alert for a whole league says the sport when the name alone doesn't: \u201cNCAA (Women's) hockey\u201d.",
    ),
    test_steps=(
        "In Sports, right-click a college hockey game under More hockey or Everything else, choose What game is this? "
        "and pick Hockey: NCAA (Men's) and NCAA (Women's) are in the list. Save one: the game moves to that section.",
        "Look at Basketball in Sports and its side list: NCAA (Men's) and NCAA (Women's), no NCAAB or NCAAW. A bell or "
        "a hidden league you had there is unchanged.",
        "Turn on the bell of NCAA (Women's) under Hockey: Watch Alerts lists it as NCAA (Women's) hockey.",
    ),
)
