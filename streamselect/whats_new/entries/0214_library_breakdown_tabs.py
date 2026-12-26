from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=214,
    version="1.10.3",
    date="2026-12-26",
    title="Library Breakdown covers your whole library",
    items=(
        "Tools ▸ Library Breakdown has five more tabs: Genres, Languages and regions, Kinds and formats, "
        "Copies, and Exclusions.",
        "Each shows what decided it, such as the title's own information, its name, its collection or a "
        "guess, and which collections hold what has no genre or language.",
        "Copies shows how many of your listings are the same title again, and Exclusions what each of your "
        "exclusions hides.",
        "Clicking a count lists every title it counted, including ones your exclusions hide elsewhere.",
    ),
    test_steps=(
        "Tools ▸ Library Breakdown ▸ Genres: click Comedy, and the card on the right lists the collections "
        "Comedy sits in.",
        "Languages and regions: click the count beside a language you exclude. The list opens with those "
        "titles and no bar saying they are filtered out. Close the chip: the normal list is back, with "
        "your exclusions.",
        "Copies: click the number beside the first movie; the list shows that many copies of it.",
        "Exclusions: click another rule, and the right card lists what it is made of.",
    ),
)
