from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=147,
    version="1.6.0",
    date="2026-12-01",
    title="Record every game of a team, a matchup or a league",
    items=(
        "Right-click a game in Sports: Record every <team> game, Record whenever these two "
        "meet, or Record every <league> game. Each matching game is set to record as soon as "
        "it's found, up to two days ahead, and shows RECORD ON.",
        "Recording rules are separate from alerts: a game can record without an alert, or "
        "alert without recording.",
        "Don't want one of them? Right-click it ▸ Don't record this game. That game stays "
        "off; the rest keep recording.",
        "Replays and less certain games are skipped. If two recordings need a source's only "
        "connection at once, the one set first wins and you get a notice.",
    ),
    test_steps=(
        "Sports: right-click a game later today ▸ Record every <its league> game: within 30 s "
        "it and the league's other games in the next two days show RECORD ON.",
        "Right-click one of them ▸ Don't record this game: its tag goes; it does not come back "
        "after a minute or a restart.",
        "Right-click again: the league item is ticked; untick it: games already set stay set, "
        "new ones are no longer added.",
        "The bell's alerts are unchanged: an alert rule and a record rule on the same team are "
        "independent.",
    ),
)
