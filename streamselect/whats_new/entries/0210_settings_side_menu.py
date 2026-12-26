from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=210,
    version="1.10.3",
    date="2026-12-26",
    title="Settings is one page, with a side menu that jumps around it",
    items=(
        "Every section is on one page you can scroll. The menu on the left jumps to a section, or "
        "to a group inside it, and follows along as you scroll.",
        "Find a setting now narrows the menu to the groups with a match, and highlights every match "
        "on the page.",
        "The menu collapses to icons, and the explanations on the right collapse too. While they are "
        "collapsed, hover a setting to read about it.",
        "The mouse wheel always scrolls the page. It no longer changes a value under the pointer.",
    ),
    test_steps=(
        "Open Settings and scroll with the wheel from top to bottom, passing over lists and number "
        "boxes: the menu highlight follows and no value changes.",
        "Click the arrow beside Interface, then Channel List: the page and the explanations go there.",
        "Type refresh in Find a setting: only groups with a match stay in the menu, with counts, and "
        "matching rows are highlighted. Clear it: the whole menu is back.",
        "Collapse the menu and the explanations, close Settings and open it again: both are still "
        "collapsed. Hover the word Buffering: its explanation shows.",
    ),
)
