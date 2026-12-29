from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=259,
    version="1.18.0",
    date="2026-12-29",
    title="See which version you were watching",
    items=(
        "In \u201cAvailable in\u201d, a version you can resume now has a small pie showing how far in you are, and "
        "one you have watched has a green tick. Hover for the details.",
        "The mark also shows on the button a version is tucked behind, such as \u201c+2 filtered\u201d.",
    ),
    test_steps=(
        "Play part of a movie that has several versions, stop it, then open another version of it: the one "
        "you played has a pie on its button. Hover it: it says where it can be resumed from.",
        "Click that button: the page shows that version, with Resume.",
        "Collapse the Filtered row when the started version is in it: \u201c+N filtered\u201d has the pie.",
        "Mark a version as watched, then open another version: the watched one has a green tick.",
    ),
)
