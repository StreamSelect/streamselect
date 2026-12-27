from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=251,
    version="1.17.0",
    date="2026-12-27",
    title="One way to reorder, one Order menu in Sports, and better alerts for movies and series",
    items=(
        "Discover's shelves, the sidebar sections in Settings and the preferred prefixes in "
        "Preferences are now moved like Sports' leagues: drag a row by its handle, or press "
        "Ctrl+Up or Ctrl+Down on it.",
        "Manage shelves has small icons in place of rows of text buttons, and a shelf can be "
        "hidden or collapsed from any section.",
        "In Sports, By sport and By start time moved into the Order menu.",
        "Alerts for movies and series have the same editor as the TV guide's: all words or any "
        "word, words to leave out, movies or series. New alerts match whole words. Alerts you "
        "already have match as before, and Manage Watch Alerts can now edit them.",
        "A programme on many channels in Watch Alerts says how many more there are, where the "
        "list used to stop at ten. How many are listed is in Settings, Watch Alerts.",
        "Scrolling a recipe's Show all loads further titles almost at once.",
    ),
    test_steps=(
        "Discover, manage shelves: drag a shelf by its handle; it moves within its group and "
        "stays there after you close the window.",
        "Settings, Sidebar: drag a section, click OK: the sidebar follows the new order.",
        "Preferences, Version Preferences: move a prefix, remove one with ×, restart: the list is as you left it.",
        "Sports, Order: choose By start time: one list of all sports. Choose By sport to go back.",
        "Watch Alerts, +: make an alert with a word to leave out. Then Manage, Edit, change it "
        "and Save: the matches change, and there is no burst of messages.",
        "Settings, Watch Alerts: set the channels listed under a programme to 2: a programme on "
        "more shows two and a line such as \"and 5 more\".",
        "Open a recipe, Show all, and scroll: after the first pause more titles come without a wait.",
    ),
)
