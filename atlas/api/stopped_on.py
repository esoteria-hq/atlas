"""Engine-owned explanations for known failed approval actions."""

from atlas.store.connections import Connection

_FAILED = {
    "email.send": "This email didn't go, and nothing was sent.",
    "slack.send": "This Slack message didn't go, and nothing was posted.",
    "imessage.send": "This text didn't go, and nothing was sent.",
    "calendar.change": "This calendar change didn't go through, and nothing changed.",
}


def sentence(kind: str, status: str, account: Connection | None, heading: str | None) -> str | None:
    """Unknown outcomes never promise that nothing happened."""
    if status != "failed":
        return None
    if account is not None and account.state == "needs_reconnect":
        name = account.app_name
        if heading:
            phrase = heading[0].lower() + heading[1:]
            line = f"Atlas can't {phrase} until {name} is back."
            if len(line) <= 140:
                return line
        return f"Atlas can't send this until {name} is back."
    return _FAILED.get(kind, "This didn't go through, and nothing changed.")
