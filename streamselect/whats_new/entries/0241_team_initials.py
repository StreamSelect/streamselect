from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=241,
    version="1.15.1",
    date="2026-12-26",
    title="Team names keep their initials",
    items=(
        "In Sports, team names show initials in capitals: Bodens HF, TPS, USC, NY Giants. They were shown as Bodens Hf, Tps, Usc.",
    ),
    test_steps=(
        "Open Sports and look at the Hockey Ettan, Liiga or college games: HF, HC, TPS and USC are in capitals, and St stays St.",
        "Set an alert for a team with initials in its name: the bell and the alert's name show the capitals, and the alert is still on after a restart.",
    ),
)
