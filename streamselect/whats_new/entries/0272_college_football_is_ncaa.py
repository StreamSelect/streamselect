from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=272,
    version="1.19.0",
    date="2027-01-01",
    title="College football reads NCAA",
    items=(
        "College football is shown as NCAA under Football, and as NCAA football where it stands alone, like in an alert.",
        "Searching Sports for NCAAF, NCAAB or NCAAW still finds those leagues. Your alerts and hidden leagues stay as "
        "they were.",
    ),
    test_steps=(
        "Open Sports and look under American football: the league reads NCAA, not NCAAF, in the page and the side list.",
        "Type NCAAF in the Sports search: NCAA under American football is found.",
        "Turn on that league's bell: Watch Alerts lists it as NCAA football.",
    ),
)
