from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=247,
    version="1.16.0",
    date="2026-12-27",
    title="Sports: add a league of your own",
    items=(
        "While you edit the list on the left, it ends with Add a league. Give it a name, a sport "
        "and the words your channel lists use, and it shows the games it would find before you add it.",
        "Its teams come with it. Click one to rename it, join it to another spelling, or say it "
        "is not a team.",
        "A league you added has a pencil beside it while you edit, to change or remove it.",
        "If a later version of the app has the league built in, you are asked once which to use.",
    ),
    test_steps=(
        "Open Sports, click the sliders button beside the search box, scroll the list to the end "
        "and click Add a league: a window opens and Add league is greyed out.",
        "Type NHL as the name and as the words, with Hockey: it says Sports already has it.",
        "Type a league Sports does not have, such as ECHL: after a moment it says how many games "
        "it found, with a few of them and a list of teams.",
        "Click a team, type another name and click Use this name: the list shows your correction, "
        "and Undo this takes it back.",
        "Click Add league: the league is in the list on the left with a pencil, and its games "
        "appear once the search for games ends.",
        "Click the pencil, then Remove league: the league and its games are gone.",
    ),
)
