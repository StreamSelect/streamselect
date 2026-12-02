from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=162,
    version="1.7.0",
    date="2026-12-02",
    title="Titles have a first and last year; decades go back as far as your library",
    items=(
        "A series that ran for years now counts in every one of them: House (2004–2012) is in the "
        "2000s and the 2010s, on Discover's shelves and in the Decade filters. Lists show "
        "\"2004–2012\", and a show still on the air shows \"2016–\".",
        "When you open a series, the air dates of its episodes set its first and last year. If one "
        "copy of a title knows its range, every copy gets it (all copies of Friends: 1994–2004).",
        "Discover's decades and the recipe Decade tile go back as far as your library does, 1920s "
        "silent films included. There is no minimum: one title is enough for its decade.",
        "Recipes offer this decade's years one by one after the decades (2020, 2021 … 2026).",
        "Settings ▸ Recipes: which single years recipes show (this decade, the last few years, or "
        "none); whether a series' years come from its episode dates, the years in its name, or "
        "whichever covers more; and whether a series with an episode this year is still running "
        "or ended with it.",
        "Numbers in titles are not years: \"2036 Origin Unknown\" and \"LX 2048\" no longer "
        "appear under the 2030s or 2040s, and live channels carry no year at all.",
        "The first launch after updating spends about a minute on this in the background.",
    ),
    test_steps=(
        "Launch once and let \"Settling each title's year\" finish.",
        "Search \"House (2004\": the row and the details panel read 2004–2012. Discover ▸ Decades: "
        "it is on both the 2000s and 2010s shelves.",
        "Open a series that is still airing (e.g. South Park): after its seasons load, its row "
        "reads 1997–.",
        "Discover ▸ Decades: shelves go back to the 1920s or earlier if your library has such titles.",
        "Recipes ▸ the Decade tile: decades, then 2020 … 2026. Click 2024: the recipe adds 2024.",
        "Settings ▸ Recipes ▸ Single years: The last few years, How many: 2, OK. Reopen Recipes: "
        "only the last two years appear after the decades.",
        "Recipes ▸ the Decade tile: no 2030s, 2040s or later decades appear.",
    ),
)
