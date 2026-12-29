from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=257,
    version="1.17.1",
    date="2026-12-29",
    title="More movies and series know what kind they are",
    items=(
        "A movie or series now gets its genre from a category that names one among other words, in "
        "many languages: \u201cKinder Filme\u201d and \u201cKinderen\u201d are Kids, \u201cWestern Filmovi\u201d is Western.",
        "Christmas and Religious are new genres.",
        "Your library is updated once in the background after this version starts. Nothing is hidden or "
        "shown because of it, and live channels are unchanged.",
    ),
    test_steps=(
        "Start the app and give the background update a minute. Open the Genre filter: Christmas is listed, "
        "and choosing it shows Christmas movies.",
        "Choose Kids: movies from children's categories are listed, more than before.",
        "Open one of them: its details show the genre.",
        "Live channels: the kids and religious ones you had before are the same ones as now.",
    ),
)
