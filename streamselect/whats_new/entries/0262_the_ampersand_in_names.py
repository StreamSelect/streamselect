from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=262,
    version="1.18.0",
    date="2026-12-29",
    title="The \u201c&\u201d in names shows everywhere",
    items=(
        "Some buttons and menus dropped the \u201c&\u201d from a name, so Science & Technology read "
        "\u201cScience  Technology\u201d. Genres, teams, channels and titles now keep it.",
        "In the details panel, a length under an hour reads \u201c22 MINUTES\u201d instead of \u201c22M\u201d.",
    ),
    test_steps=(
        "Open the Genre filter and right-click Action & Adventure: the menu says Only \u2018Action & Adventure\u2019.",
        "When a source refresh finds a new genre with an \u201c&\u201d, the list of new values shows it.",
        "In Sports, find a team with an \u201c&\u201d in its name, such as Brighton & Hove Albion: the game row shows it.",
        "Open a comedy series with short episodes: the line above the title ends with its length in minutes, "
        "such as \u201c22 MINUTES\u201d.",
    ),
)
