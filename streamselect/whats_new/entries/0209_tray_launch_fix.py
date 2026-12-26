from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=209,
    version="1.10.2",
    date="2026-12-25",
    title="The app opens again when you have Watch Alerts and the tray icon on",
    items=(
        "The newest test build crashed at launch for anyone with a Watch Alert and the tray icon "
        "turned on. It opens normally again.",
        "The tray menu and its tooltip now say how far ahead you set it to look, instead of "
        "always saying 12 hours.",
    ),
    test_steps=(
        "With at least one Watch Alert and the tray icon on, start the app: the window opens.",
        "Settings ▸ System Tray ▸ Timings and limits: set The menu looks ahead to 24 and click "
        "OK; with an alert coming up, the tray icon's tooltip says next 24 hours.",
    ),
)
