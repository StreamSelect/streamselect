from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=234,
    version="1.13.1",
    date="2026-12-26",
    title="Guides from the right country",
    items=(
        "When several countries have a channel of the same name, each gets the guide of its own country. Before, the last one in the list got it, so a Danish Animal Planet guide could end up on a Vietnamese channel.",
        "When the only channels of that name are from other countries, none of them gets the guide.",
    ),
    test_steps=(
        "Open EPG, What's On, and wait a moment: the guide matches itself again. Search for a channel several countries have, such as Animal Planet: the Danish listings are on the Danish channel.",
    ),
)
