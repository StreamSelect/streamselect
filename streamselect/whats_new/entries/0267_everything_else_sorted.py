from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=267,
    version="1.19.0",
    date="2026-12-31",
    title="Sports events go to their sport",
    items=(
        "An event under Everything else whose sport is known is now at the end of that sport's section, under More "
        "basketball, More hockey and so on. Everything else keeps the ones nothing identifies.",
        "The card says what the app isn't sure of, such as \u201cLikely basketball \u00b7 men's or women's?\u201d.",
        "Right-click an event and choose \u201cWhy is this here?\u201d to see how its sport, league and teams were worked "
        "out, and from which listings.",
        "Listings of the same two teams at the same time are one card with all their channels.",
        "Channels showing several games at once are one line that opens to them. The new \u201cOnly several at "
        "once\u201d button shows just those.",
        "An event never disappears because the app guessed it belongs to a league you hid: it stays in Everything "
        "else and says so.",
    ),
    test_steps=(
        "Open Sports and scroll to the end of a sport with events, such as Basketball: More basketball lists them, "
        "and Everything else no longer does.",
        "Find a college game there: its card asks men's or women's?, and pointing at the card gives the reason.",
        "Right-click it and choose Why is this here?: the window lists each answer and the listings behind it.",
        "Click a Several games at once line: it opens to its channels, those with the most games first.",
        "Turn on Only several at once: only those lines are left. Restart the app: it is still on. Turn it off.",
        "Hide a league with the sliders button: a game that only its teams place there stays in Everything else, "
        "marked hidden in your list.",
        "Search for a team from a moved event: the side list has a More row for its sport, and clicking it goes there.",
    ),
)
