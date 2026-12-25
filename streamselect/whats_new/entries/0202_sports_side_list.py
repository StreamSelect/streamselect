from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=202,
    version="1.10.0",
    date="2026-12-25",
    title="Sports: pick your sports from a side list",
    items=(
        "A list beside the games has every sport and its leagues. Tick the ones you want, or "
        "click a name to show only that one. Select all and Select none do the rest.",
        "Search finds sports, leagues, teams, broadcasts and channels in every sport, ticked "
        "or not, and shows where each match is.",
        "The arrow collapses the list to a strip of icons that still switches sports. In a "
        "narrow window it collapses by itself.",
        "The league buttons in each sport's heading are gone: the ticks replace them. Leagues "
        "you had hidden stay hidden.",
    ),
    test_steps=(
        "Open Sports: the list is on the left with every sport ticked, except leagues you "
        "had hidden before.",
        "Click Basketball: only basketball shows. Click Hockey: only hockey shows. Tick "
        "Basketball's box: both show.",
        "Expand Hockey with its arrow and untick a league: its games go, and Hockey's box "
        "shows a filled square.",
        "Click Select none: the games say \"No sports selected\". Click Select all: "
        "everything is back.",
        "Search for a team: the list shows its sport, league and name, and the games beside it "
        "are the matches. Click the team to narrow to it, then clear the box: your ticks are "
        "unchanged.",
        "Click the arrow at the top of the list: it becomes a strip of icons. Click one: only "
        "that sport shows. Restart the app: the strip and your choice are still there.",
        "Make the window narrow: the list collapses. Widen it: the list is back.",
    ),
)
