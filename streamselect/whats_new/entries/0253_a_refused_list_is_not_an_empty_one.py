from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=253,
    version="1.17.0",
    date="2026-12-27",
    title="A source that refuses a refresh no longer looks empty",
    items=(
        "When an address refuses to give its channel list, the app now tries the source's next "
        "address. It used to take the refusal for an empty list and stop.",
        "If a source sends its live channels but refuses its movies or series, the ones you have "
        "stay. They could be taken for dropped titles and removed.",
        "A listing the source sends with no name is shown as \u201cUntitled movie\u201d with its number, "
        "not as a blank row.",
        "After changing the theme, the selected row in a list is readable. Its text kept the first "
        "theme's colour, near white even on a light theme.",
        "Right-clicking a poster or a genre in the preview no longer counts as a click.",
    ),
    test_steps=(
        "Refresh a source: it loads, and its movies and series are still there.",
        "Settings, Interface: change from a dark theme to Daylight and select a row in the channel "
        "list and in History: the text is dark. Change back: it is light.",
        "In Sports, open a game and right-click a channel row, then Hide from its league's games: "
        "\u201cHide this channel everywhere\u2026\u201d is last, with the hide icon.",
        "Open a movie's preview: click a genre (it opens that genre), then right-click it (nothing happens).",
        "Click a sidebar section's title: it collapses and expands.",
        "Resume a half-watched movie from the details pane and from its right-click menu.",
    ),
)
