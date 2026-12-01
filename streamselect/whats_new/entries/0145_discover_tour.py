from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=145,
    version="1.5.2",
    date="2026-12-01",
    title="A short tour of the new Discover",
    items=(
        "The first time you open Discover after updating, a short tour shows how it works now: "
        "its sections and folding them, pinning, an open shelf (scrolling, the Watch Later "
        "button, your rating marks, right-click), the poster tiles of collapsed shelves, and "
        "finding a shelf by name.",
        "It shows once. Tools ▸ Show tips again shows it again.",
    ),
    test_steps=(
        "Tools ▸ Show tips again, then open Discover: once it has loaded, the tour starts and "
        "rings each part in turn (only parts on screen).",
        "Finish or stop it, switch away and back: it doesn't start again.",
    ),
)
