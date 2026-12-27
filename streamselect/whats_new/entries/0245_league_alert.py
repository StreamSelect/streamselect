from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=245,
    version="1.16.0",
    date="2026-12-26",
    title="Sports: an alert for a whole league",
    items=(
        "The bell beside a league's name sets an alert for every game of that league.",
        "You get one notice for the games that start together, such as \"4 NHL games at "
        "6:00 PM\", not one for each.",
        "Watch Alerts lists the league on one line, with how many games are on today and when "
        "the next one starts. Click it to open Sports at that league.",
        "A game or team you also follow keeps its own alert and its own line.",
    ),
    test_steps=(
        "Open Sports and click the bell beside a league's name: it lights up. The bells of the "
        "league's games stay as they were.",
        "Look at Watch Alerts: Sports has one line such as \"NHL · 6 games today\", counted as "
        "one, with the time of the next game.",
        "Switch to another view and click that line: Sports opens with the league at the top.",
        "Wait for the league's next start time: one notice comes for all the games that start "
        "then. Its Show games button opens the league.",
        "Click the bell again: it goes out, and the line leaves Watch Alerts.",
    ),
)
