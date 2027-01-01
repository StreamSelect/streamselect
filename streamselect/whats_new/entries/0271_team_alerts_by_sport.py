from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=271,
    version="1.19.0",
    date="2026-12-31",
    title="Team alerts for one sport, and nicknames remembered",
    items=(
        "An alert for a team now covers that team in its own sport. For a college team it covers that league too, so "
        "women's hockey doesn't bring men's hockey or baseball.",
        "More team alerts, in the same menu, lets you choose the league, the sport or any sport for each team.",
        "Alerts also find events under More and Everything else that name your team. The notice says when the sport or "
        "league isn't known. Events an alert covers have a green outline.",
        "Recording every game of a team follows the same choice, and never records an event whose league isn't known.",
        "Alerts you already had still cover any sport. Change them from the same menu.",
        "What game is this? fills in a team's other name once you have given it for that team and league.",
    ),
    test_steps=(
        "In Sports, right-click the bell of a pro game: the menu offers every event of each team in that sport. Open "
        "More team alerts and pick any sport: open the menu again and that choice is the ticked one.",
        "Right-click an event under Everything else that names two teams: the alert items are there. Turn one on: the "
        "card gets a green outline, and the event is listed in Watch Alerts.",
        "In What game is this?, give a team a name under Also called and save. Open it on another event, choose the "
        "same league and team: the name is filled in.",
    ),
)
