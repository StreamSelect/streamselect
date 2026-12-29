from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=258,
    version="1.18.0",
    date="2026-12-29",
    title="Find subtitles for a movie or an episode",
    items=(
        "New, and off until you turn it on in Settings \u2192 Subtitles: \u201cFind subtitles\u201d in the details "
        "panel and the right-click menu looks for subtitles on the internet. No account and no key.",
        "The ones most likely to be in time with your video come first, each saying why. How many are "
        "listed is up to you.",
        "What you pick is remembered for that copy, and so is a timing shift you make in the player.",
        "Pick your languages in order, and add other subtitle sources by their address.",
    ),
    test_steps=(
        "With the setting off, open a movie: the details panel has no Subtitles section and the right-click "
        "menu has no \u201cFind subtitles\u201d.",
        "Turn on Settings \u2192 Subtitles \u2192 Find subtitles for movies and episodes. Right-click a movie and "
        "choose Find subtitles: the details panel opens, searches, and lists the best matches with reasons.",
        "Pick one and play the movie: the subtitles are shown. Press Z a few times, wait three seconds, close "
        "the player and play it again: the same shift is used, and the section says how far.",
        "While it plays, click the playback readout and open Subtitles: earlier, later, reset and Choose another "
        "are there.",
        "Press Remove in the section and play again: the subtitles are gone.",
        "Open an episode in a series: its Subtitles section finds files for that episode.",
    ),
)
