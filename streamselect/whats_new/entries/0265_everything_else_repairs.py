from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=265,
    version="1.19.0",
    date="2026-12-31",
    title="Everything else in Sports: clicks, times and sports put right",
    items=(
        "Click a card under Everything else, or under Other broadcasts on now, to see its details. Right-click it, "
        "or a line for a later event, for the channel's menu, which can also copy its channel id.",
        "Events on ESPN+ and some other services were listed hours early, so many marked live had not started. "
        "Their times are now right.",
        "ESPN+ events labelled Football are American football, not soccer.",
        "A channel group's name, such as Soccer PPV, no longer decides an event's sport. NBA and NHL games listed "
        "there are now recognised by their teams.",
        "A college game is no longer called men's or women's only because of the teams playing, and \u201cCleveland "
        "St\u201d and \u201cCleveland State\u201d are one team.",
    ),
    test_steps=(
        "Start the app and wait for \u201cRe-sorting sports and events\u201d to finish, then open Sports and go to "
        "Everything else.",
        "Compare an ESPN+ card with the ET time in its title: the two agree, and a card marked live has started.",
        "Click a card beside its play line: the details panel shows that channel. Click the play line: it plays.",
        "Right-click a card and a line for a later event: the menu opens. Choose Copy channel id and paste it.",
        "Open a card's +N channels and right-click one of them: the menu is for that channel.",
        "Choose Hide on an event with one channel: its card goes away.",
    ),
)
