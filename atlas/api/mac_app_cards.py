"""What the user's answer on a card asking to use an app on their computer does
(`tools.mac_app_permission` raises it): Allow lets the request use the app, and
Always allow (a click only) keeps it allowed until the user removes it in Settings
(`store.mac_app_grants`), each having the run make its call again, which Auto Review still
checks; Don't allow is the call's refusal."""

import sqlite3

from atlas.store import mac_app_grants
from atlas.store.approvals import Card, JsonObject, find_card
from atlas.store.mac_app_grants import MAC_APP_CARD
from atlas.tools import screen_lease
from atlas.tools.mac_app_permission import NOT_ALLOWED

_ALLOWED = (
    "The user allowed Atlas to use {app} on their computer {how}. Nothing has run yet: make the "
    "exact same {tool} call again now, with the same arguments. Auto Review still checks each "
    "change."
)


def allowed(database: sqlite3.Connection, card: Card) -> JsonObject | None:
    """What the run hears once the user allowed `card`, and whether it was Always allow; None for
    a card of another kind."""
    if card.kind != MAC_APP_CARD:
        return None
    always = mac_app_grants.granted_by(database, card.id)
    if not always:
        choice = find_card(database, card.id)
        if choice and (choice.outcome or {}).get("always") is True:
            return {"said": NOT_ALLOWED.format(app=card.payload["app"]), "always": True}
    how = "from now on" if always else "for the rest of this request"
    said = _ALLOWED.format(app=card.payload["app"], how=how, tool=card.payload["tool"])
    return {"said": said, "always": always}


def always_allow(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """Always allow on `card`: its app is used without asking until the user removes it."""
    mac_app_grants.always_allow(
        database, str(card.payload["bundle_id"]), str(card.payload["app"]), card.id, now=now
    )


def always_allowed(card: Card) -> bool:
    """Whether the user pressed Always allow on `card`, as it went (a later removal in Settings
    doesn't change what they pressed)."""
    return card.status == "sent" and bool((card.outcome or {}).get("always"))


def not_allowed(database: sqlite3.Connection, card_id: str) -> str | None:
    """What the run hears of the user's Don't allow on `card_id`; None for a card of another
    kind."""
    if screen_refusal := screen_lease.not_allowed(database, card_id):
        return screen_refusal
    card = find_card(database, card_id)
    if card is None or card.kind != MAC_APP_CARD:
        return None
    return NOT_ALLOWED.format(app=card.payload["app"])
