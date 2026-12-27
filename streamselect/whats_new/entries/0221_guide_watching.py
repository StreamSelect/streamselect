from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=221,
    version="1.12.0",
    date="2026-12-26",
    title="The guide: your shows and your channels on one page",
    items=(
        "Watching replaces the Watchlist, My Channels and Discover tabs. Your shows are cards, what is on now first and outlined in green; a word that finds several shows lists each with its own time and channel.",
        "Every show plays on one channel: the one you last played, or the best picture. Press +N to see the others and make one your preferred channel for that show.",
        "Your channels are underneath with the next few hours side by side: the ones you pinned, your favorites, the ones you play most, then channels that often show what you watch for.",
    ),
    test_steps=(
        "Open the guide with something in your watchlist: Watching shows a card per item, those on now first with a green outline.",
        "Press +N on a card: its channels open underneath. Point at one and press PREFERRED: the card now names that channel, also after a restart.",
        "Press Edit on a card: the rule opens in it. Items with nothing scheduled are one line of chips; press one to edit it.",
        "Point at a channel under Your channels: a pin and an × appear. Pin it: it moves to Pinned. Remove one: it goes, and \"1 removed\" brings you to where it can come back.",
    ),
)
