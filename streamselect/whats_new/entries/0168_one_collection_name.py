from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=168,
    version="1.7.2",
    date="2026-12-09",
    title="One name for each collection",
    items=(
        "A title's collection now has one name everywhere: the one its row shows (AMAZON PRIME, "
        "NETFLIX MOVIE). Browse, filters, recipes and Global Exclusions used to list leftover "
        "words from the source's category instead (\"Ar-Sub\", \"Movies\"), so the same "
        "collection had two names and many rows had none.",
        "Plain words like \"Series\" or \"Film\" are no longer listed as collections.",
        "Collections you excluded stay excluded under their new names.",
        "The first launch after updating takes a few seconds to rename them.",
    ),
    test_steps=(
        "Open Browse ▸ Collection: the names match the collection shown on channel rows "
        "(e.g. AMAZON PRIME), and there is no \"Series\" or \"Ar-Sub\".",
        "Click a collection in Browse: every row listed shows that collection on its row.",
        "Open Global Exclusions: a collection you had excluded is still listed (under its row "
        "name) and its titles stay hidden.",
    ),
)
