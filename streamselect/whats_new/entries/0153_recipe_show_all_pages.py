from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=153,
    version="1.7.0",
    date="2026-12-01",
    title="A recipe's Show all shows every match",
    items=(
        "Show all on a recipe kept loading only about 120 titles, however many matched. It now "
        "loads more as you scroll, all the way to the last match.",
    ),
    test_steps=(
        "Recipes: add a big genre such as Comedy (thousands of matches) and click Show all.",
        "Keep scrolling down: more titles keep appearing past the first 120, page after page, "
        "with no repeats.",
    ),
)
