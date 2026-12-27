from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=252,
    version="1.17.0",
    date="2026-12-27",
    title="A wrong username or password says so",
    items=(
        "When every address that answers refuses the login, refreshing the account or the "
        "source now says to check the username and password. It used to show an error number, "
        "or say the server may be slow.",
        "A refresh that receives nothing stops there. It no longer goes on through the storing, "
        "sorting and tagging steps.",
        "A note appears under the password when it is the same as the username, in case one "
        "was pasted twice. You can still save it.",
    ),
    test_steps=(
        "Edit a source and type its username in the password box too: a note appears under it. "
        "Change one letter: the note goes.",
        "With a wrong password (don't save it), press Test Connection: the explanation says to check the "
        "username and password first.",
        "Put the right password back and refresh the account information: it loads.",
    ),
)
