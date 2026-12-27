from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=227,
    version="1.12.1",
    date="2026-12-26",
    title="Guide: My Channels on its own tab, and On Now by region",
    items=(
        "The guide has four tabs: My Channels, Watchlist, On Now and Browse. It opens on the one you last used.",
        "On Now has a side list of regions with how many shows each has. Click one to go there; it collapses to a strip of codes.",
        "Edit in that side list picks which regions the guide lists, with a find box, Select all and Select none.",
        "Expand all and Collapse all, above On Now or by right-clicking a region.",
        "Groups that are not a place, like Sports or a network's name, are together under Other at the end.",
        "A country your sources write several ways, like SE and SWE, is one region.",
        "What you hide is hidden in Browse as well as On Now. Tick \"Show hidden\" to see all of it dimmed, and click the eye to bring it back.",
        "Channels you took off My Channels are behind its \"removed\" link, each with Bring back.",
        "Football and basketball are listed in On Now again. The guide was leaving them out by mistake: \"TBA\" is one of the words it hides, and it is inside \"football\".",
        "Settings has the words that hide a programme, such as Off Air, under Metadata & API Keys, EPG.",
    ),
    test_steps=(
        "Open the guide: four tabs. My Channels shows the timeline, Watchlist the cards. Close the guide and open it again: same tab.",
        "During a football game, open On Now and search for football: the game is listed without ticking Show hidden.",
        "On Now: click a region in the side list. The list goes to it and opens it if it was collapsed.",
        "Click Edit in the side list and untick a region: it leaves On Now. Tick it again: it is back.",
        "Collapse the side list: a strip of codes is left. Click a code: the list goes to that region.",
        "Click Collapse all, then right-click a region and choose Expand all: every region closes, then opens.",
        "Hide a show from its right-click menu, then find it in Browse: it is not listed. Tick Show hidden: it is there, dimmed.",
        "On Now with Show hidden ticked: click the eye on that show. It is listed normally again.",
        "My Channels: remove a channel, click \"1 removed\" and then Bring back: the channel returns.",
        "Settings, Metadata & API Keys, EPG: add a word to \"Hide titles containing\" and press OK. Shows with it leave On Now.",
    ),
)
