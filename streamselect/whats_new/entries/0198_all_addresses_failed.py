from streamselect.whats_new import WhatsNewEntry

ENTRY = WhatsNewEntry(
    id=198,
    version="1.10.0",
    date="2026-12-24",
    title="Clearer message when every address of a source fails",
    items=(
        "When a guide download or an account info refresh fails on every address "
        "a source has, the message now says how many addresses were tried and why "
        "they failed, for example: \"All 20 addresses failed: 19 couldn't be looked "
        "up (DNS, check your connection), 1 refused (HTTP 403)\". Before, it showed "
        "only the last address's error, which looked as if only one address had "
        "been tried.",
        "A source's addresses are no longer marked unreliable when the guide "
        "server refuses you (for example, a 403). Every address returns the same "
        "refusal, so it says nothing about any one of them.",
    ),
    test_steps=(
        "Turn off your network (or block DNS), open Sources, pick a source with "
        "several addresses and press Refresh Account Info: the red line under the "
        "button starts \"All N addresses failed\" and says they couldn't be looked up.",
        "With the network still off, press Refresh Guide: the guide line shows the "
        "same kind of summary, not a single \"name resolution\" error.",
        "Turn the network back on and press both buttons again: account info "
        "updates and the guide error clears.",
    ),
)
