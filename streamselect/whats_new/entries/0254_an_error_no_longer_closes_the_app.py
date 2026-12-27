from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=254,
    version="1.17.0",
    date="2026-12-27",
    title="An unexpected error no longer closes the app",
    items=(
        "If a button or something in the background fails unexpectedly, the app keeps running "
        "and your stream or recording goes on. A short notice tells you, and the details go in the log.",
        "Watch Alerts writes \u201cin 5 min\u201d instead of \u201cin 5m\u201d, and \u201cnow\u201d at the start.",
        "You choose what counts as soon: Settings, Alerts, \u201cCount down when it starts within\u201d. "
        "It ships as 1 hour; anything further away shows the time it starts.",
    ),
    test_steps=(
        "Look at Watch Alerts with something starting within the hour: it says \u201cin N min\u201d.",
        "Settings, Alerts: set \u201cCount down when it starts within\u201d to 2 hours and press OK. "
        "Something 90 minutes away now says \u201cin 1 h 30 min\u201d.",
        "Drag the Watch Alerts section taller and shorter, and open and close its groups: "
        "each list is as tall as its rows, with no gap.",
    ),
)
