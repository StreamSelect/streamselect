from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=264,
    version="1.19.0",
    date="2026-12-29",
    title="Correct a wrong audio language",
    items=(
        "Some files say their audio is English when it is really French. Right-click a movie, channel or episode, or "
        "its Audio line in the details panel, and choose \u201cWrong audio language?\u201d to say what it really is.",
        "The app then uses your answer for that copy's button, the language filter, your exclusions and the "
        "player's audio track menu. The Audio line says you corrected it and what the file claims.",
        "For a series you can correct one episode or every episode from that source. You can go back to the "
        "file's own languages at any time.",
    ),
    test_steps=(
        "Play a movie whose audio is labelled wrong, then right-click its Audio line in the details panel and "
        "choose \u201cWrong audio language?\u201d: the language in its name is already chosen.",
        "Save: the Audio line shows the language, \u201ccorrected by you\u201d and what the file says, and its button "
        "under Available in no longer says English audio.",
        "Play it again and open the playback menu at the top of the window: Audio track shows the corrected language.",
        "Open the window again and press Use the file's languages: everything is as it was before.",
        "In a series, right-click an episode you have played, correct it with \u201cEvery episode\u201d ticked, and look at "
        "another episode you have played: it is corrected too.",
    ),
)
