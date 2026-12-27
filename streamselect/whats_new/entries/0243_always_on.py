from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=243,
    version="1.16.0",
    date="2026-12-26",
    title="Guide: a tab for the channels that are always on",
    items=(
        "The guide has a new tab, Always On: the 24/7 channels that play one show, actor or "
        "theme all day. They have no programme times, so they are listed by what they play.",
        "They are grouped by your sources' own collections. The list on the left goes to a "
        "group, and Edit chooses which groups are listed.",
        "Order sorts by most watched, last watched or A to Z. The groups can be ordered too, "
        "or turned off for one long list.",
        "The search looks in every group at once.",
    ),
    test_steps=(
        "Open the guide and click Always On: titles are listed under groups such as Comedy "
        "and Drama, without \"24/7\" in front.",
        "Click a title: its details open. Double-click it: it plays.",
        "Click a group in the list on the left: the page goes to that group.",
        "Order > In each > Most watched: channels you have played come first in their group. "
        "Pick A to Z: the titles are in alphabetical order.",
        "Order > Groups > Not grouped: one list of everything, and a group on the left shows "
        "only that group until you click it again.",
        "Type part of a show's name in the search: it is found in whichever group it is in, "
        "with the word marked.",
        "Click +1 channel on a row that has it: every channel playing that title is listed.",
        "Edit the list on the left, untick a group and press Done: the group is gone from the "
        "page, and the line at the bottom says one group is not listed.",
        "Restart the app: the order and the groups you chose are kept.",
    ),
)
