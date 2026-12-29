from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=261,
    version="1.18.0",
    date="2026-12-29",
    title="One genre, whatever language it was written in",
    items=(
        "Genres written in another language now count as the English one: Avontuur, Avventura and avantura are all "
        "Adventure. The app knows the usual genre names in 28 languages.",
        "Movies and series also get a genre from a category written in another language, such as "
        "\u201cACTIE\u201d or \u201cT\u00c9L\u00c9FILM\u201d. Live channels are not changed.",
        "Suspense stays its own genre, and its titles are listed under Thriller too.",
        "Your library is updated once, in the background, the first time you open this version.",
    ),
    test_steps=(
        "Open the app and let the background update finish, then open the Genre filter: Avontuur, Avventura and "
        "Storia are gone, and Adventure and History are still there.",
        "Choose only Suspense and note a movie, then choose only Thriller and search for it: it is there too.",
        "Choose only TV Movie: French movies from the T\u00c9L\u00c9FILM category are listed.",
    ),
)
