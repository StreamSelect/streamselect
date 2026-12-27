from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=236,
    version="1.15.0",
    date="2026-12-26",
    title="Sports as a guide",
    items=(
        "Sports now has List and Guide at the top. Guide puts every game that is on or still to come side by side along the hours, all sports together, using what you have ticked in the side list.",
        "Click a game that is on and its card opens right under it, with its channels. Click again to close it. Games still to come have the same alert bell as in the list.",
        "Blue is on now, green is a game you have an alert for, and a dashed outline is a less certain game. Scroll right for later games; long stretches without a game are left out.",
        "Finished games and other broadcasts stay in List. How many channels an open game lists before scrolling is in Settings, Sports.",
    ),
    test_steps=(
        "Open Sports and click Guide: games of every ticked sport are boxes along the hours, with a green line at the time it is now and no sport headings.",
        "Click a game with a blue outline: its card opens under its row and the rows below move down. Scroll its channels, then double-click one: it plays. Click the game again: the card closes.",
        "Click the bell on a later game and choose an alert: the game's outline turns green. Right-click a game: the same menu as in the list.",
        "Scroll right with the bar at the bottom, or Shift and the wheel: later games come in and the hours stay at the top.",
        "Click a team in the side list: the guide goes to its game. Click Everything else: it switches to List and goes there.",
        "Leave Sports in Guide, restart the app: Sports opens in Guide.",
    ),
)
