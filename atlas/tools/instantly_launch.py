"""`LaunchInstantlyCampaign`, chat and a routine's run: proposes an `instantly.send` card starting a
campaign Atlas made sending (its emails, how many people, the sending accounts and the schedule,
read from Instantly now) and returns at once (docs/adr/2026-10-09-proposing-never-blocks-a-run.md).
A campaign Atlas didn't make is refused before any card; one already sending, or in a state Atlas
doesn't launch, is answered in words. `RunInstantlyMethod` proposes the same card for
`activateCampaign`, and the `add_people` one for leads added to an Atlas campaign that is sending,
through here."""

import json

import httpx

from atlas.approvals import approvals, launch_cards
from atlas.connections import instantly_leads, instantly_reads
from atlas.connections.instantly_reads import ACTIVE, NOT_SENDING
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import Card, JsonObject
from atlas.store.made_campaigns import made_campaign
from atlas.tools.action_words import REACHES_PEOPLE
from atlas.tools.arguments import text
from atlas.tools.campaign_provider_validation import validate
from atlas.tools.instantly import (
    CHOSEN_WORKSPACE,
    NOT_ANSWERING,
    WORKSPACE,
    Unclear,
    campaign_named,
    chosen_workspace,
)
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import Account, Effects, Step, ToolContext, register, tool_error
from atlas.tools.wording import counted


class NotAtlas(Exception):
    """The campaign isn't one Atlas made in this workspace; nothing was proposed."""


async def instantly_launch(args: JsonObject, context: ToolContext) -> str:
    named = text(args, "campaign")
    if named is None:
        return tool_error("Say which campaign: its name or id.")
    try:
        reach = await chosen_workspace(args, context)
        campaign_id = await campaign_named(reach, named)
        if not made_campaign(context.database, reach.connection.id, campaign_id):
            raise NotAtlas(
                f"“{named}” isn't a campaign Atlas made in {reach.connection.name}, and Atlas"
                " never launches a campaign it didn't make. The user can launch it in Instantly."
            )
        return await propose_launch(context, reach, campaign_id)
    except (NotConnected, Unclear, NotAtlas, ProviderError) as error:
        return tool_error(str(error))
    except httpx.HTTPError:
        return tool_error(NOT_ANSWERING)


async def propose_launch(context: ToolContext, reach: Reach, campaign_id: str) -> str:
    """The tool's answer for launching the campaign Atlas made: a card proposed, or why not in
    words. Raises ProviderError, httpx errors."""
    found = await instantly_reads.campaign(reach, campaign_id)
    if context.campaign_leads is not None:
        try:
            validate(found, await instantly_leads.campaign_leads(reach, campaign_id), context)
        except ValueError as error:
            return tool_error(str(error))
    summary, where = found.summary, reach.connection.name
    name, people = summary.name, summary.numbers.leads
    if summary.status_code == ACTIVE:
        return _answer(
            {"campaign_id": campaign_id},
            f"“{name}” is already sending in {where}: there's nothing to launch.",
        )
    if summary.status_code not in NOT_SENDING:
        return _answer(
            {"campaign_id": campaign_id},
            f"“{name}” is {summary.status} in {where}, so Atlas won't launch it. The user can look"
            " at it in Instantly.",
        )
    if not people:
        return _answer(
            {"campaign_id": campaign_id},
            f"“{name}” has nobody in it yet, so launching it would send nothing. Add people first.",
        )
    payload = await launch_cards.launching(reach, context.database, campaign_id, found)
    card = _propose(context, reach, payload)
    emails = counted(len(payload["emails"]), "email")
    message = (
        f"Proposed: launching “{name}” in {where} ({counted(people, 'person', 'people')},"
        f" {emails} in its sequence) is waiting for the user's approval in Atlas. Nothing has been"
        " sent."
    )
    result: JsonObject = {"approval_id": card.id, "campaign_id": campaign_id}
    if left_out := payload["left_out"]:
        result["left_out"] = left_out
        message += (
            f" It has {counted(len(left_out), 'lead')} in it the user left out:"
            f" {', '.join(left_out)}. Its yes sends nothing until they're removed from the"
            " campaign in Instantly (Atlas can't remove leads). Tell the user."
        )
    return proposes(ProposedCard(card.id), _answer(result, message))


async def propose_adding(
    context: ToolContext, reach: Reach, campaign_id: str, body: JsonObject, left_out: list[str]
) -> str:
    """The tool's answer for adding `body`'s leads to an Atlas campaign that is sending: a card
    proposed. Raises ProviderError, httpx errors."""
    found = await instantly_reads.campaign(reach, campaign_id)
    payload = launch_cards.adding(reach, campaign_id, found, body, left_out)
    card = _propose(context, reach, payload)
    people = counted(int(payload["people"]), "person", "people")
    message = (
        f"Proposed: adding {people} to “{payload['campaign']}”, which is {payload['status']} in"
        f" {reach.connection.name}, is waiting for the user's approval in Atlas: they'd get its"
        " emails at once. Nothing has been sent."
    )
    result: JsonObject = {"approval_id": card.id, "campaign_id": campaign_id}
    if left_out:
        result["left_out"] = left_out
        message += (
            f" Left out {counted(len(left_out), 'lead')} the user left out: {', '.join(left_out)}."
        )
    return proposes(ProposedCard(card.id), _answer(result, message))


def _propose(context: ToolContext, reach: Reach, payload: JsonObject) -> Card:
    return approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=reach,
        kind="instantly.send",
        payload=payload,
        summary=launch_cards.summary(payload),
        now=context.clock().timestamp(),
        account=reach.connection.name,
    )


def _answer(result: JsonObject, message: str) -> str:
    return json.dumps({**result, "message": message}, ensure_ascii=False)


_SCHEMA: JsonObject = {
    "description": (
        "Launch the requested Atlas-owned campaign in the selected Instantly workspace. Load "
        "using-instantly. "
        + REACHES_PEOPLE
        + " Current recipients, exclusions, sender, sequence, schedule and ownership are checked "
        "before review and again at dispatch. Activation is not confirmed delivery; reconcile "
        "uncertainty before retry. Returns the Launch card's approval_id and any leads the user"
        " left out, or why there is nothing to launch. Not for a campaign Atlas didn't make,"
        " which the user launches in Instantly."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "campaign": {"type": "string", "description": "The campaign's name, or its id."},
            "workspace": WORKSPACE,
        },
        "required": ["campaign"],
    },
}

register(
    "LaunchInstantlyCampaign",
    _SCHEMA,
    instantly_launch,
    needs=Account("instantly"),
    namespace="instantly",
    step=Step(
        ("prepare", "a campaign launch for your approval"),
        atlas_mailboxes=("start", "the campaign from your Atlas mailboxes"),
    ),
    effects=Effects(makes_card=True, acts=True),
    row=("Launch campaigns", "sends"),
    target=CHOSEN_WORKSPACE,
)
