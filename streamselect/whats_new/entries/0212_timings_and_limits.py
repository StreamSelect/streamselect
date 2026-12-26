from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=212,
    version="1.10.3",
    date="2026-12-26",
    title="Forty more timings and limits are yours to set",
    items=(
        "Settings pages have more under Timings and limits: how long alerts stay up, how long an event "
        "with no end time lasts, how many titles History, See all and a filter section list, how long "
        "to wait for a free connection, and more.",
        "The technical ones, like how often things are checked, are behind Advanced.",
        "Each shows its default once you change it, with a Reset.",
    ),
    test_steps=(
        "Settings, find \"stays\": Watch Alerts shows \"An alert stays on screen\". Set 30 s, OK: the next "
        "Watch Alert stays up 30 seconds.",
        "Settings ▸ Playback ▸ Timings and limits ▸ Advanced: the button opens and collapses the "
        "technical rows; Find \"reconnects\" opens it by itself.",
        "Settings ▸ Sidebar ▸ Titles listed in History: set 20, OK, and collapse and expand History after "
        "the next play: it lists 20. Reset puts back 300.",
    ),
)
