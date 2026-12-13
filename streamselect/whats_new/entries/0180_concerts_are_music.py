from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=180,
    version="1.8.1",
    date="2026-12-13",
    title="Concerts are filed under Music",
    items=(
        "Titles a source files under concerts now carry two genres, Concerts and Music, and "
        "\\"Concert\\" and \\"Concerts\\" are one genre.",
        "Music channels a source files under \\"Musica\\" now carry the Music genre.",
        "French stage-show collections (\\"Spectacle / Concert\\": mostly stand-up specials) "
        "are left out of Music.",
        "Channels already in your library are re-tagged once on the next launch.",
    ),
    test_steps=(
        "After the launch's background tasks finish, filter by the Music genre: concert "
        "films (e.g. from a \\"Music/Concerts\\" collection) and \\"Musica\\" channels are listed.",
        "Filter by the Concerts genre: the same concert films are listed, and the "
        "\\"Spectacle / Concert\\" stand-up specials are not.",
    ),
)
