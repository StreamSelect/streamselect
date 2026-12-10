from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=176,
    version="1.8.0",
    date="2026-12-10",
    title="Progress cards say each thing once, and readably",
    items=(
        "A progress card's percentage now sits beside its bar instead of on it, so it "
        "stays readable past halfway (it was white on the filled part). The metadata "
        "scan's count moved beside its bar the same way.",
        "The \"41 / 100 (41%)\" line under the bar is gone: the bar already shows how far "
        "along it is.",
        "A source refresh's card finishes when its channels are done. The programme guide "
        "has its own card, so the refresh card no longer sits at 100% waiting on guide "
        "steps.",
    ),
    test_steps=(
        "Refresh a source: its card shows a bar with the percentage to its right, readable "
        "the whole way, and no \"N / 100\" line.",
        "For a source with a guide: the refresh card lists Fetching, Storing and Parsing "
        "only and finishes when they are done; the \"EPG: <source>\" card shows the guide "
        "download on its own.",
        "Open Background Metadata Enrichment and start it: the \"N / total\" count sits beside "
        "its bar and stays readable past halfway.",
    ),
)
