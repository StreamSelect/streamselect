from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=178,
    version="1.8.1",
    date="2026-12-13",
    title="Likes and dislikes stay with the title you rated",
    items=(
        "When a source reuses a movie or series number for a different title, your like or "
        "dislike follows the title you rated instead of passing to the new one. Your "
        "existing likes and dislikes carry over on the first launch.",
    ),
    test_steps=(
        "Launch once and open a title you liked before: the thumbs-up is still shown, and "
        "Recommendations still reflect your likes.",
        "Like a movie, dislike another, then refresh their source: both still show your "
        "rating, and clicking the same thumb again clears it.",
    ),
)
