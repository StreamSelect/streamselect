from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=260,
    version="1.18.0",
    date="2026-12-29",
    title="Your marks on posters, and on each version",
    items=(
        "A poster in Discover, Recipe or Search now shows that you watched, liked, favorited or queued a title "
        "whichever version you did it on.",
        "In the details panel, each button in \u201cAvailable in\u201d shows the marks of that version only: "
        "favorite, Watch Later, liked, disliked and not interested, next to the watched tick.",
        "Clicking a poster\u2019s lit Watch Later or Not interested button clears it on the version that has it.",
    ),
    test_steps=(
        "Like and favorite one version of a movie that has several, then find the movie in Discover and in Search "
        "as posters: the poster shows both marks, whichever version it opens.",
        "Open another version of it: the big poster and the buttons show that version\u2019s own state, and only "
        "the button of the version you marked has the icons. Hover it to read them.",
        "Add a version to Watch Later, then click the lit bookmark on the movie\u2019s poster in Discover: that "
        "version leaves the queue.",
        "Build a recipe that includes the movie: its poster has the marks too.",
    ),
)
