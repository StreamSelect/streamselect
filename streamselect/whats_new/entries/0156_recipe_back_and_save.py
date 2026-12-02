from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=156,
    version="1.7.0",
    date="2026-12-01",
    title="Recipes: a plain Back, and Save from the full results",
    items=(
        "A recipe's full results (Show all) start with the same outlined ← Back as every "
        "other page, in place of \"Build recipe\". Discover's See all uses that Back too.",
        "The full results have their own Save, so you can save the recipe without going "
        "back to the builder first.",
    ),
    test_steps=(
        "Recipes: add an ingredient and click Show all. Top left reads ← Back in an outlined "
        "button; clicking it returns to the builder with the ingredient still there.",
        "Show all again and click Save beside the filter box: the Saved tab opens with the "
        "new recipe.",
        "Discover: open a shelf's See all; its Back is the same outlined button.",
    ),
)
