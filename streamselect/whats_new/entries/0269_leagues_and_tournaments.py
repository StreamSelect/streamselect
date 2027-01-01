from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=269,
    version="1.19.0",
    date="2026-12-31",
    title="Leagues and tournaments in Sports",
    items=(
        "World Juniors hockey is in Sports, with its own section and bell.",
        "A league's bell now also rings for games the TV listings announce without naming the teams, as they often do "
        "for tournaments.",
        "In \u201cWhat game is this?\u201d, type any league or tournament that is not listed, such as World Cup, Olympics "
        "or a high school tournament. It is offered again next time, and with both teams it becomes a normal game with "
        "alerts.",
    ),
    test_steps=(
        "In Sports, once it has looked for new games, go to World Juniors under Hockey while a game is on or to come: "
        "it has a section with a bell. Click the bell: it lights.",
        "Wait for the next World Juniors start: one notification says it is starting, even when no teams are named.",
        "Right-click a card under Everything else, choose What game is this?, pick Hockey, type a new name under League "
        "or tournament and save: the game moves to a section of that name, with a bell.",
        "Open What game is this? on another card and pick Hockey: the name you typed is in the list.",
        "Pick a sport and type a tournament for an event without teams, such as a race: its card shows both.",
    ),
)
