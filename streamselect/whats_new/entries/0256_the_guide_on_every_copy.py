from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=256,
    version="1.17.1",
    date="2026-12-27",
    title="Listings on every copy of a channel",
    items=(
        "When a source has a channel in HD, FHD and SD, all of them now show what is on. Only one of "
        "them did before, and the others looked as if they had no guide.",
        "They share the listings when the name is the same apart from the quality and the country fits.",
        "A few channels lose listings that were meant for a differently named one, such as Nicktoons' "
        "listings on Nickelodeon. The setting below brings most of them back, marked.",
        "New in Settings, Metadata & API Keys: \u201cShow listings on less sure channels too\u201d. It adds "
        "channels the source gives the same listings under a different name. They are marked LESS SURE, and "
        "Filters in the guide can show only those, so you can check them.",
        "If a channel's listings are wrong, right-click it and choose Clear EPG link. Alerts and Sports "
        "never use less sure listings.",
    ),
    test_steps=(
        "Open the TV guide, What's On, and wait a moment. Under Filters, tick HD: channels are listed that "
        "had no guide before. A show is still one row, with its other channels behind the + count.",
        "Click the HD copy of a channel whose SD copy has a guide: the details show Now Playing and Up Next.",
        "Settings, Metadata & API Keys: tick \u201cShow listings on less sure channels too\u201d and press OK. "
        "In What's On, Filters now has a Listings column. Tick Less sure: the channels say LESS SURE, and the "
        "tooltip names the station the listings are for.",
        "Untick it in Settings: those channels lose their listings again.",
    ),
)
