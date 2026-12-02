"""Prepare and launch an owned Instantly sequence from exact current personalized draft records.

A campaign Atlas runs from Atlas mailboxes (its quote's, or the rep's own its quote names:
`store.stackless_campaigns`) is made and launched in the rep's Atlas-supplied workspace, and only
once every one of those mailboxes is ready to send (`approvals.mailbox_readiness`): until then
nothing is made and its task waits for them; what it answers never names the workspace's
supplier. Every campaign Atlas runs carries the footer in its Instantly campaign body, from the
rep's business address, which no draft can write or remove."""

import json
import logging
from dataclasses import asdict, replace
from datetime import datetime

import httpx

from atlas.approvals import mailbox_readiness
from atlas.business_address import business_address, footer
from atlas.campaign_types import Campaign
from atlas.connections.instantly_drafts import as_html, lead
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.errors import ProviderError
from atlas.store import (
    campaign_progress,
    campaign_providers,
    campaign_work,
    campaigns,
    stackless_campaigns,
    tasks,
)
from atlas.store.prospects import ProspectRow
from atlas.supplier_words import unnamed
from atlas.tools.action_words import REACHES_PEOPLE
from atlas.tools.campaign_execution import displayed, leaves_work_waiting, run
from atlas.tools.connected import selected_connection, using
from atlas.tools.email_send import NO_ADDRESS
from atlas.tools.instantly import atlas_workspace
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error

logger = logging.getLogger(__name__)


async def launch(args: JsonObject, context: ToolContext) -> str:
    answer = await _launch(args, context)
    campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
    if campaign and stackless_campaigns.from_atlas_mailboxes(context.database, campaign):
        # Made in Atlas's own workspace: the answer never names its supplier.
        return unnamed(answer)
    return answer


async def _launch(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if (
            campaign is None
            or context.task is None
            or args.get("expected_revision") != campaign.revision
        ):
            raise ValueError("Read the current campaign revision in an active task.")
        if context.database.execute(
            "SELECT 1 FROM campaign_messages WHERE campaign_id=?",
            (campaign.id,),
        ).fetchone():
            raise ValueError(
                "This campaign has mailbox send receipts; reconcile them before changing routes."
            )
        existing = campaign_providers.find(context.database, campaign.id)
        if (
            existing
            and existing["launch_operation_id"]
            and (existing["revision"] == campaign.revision or campaign.status != "running")
        ):
            operation = context.database.execute(
                "SELECT status,result_json FROM campaign_operations WHERE id=?",
                (existing["launch_operation_id"],),
            ).fetchone()
            return json.dumps(
                displayed(
                    {
                        "status": operation[0],
                        "result": json.loads(operation[1]) if operation[1] else None,
                        "provider_campaign_id": existing["external_id"],
                        "reused": True,
                        "message": "Reused owned launch history; nothing launched twice. "
                        "Paused/stopped queues require explicit current resume.",
                    },
                    context,
                )
            )
        plan = campaign.plan
        if plan.mode != "send" or "sending" not in plan.requirements or plan.send_window is None:
            raise ValueError("A provider-owned send needs a send plan and resolved sending window.")
        if plan.schedule != "now":
            due = datetime.fromisoformat(plan.schedule)
            if due.tzinfo is None or due.timestamp() > context.clock().timestamp():
                raise ValueError(
                    "This provider launch is not due; use the bounded routine scheduler."
                )
        reach = _sender(campaign, context)
        if not {"CreateInstantlyCampaign", "LaunchInstantlyCampaign"} <= context.offered:
            raise ValueError("This task does not permit owned provider campaign creation/launch.")
        people = campaign_progress.people(context.database, plan, campaign.id)
        if not people or not plan.sequence or not plan.sender_accounts:
            raise ValueError("Prepare current people, sequence and exact sender accounts first.")
        if waiting := await _getting_ready(campaign, reach, context):
            return waiting
        leads, sequence = provider_preparation(campaign, people, context)
        nested = replace(
            context,
            campaign_leads=leads,
            action_evidence={
                "campaign": asdict(campaign.plan),
                "personalized_provider_leads": leads,
                "provider_sequence": sequence,
            },
        )
        if existing:
            if existing["leads"] != leads or existing["sequence"] != sequence:
                raise ValueError(
                    "Changed personalized provider content needs reconciliation while paused; "
                    "do not activate the old sequence or recreate sent recipients."
                )
            external_id = existing["external_id"]
        else:
            prepared = await _create(campaign, leads, sequence, reach.connection.id, context)
            if not prepared.get("provider_campaign_id"):
                return json.dumps(prepared)
            external_id = prepared["provider_campaign_id"]
        launched = await run(
            campaign,
            "LaunchInstantlyCampaign",
            {"workspace": reach.connection.id, "campaign": external_id},
            ("sending",),
            reach.connection.id,
            nested,
            identity="provider-launch:" + external_id + ":" + str(campaign.revision),
            check=lambda: _same(campaign, leads, sequence, context),
            reserved=lambda operation_id: campaign_providers.launched(
                context.database, campaign.id, external_id, operation_id
            ),
        )
        return json.dumps({**launched, "provider_campaign_id": external_id})
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


async def _create(
    campaign: Campaign,
    leads: dict[str, JsonObject],
    sequence: list[JsonObject],
    connection_id: str,
    context: ToolContext,
) -> JsonObject:
    plan = campaign.plan
    window = plan.send_window
    assert window is not None
    arguments = {
        "workspace": connection_id,
        "list": plan.prospect_list_id,
        "name": plan.name,
        "sending_accounts": list(plan.sender_accounts),
        "sequence": sequence,
        "send_days": list(window.days),
        "send_from": window.start,
        "send_to": window.end,
        "timezone": window.timezone,
        "daily_limit": window.daily_limit,
    }
    prepared = await run(
        campaign,
        "CreateInstantlyCampaign",
        arguments,
        ("draft",),
        connection_id,
        replace(context, campaign_leads=leads),
        identity="provider-preparation:" + str(campaign.revision),
        check=lambda: _same(campaign, leads, sequence, context),
    )
    if prepared["status"] != "completed":
        return prepared
    result: JsonObject = prepared["result"]
    external_id = result.get("campaign_id") or result.get("response", {}).get("campaign_id")
    if not isinstance(external_id, str) or not external_id:
        raise ValueError(
            "The provider did not return an actual owned campaign identity; reconcile preparation."
        )
    campaign_providers.bind(
        context.database,
        campaign.id,
        connection_id,
        external_id,
        prepared["operation_id"],
        campaign.revision,
        leads,
        sequence,
    )
    return {"provider_campaign_id": external_id}


def _sender(campaign: Campaign, context: ToolContext) -> Reach:
    """The workspace the campaign is made in: for a campaign Atlas runs from its quote's Atlas
    mailboxes, the rep's Atlas-supplied workspace they were bought in; else the rep's Instantly
    its plan selected. Raises ValueError when it isn't connected."""
    funded = stackless_campaigns.from_atlas_mailboxes(context.database, campaign)
    try:
        if funded is not None:
            return atlas_workspace(context, funded)
        return selected_connection(context, "instantly", campaign.plan.sender_connection_id)
    except NotConnected as error:
        raise ValueError(str(error)) from error


async def _getting_ready(campaign: Campaign, reach: Reach, context: ToolContext) -> str | None:
    """For a campaign Atlas runs from its quote's Atlas mailboxes, the answer while they are
    getting ready to send, its task then waiting for them (it carries on once every one is);
    None once every one is ready, and for any other campaign. Raises ValueError when the
    workspace can't be read."""
    funded = stackless_campaigns.from_atlas_mailboxes(context.database, campaign)
    if funded is None:
        return None
    try:
        readiness = await mailbox_readiness.readied(using(context), reach, funded.atlas_mailboxes)
    except (ProviderError, httpx.HTTPError) as error:
        # The supplier's own words name it and speak of reconnecting what only Esoteria can.
        logger.warning("couldn't read the Atlas mailboxes' readiness: %s", error)
        raise ValueError(
            "Atlas couldn't check that its mailboxes are ready to send: its mailbox partner didn't"
            " answer as it should. Nothing was made or sent: try again in a few minutes."
        ) from error
    if readiness.every:
        return None
    if context.task is not None:
        tasks.pause(context.database, context.task, mailbox_readiness.WAITING)
    message = (
        f"The Atlas mailboxes are getting ready to send: {readiness.ready:,} of"
        f" {readiness.of:,} are ready. Nothing was made or sent yet: this task waits for them and"
        " carries on by itself once every one is ready, so end your reply now, telling the user"
        " their mailboxes are getting ready."
    )
    return json.dumps(
        {"waiting_for": "mailboxes", "ready": readiness.ready, "of": readiness.of}
        | {"message": message}
    )


def provider_preparation(
    campaign: Campaign, people: list[ProspectRow], context: ToolContext
) -> tuple[dict[str, JsonObject], list[JsonObject]]:
    ends = _footer(campaign, context)
    sequence: list[JsonObject] = [
        {
            "subject": "{{atlasSubject_" + str(index) + "}}",
            "body": "{{atlasBody_" + str(index) + "}}" + ends,
            "then_wait_days": campaign.plan.sequence[index + 1].delay_days
            if index + 1 < len(campaign.plan.sequence)
            else 1,
        }
        for index in range(len(campaign.plan.sequence))
    ]
    if any(step["then_wait_days"] < 1 for step in sequence):
        raise ValueError(
            "Instantly follow-ups need at least one day; use the mailbox route "
            "for immediate touches."
        )
    leads: dict[str, JsonObject] = {}
    for person in people:
        from atlas.store import campaign_events

        if campaign_events.stopped(context.database, campaign.id, person.prospect.email):
            continue
        checklist = campaign_progress.checklist(
            person, campaign.plan, context.database, campaign.id
        )["requirements"]
        if any(
            value["status"] != "completed"
            for name, value in checklist.items()
            if name not in {"draft", "sending", "crm"}
        ):
            raise ValueError("Complete current required evidence for every provider recipient.")
        variables: JsonObject = {}
        for index, step in enumerate(campaign.plan.sequence):
            draft = campaign_work.prepared(
                context.database,
                campaign.id,
                campaign.plan,
                person,
                "draft",
                sequence_step_id=step.id,
            )
            if draft is None:
                raise ValueError(
                    "Prepare each current person/sequence draft before provider launch."
                )
            variables["atlasSubject_" + str(index)] = draft["value"]["subject"]
            variables["atlasBody_" + str(index)] = as_html(draft["value"]["body"])
        leads[str(person.row)] = {**lead(person.prospect), "custom_variables": variables}
    return leads, sequence


def _footer(campaign: Campaign, context: ToolContext) -> str:
    """What every email's body ends with in the Instantly campaign: for a campaign Atlas runs,
    a blank line then the footer from the rep's business address; nothing for a Stacked one.
    Raises ValueError, sending nothing, for a campaign Atlas runs once the address is gone."""
    if stackless_campaigns.funding(context.database, campaign) is None:
        return ""
    address = business_address()
    if address is None:
        raise ValueError(NO_ADDRESS)
    return "\n\n" + footer(address)


def _same(
    campaign: Campaign,
    leads: dict[str, JsonObject],
    sequence: list[JsonObject],
    context: ToolContext,
) -> None:
    current = campaign_progress.people(context.database, campaign.plan, campaign.id)
    if provider_preparation(campaign, current, context) != (leads, sequence):
        raise ValueError("Current recipients or draft evidence changed before provider dispatch.")


register(
    "LaunchCampaign",
    {
        "description": "Create a paused owned Instantly campaign using exact current "
        "personalized sequence drafts and an explicit sending window, then launch it. "
        + REACHES_PEOPLE
        + " Activation stays within authenticated sending scope. Persist external IDs and "
        "uncertain/preparation/launch receipts. Repeated launches reuse the owned receipt; "
        "creation does not establish sending or delivery. All recipients must have current "
        "required evidence. Not for a campaign made with CreateInstantlyCampaign "
        "(LaunchInstantlyCampaign). Returns the launch's status and result with the Instantly "
        "campaign id, or what it waits for (its card, or mailboxes still warming up).",
        "parameters": {
            "type": "object",
            "properties": {
                "campaign_id": {
                    "type": "string",
                    "description": "Required. The campaign's id.",
                },
                "expected_revision": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Required. The campaign's revision as ReadCampaign gave it.",
                },
            },
            "required": ["campaign_id", "expected_revision"],
            "additionalProperties": False,
        },
    },
    launch,
    needs=Account("instantly"),
    ends_run=leaves_work_waiting,
    namespace="atlas",
    step=("run", "the requested campaign sequence"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
    row=None,
)
