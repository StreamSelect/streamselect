from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=237,
    version="1.15.0",
    date="2026-12-26",
    title="Side lists take one line less",
    items=(
        "In Sports, What's On and Settings, the arrow that collapses the side list is now to the left of its search box.",
        "In Sports and What's On, Edit is now the sliders button to the right of the search box. Select all, Select none and Done show under it while you edit.",
    ),
    test_steps=(
        "Open Sports: the arrow, the search box and the sliders button share one line, and the first sport is right under them.",
        "Click the sliders button: it lights up, tick boxes appear, and Select all, Select none and Done show on a line below. Click Done: the line goes away.",
        "Type in the search box: the list does not move down. Clear it, then click the arrow: the list collapses to its strip.",
        "Open EPG, What's On, List: the region list has the same line. Open Settings: the arrow is left of Find a setting.",
    ),
)
