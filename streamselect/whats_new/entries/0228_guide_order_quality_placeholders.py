from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=228,
    version="1.12.1",
    date="2026-12-26",
    title="Guide: order and quality in On Now, and lists that collapse in My Channels",
    items=(
        "On Now can order each region's shows A to Z, by what ends soonest or by what just started. Shows you watch for still come first.",
        "On Now can be narrowed by picture quality.",
        "The Pinned, Favorites, Watched most and Suggested channels lists on My Channels collapse with a click on their heading, and stay that way.",
        "\"Show hidden\" is only about what you hid yourself, and is only there when you have hidden something.",
        "Placeholders like Off Air are never listed. A line under On Now says how many were left out; click it to choose the words in Settings.",
    ),
    test_steps=(
        "On Now: choose Ending soonest. Under each region the least time left comes first, after any green ones.",
        "On Now: open All Qualities and untick all but FHD. Only channels marked FHD are left.",
        "My Channels: click the Suggested channels heading. Its channels go, the heading keeps its number, and it is still collapsed after a restart.",
        "On Now with nothing hidden: there is no Show hidden box. Hide a show: the box appears at the bottom right.",
        "On Now: click the line about placeholders at the bottom. Settings opens at \"Hide titles containing\".",
    ),
)
