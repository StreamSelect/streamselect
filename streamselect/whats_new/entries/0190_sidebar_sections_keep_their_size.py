from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=190,
    version="1.8.3",
    date="2026-12-13",
    title="Opening and closing a sidebar section leaves the others alone",
    items=(
        "Closing a sidebar section and opening it again now puts every section back "
        "where it was. Before, the section above or below, usually Watch Alerts, grew a "
        "little on every click.",
    ),
    test_steps=(
        "Note the height of Watch Alerts, then click the Recordings header ten times: "
        "Watch Alerts and Recordings end at the same heights they started at.",
        "Do the same with the Watch Queue header: no section creeps taller.",
    ),
)
