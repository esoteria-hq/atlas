"""Launch cards for an app of the apps table (`app.launch`): starting a campaign or sequence there,
or adding people to one that is sending."""

import logging
import sqlite3
from email.utils import parseaddr
from typing import Any, cast

import httpx

from atlas.approvals import sales_exclusions
from atlas.approvals.app_answers import kept, saved_words
from atlas.approvals.launch_cards import Sent
from atlas.apps import app_named
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store import campaign_bounces
from atlas.store.approvals import Card, JsonObject
from atlas.store.left_out import left_out_people
from atlas.store.rolodex_rules import is_address

logger = logging.getLogger(__name__)

UNKNOWN_LAUNCH = (
    "Atlas can't tell whether it started sending: check the campaign or sequence in the app before"
    " asking again."
)


async def run(card: Card, reach: Reach, database: sqlite3.Connection) -> Sent:
    """Run the card's launch once. Never raises for the app's failures."""
    payload = card.payload
    if problem := exclusion_problem(payload, database):
        return Sent("failed", problem=problem)
    named, action = str(payload["app"]), str(payload["action"])
    app = app_named(str(payload["app_id"]))
    if app is None:
        return Sent("failed", problem=f"Atlas no longer reaches {named}, so nothing was sent.")
    try:
        answer = await reach.apps().run(reach, action, dict(payload["arguments"]))
    except ProviderError as error:
        if may_have_done(error):
            logger.warning("%s failed on its side during an app.launch card", app.name)
            return _cut_off(payload)
        return Sent("failed", problem=f"{error} Nothing was sent.")
    except httpx.HTTPError as error:
        logger.warning("an app.launch card was cut off: %s", type(error).__name__)
        return _cut_off(payload)
    shown, saved_as = kept(card, reach, database, f"{app.name} {action}", answer)
    said = f"Ran {action} in {app.name}.{saved_words(saved_as)}"
    return Sent("sent", {"said": said, "answer": shown})


def exclusion_problem(payload: JsonObject, database: sqlite3.Connection) -> str | None:
    """Why the launch can't go, in the user's words, when it might reach someone left out or
    bounced; None when it can."""
    if not left_out_people(database) and not campaign_bounces.any_bounced(database):
        return None
    app = app_named(str(payload["app_id"]))
    launch = (
        next((item for item in app.launches if item.action == payload["action"]), None)
        if app
        else None
    )
    if launch is None or not launch.people:
        return _UNSEEN
    arguments = payload["arguments"]
    addresses: list[str] = []
    for field in launch.people:
        value = arguments.get(field)
        if value is None:
            continue
        items = cast(list[Any], value) if isinstance(value, list) else str(value).split(",")
        for item in items:
            if isinstance(item, dict):
                item = cast(dict[str, Any], item).get("email")
            if not isinstance(item, str) or not is_address(address := parseaddr(item)[1]):
                return _UNKNOWN_PEOPLE
            addresses.append(address)
    if not addresses:
        return _UNSEEN
    return sales_exclusions.addresses_problem(database, addresses)


_UNSEEN = (
    "Atlas can't see who this would send to, so it can't keep out the people you've left out or"
    " whose email bounced. Start it in the app yourself, or have Atlas add the people by email."
)
_UNKNOWN_PEOPLE = (
    "Atlas can't tell who some of these people are by email, so it can't keep out the people"
    " you've left out or whose email bounced."
)


def _cut_off(payload: JsonObject) -> Sent:
    """A launch cut off, or failed on the app's side: the app may have started sending."""
    app, action, called = payload["app"], payload["action"], payload["called"]
    return Sent(
        "unknown",
        problem=f"Atlas can't tell whether {app} ran {action}: check the {called} in {app} before"
        " asking again.",
    )
