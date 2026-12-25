from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=199,
    version="1.10.0",
    date="2026-12-24",
    title="A failed automatic refresh no longer repeats every five minutes",
    items=(
        "When an automatic refresh of a source failed (for example, the source "
        "answered with no live channels), StreamSelect tried again every five "
        "minutes until one succeeded. Each attempt re-processed the whole source "
        "and re-ran the sports game finder, which caused short freezes all over "
        "the app. A failed automatic refresh now waits one full refresh interval "
        "before trying again. The Refresh button still works at any time.",
    ),
    test_steps=(
        "Set Settings > live channel refresh to every 15 minutes, then make the "
        "source fail (turn off the network) and wait for an automatic refresh: it "
        "fails once, and the log shows no new \"live-refresh: enqueuing\" line for "
        "that source on the next five-minute tick.",
        "About 15 minutes later it tries again; turn the network back on before "
        "then and that attempt succeeds.",
        "Press Refresh on the source while it is failing: it refreshes straight away.",
    ),
)
