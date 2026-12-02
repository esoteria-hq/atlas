"""Which changes `RunInstantlyMethod` makes in Instantly, enforced here and never left to the
prompt: editing and pausing a campaign Atlas made (`store.made_campaigns`), and adding leads to
one that isn't sending, prepare approval cards; launching one, and adding leads to one that is
sending (or may be), go to the rep as an `instantly.send` card (`Sends`). Any change to a campaign
Atlas didn't make, and every other change, are refused. An edit keeps what makes a campaign Atlas's
(its name, its sending accounts the workspace's own, stop-on-reply as the rep set it, no status);
leads added always skip anyone already in the workspace, never include someone the rep left
out, and never spend Instantly's credits on verifying them."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from atlas import config
from atlas.approvals.launch_cards import waiting_launch
from atlas.connections.instantly_drafts import campaign_status, sending_accounts
from atlas.connections.instantly_leads import without_left_out
from atlas.connections.instantly_reads import NOT_SENDING, status_words
from atlas.connections.reach import Reach
from atlas.integrations.api_catalogue import Method
from atlas.store.made_campaigns import made_campaign
from atlas.tools.registry import JsonObject, ToolContext

# The changes that may prepare approval cards, and when, for search's results.
APPLY_WHEN = {
    "patchCampaign": "the campaign is one Atlas made and it isn't sending",
    "pauseCampaign": "the campaign is one Atlas made",
    "bulkAddLeads": "campaign_id is a campaign Atlas made and it isn't sending",
}
# Keys that would start a campaign sending, refused anywhere in an edit.
_STARTS = {"status", "activate", "active", "is_active"}


class Refused(Exception):
    """The change isn't one Atlas makes; the message tells the model why. Nothing was sent."""


@dataclass(frozen=True)
class Sends:
    """The change would start the campaign emailing people, so it waits for the rep's Launch:
    launching it (`body` None), or adding `body`'s leads, without those the rep left out (their
    emails, `left_out`), to it while it is sending."""

    campaign_id: str
    body: JsonObject | None
    left_out: list[str]


@dataclass(frozen=True)
class Change:
    """The change as it goes to Instantly, and the leads left out of it (their emails) because
    the rep left them out."""

    body: JsonObject | None
    left_out: list[str]


async def allowed(
    context: ToolContext,
    reach: Reach,
    method: Method,
    parameters: JsonObject,
    body: JsonObject,
) -> Change | Sends:
    """The permitted change `method` would prepare for the rep's yes, or a sending change for
    Launch. Raises Refused, ProviderError, httpx errors (reading the campaign or the sending
    accounts)."""
    if method.id == "createCampaign":
        drafting = "CreateInstantlyCampaign" in context.offered
        raise Refused(
            "Make a campaign with CreateInstantlyCampaign, which puts a prospect list into it."
            if drafting
            else (
                "Atlas makes campaigns from chat, with a prospect list. Ask the user to ask for it"
                " in chat."
            )
        )
    if method.id not in APPLY_WHEN and method.id != "activateCampaign":
        raise Refused(
            "Atlas changes Instantly only to edit, pause or launch a campaign it made, or add"
            f" leads to one: {method.id} would change something else. The user can do it in"
            " Instantly."
        )
    campaign_id = _campaign_id(method, parameters, body)
    if not made_campaign(context.database, reach.connection.id, campaign_id):
        raise Refused(
            f"{campaign_id} isn't a campaign Atlas made in {reach.connection.name}, and Atlas"
            " never changes a campaign it didn't make. The user can do it in Instantly."
        )
    if method.id == "activateCampaign":
        return Sends(campaign_id, None, [])
    if method.id == "pauseCampaign":
        return Change(None, [])
    # What a waiting launch card shows is what Launch launches, so it stays as shown.
    waiting = waiting_launch(context.database, reach.connection.id, campaign_id)
    if waiting is not None:
        raise Refused(
            f"A launch card for “{waiting.payload['campaign']}” is waiting for the user: dismiss"
            " it first, then change the campaign. Nothing was sent."
        )
    if method.id == "patchCampaign":
        _check_edit(method, body)
        await _not_sending(
            reach,
            campaign_id,
            "Atlas edits its campaigns only while they aren't sending. Pause it first.",
        )
        await _check_accounts(reach, body)
        return Change(body, [])
    leads, left_out = _leads(context, method, body)
    adding = body | {"leads": leads, "skip_if_in_workspace": True}
    _, status = await campaign_status(reach, campaign_id)
    if status not in NOT_SENDING:
        return Sends(campaign_id, adding, left_out)
    return Change(adding, left_out)


def _campaign_id(method: Method, parameters: JsonObject, body: JsonObject) -> str:
    if method.id != "bulkAddLeads":
        return str(parameters.get("id") or "")
    campaign_id = body.get("campaign_id")
    if not isinstance(campaign_id, str) or not campaign_id or "list_id" in body:
        raise Refused(
            "Atlas adds leads only to a campaign it made: give its campaign_id, and no list_id."
        )
    return campaign_id


def _takes_only(method: Method, body: JsonObject) -> None:
    """Raises Refused when `body` holds a field the method's body doesn't list."""
    unknown = sorted(set(body) - set(method.body or {}))
    if unknown:
        raise Refused(f"{method.id} doesn't take {', '.join(unknown)}.")


def _check_edit(method: Method, body: JsonObject) -> None:
    _takes_only(method, body)
    if _anywhere(body, lambda key, _: key in _STARTS):
        raise Refused(f"{method.id} can't start a campaign sending.")
    stop_on_reply = body.get("stop_on_reply")
    if stop_on_reply is not None and stop_on_reply != config.instantly().stop_on_reply:
        raise Refused(
            "Atlas's campaigns stop a person's follow-ups when they reply; that is the user's"
            " setting, not changed here."
        )
    name = body.get("name")
    if name is not None and not (isinstance(name, str) and name.startswith("Atlas: ")):
        raise Refused("Atlas's campaigns keep their name starting “Atlas: ”.")


def _anywhere(value: object, wanted: Callable[[str, object], bool]) -> bool:
    """Whether any key with its value anywhere in `value`, in objects and lists within, is
    `wanted`."""
    if isinstance(value, dict):
        given = cast(dict[str, Any], value)
        return any(wanted(k, v) or _anywhere(v, wanted) for k, v in given.items())
    if isinstance(value, list):
        return any(_anywhere(item, wanted) for item in cast(list[object], value))
    return False


async def _check_accounts(reach: Reach, body: JsonObject) -> None:
    given = body.get("email_list")
    if given is None:
        return
    emails = [str(e) for e in cast(list[object], given)] if isinstance(given, list) else []
    known = {account.email.casefold() for account in await sending_accounts(reach)}
    unknown = [email for email in emails if email.casefold() not in known]
    if unknown or not emails:
        what = ", ".join(unknown) or "An empty list"
        raise Refused(f"{what} isn't a sending account in {reach.connection.name}.")


async def _not_sending(reach: Reach, campaign_id: str, why: str) -> None:
    """Raises Refused, saying `why`, when the campaign is sending (or might be)."""
    name, status = await campaign_status(reach, campaign_id)
    if status not in NOT_SENDING:
        raise Refused(f"{name} is {status_words(status)}: {why}")


def _leads(
    context: ToolContext, method: Method, body: JsonObject
) -> tuple[list[JsonObject], list[str]]:
    """The leads to add, without anyone the rep left out, and those left out's emails."""
    _takes_only(method, body)
    # Any value Instantly might read as yes ("true", 1), wherever it is put.
    if _anywhere(body, lambda key, value: key == "verify_leads_on_import" and bool(value)):
        raise Refused(
            "Verifying emails on import spends Instantly credits, which needs the user's yes"
            " and isn't offered: leave verify_leads_on_import out."
        )
    if body.get("skip_if_in_workspace") is False:
        raise Refused(
            "Atlas always skips leads already in the workspace, so a buyer never hears from two"
            " campaigns: leave skip_if_in_workspace out."
        )
    given = body.get("leads")
    leads = [
        cast(JsonObject, lead)
        for lead in (cast(list[object], given) if isinstance(given, list) else [])
        if isinstance(lead, dict)
    ]
    if not leads:
        raise Refused(f"{method.id} needs leads: each an object with its email.")
    keeping, dropped = without_left_out(context.database, leads)
    if not keeping:
        raise Refused("Every lead given is someone the user left out, so nothing was added.")
    return keeping, dropped
