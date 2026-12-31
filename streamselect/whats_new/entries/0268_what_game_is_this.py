from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=268,
    version="1.19.0",
    date="2026-12-31",
    title="Tell Sports what a game is",
    items=(
        "Right-click any game in Sports and choose \u201cWhat game is this?\u201d to set its sport, league and teams. "
        "With a league and both teams it becomes a normal game, with alerts and recording.",
        "Every card and line in Sports now has the same right-click menu. The ones under More basketball and "
        "Everything else can be marked as finished, or reported as Nothing showing or Not this game, like the others.",
        "\u201cYour answers\u201d in Settings, Sports lists every game you set or marked finished there. Search it, and "
        "undo one or all of them, even after the games are over.",
        "An event's title no longer repeats the sport it is listed under.",
    ),
    test_steps=(
        "In Sports, right-click a card under More basketball that is on now: Mark as finished, Nothing showing, Not "
        "this game, What game is this? and Why is this here? come first. Right-click a normal game card: the same "
        "items, then its alerts and recording.",
        "Choose Nothing showing on a card with several channels: another channel is offered first, and the reported "
        "one has a flag in the list.",
        "Choose What game is this?, pick a league and save: the card moves to that league as a normal game card with "
        "all its channels. Right-click it, choose What game is this? again, then Undo my answer: it goes back.",
        "Choose Mark as finished on a More basketball card: it goes away.",
        "Open Settings, Sports, Your answers: both are listed. Search for a team, press Undo, then Put back. Close "
        "Settings: Sports shows the result.",
    ),
)
