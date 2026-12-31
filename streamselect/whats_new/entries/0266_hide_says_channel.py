from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=266,
    version="1.19.0",
    date="2026-12-31",
    title="Hide says what it hides",
    items=(
        "On a live channel or a sports event, the menu now says \u201cHide this channel everywhere\u201d: the whole "
        "channel goes, not only what is on it. Point at it to see how to bring the channel back.",
        "The other items in a channel's right-click menu now show their explanations too when you point at them.",
    ),
    test_steps=(
        "Open Sports, right-click a card under Everything else: the menu says Hide this channel everywhere, and "
        "pointing at it says how to undo it.",
        "Choose it, then open the channel list and click Hidden above it: the channel is there. Right-click it and "
        "choose Unhide: it is back.",
        "Right-click a movie: the menu still says Hide.",
    ),
)
