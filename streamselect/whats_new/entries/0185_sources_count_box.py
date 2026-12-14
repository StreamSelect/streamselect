from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=185,
    version="1.8.1",
    date="2026-12-13",
    title="The Sources count shows when a subscription is running out",
    items=(
        "The sidebar's Sources line now shows the number of active sources in an outlined "
        "box on the right, like the other sections' counts.",
        "The outline turns purple once most of a source's subscription has passed, pink in "
        "its last days, and red once it has expired, with a clock beside the number. Point "
        "at the box to see which source and when.",
        "Settings ▸ Sidebar ▸ Subscriptions sets both points: how much of the subscription has "
        "passed (80% to start) and how many days count as urgent (7 to start). The same "
        "colours show in the Sources manager and the source editor.",
    ),
    test_steps=(
        "Look at Sources at the bottom of the sidebar: the number of active sources sits in "
        "an outlined box on the right.",
        "Point at the box: the tooltip says how many sources are active and lists any that "
        "are running out, with their dates.",
        "In Settings ▸ Sidebar ▸ Subscriptions, set 'Urgent in the last' above the days your "
        "source has left and press OK: the outline turns pink and a clock appears.",
        "Set it back below the days left: the outline returns to normal, or purple if the "
        "'Warn when this much has passed' share is already reached.",
    ),
)
