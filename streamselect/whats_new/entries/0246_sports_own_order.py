from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=246,
    version="1.16.0",
    date="2026-12-26",
    title="Sports: put the sports and leagues in your own order",
    items=(
        "While you edit the list on the left, each sport and league has a handle. Drag it to "
        "where you want it; a league moves within its sport.",
        "The order button is now a menu: Most watched first, A to Z, or My order. Your order is "
        "kept when you switch to another.",
        "A sport or league that is new to your order goes after the ones you placed.",
    ),
    test_steps=(
        "Open Sports and click the sliders button beside the search box: every sport has a "
        "handle on its left.",
        "Drag a sport by its handle: a line shows where it will go. Let go: the list and the "
        "games beside it take the new order, and the order button says My order.",
        "Open a sport in the list and drag one of its leagues up: it moves within its sport only.",
        "Click the order button and pick A to Z, then My order: your order is back.",
        "Click Done: the handles are gone. Restart the app: the order is kept.",
    ),
)
