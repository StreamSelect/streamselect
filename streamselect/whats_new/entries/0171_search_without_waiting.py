from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=171,
    version="1.8.0",
    date="2026-12-10",
    title="The channel list and Watch Alerts no longer stall at launch",
    items=(
        "Searching compared text in a way that had to wait its turn whenever anything "
        "else in the app was busy, which at launch is nearly always. A remembered search "
        "could take 7 to 8 seconds to show the list; it now takes about 1.",
        "Watch Alerts' guide matches, re-checked at launch and during refreshes, use the "
        "same faster comparison, so they no longer slow everything else down.",
        "Searches with accented or non-Latin letters still match regardless of case "
        "(\"école\" finds \"ÉCOLE\").",
    ),
    test_steps=(
        "Search for a common word (e.g. \"the\"), quit, and relaunch: the list with the "
        "remembered search appears within a couple of seconds.",
        "Search \"école\" (or another accented word): titles written in capitals "
        "(\"ÉCOLE …\") are found.",
        "With a Watch Alert rule for a team, open the guide: its matches list as before.",
    ),
)
