from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=225,
    version="1.12.1",
    date="2026-12-26",
    title="Quicker after opening, and in Sports and the guide",
    items=(
        "Finding games no longer slows the rest of the app down, and it finishes about four times sooner.",
        "Opening on Discover or Sports no longer loads page after page of the channel list behind it.",
        "The guide's Browse and On Now find their programmes much sooner.",
    ),
    test_steps=(
        "Start the app and open Sports straight away: it opens without freezing while \"Looking for new games\" shows.",
        "Start the app again and open the guide, then Browse: programmes appear within a second or two.",
        "Go to Search with no words, and scroll to the end of the list: more channels keep loading.",
    ),
)
