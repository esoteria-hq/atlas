"""Prepare current campaign messages for Send review and reconcile retained mailbox receipts.

A campaign Atlas runs requires the user's business address, whose footer its email's draft card
(DraftExternalMessage) adds.
"""

import json
from datetime import datetime

from atlas.business_address import business_address
from atlas.campaign_types import Campaign
from atlas.connections import campaign_threads
from atlas.store import (
    campaign_events,
    campaign_messages,
    campaign_progress,
    campaign_work,
    campaigns,
    stackless_campaigns,
)
from atlas.store.campaign_timing import ready as timing_ready
from atlas.store.prospects import ProspectRow
from atlas.store.rolodex_rules import is_address
from atlas.tool_names import DRAFT_EXTERNAL_MESSAGE, PLATFORM, current_names
from atlas.tools.action_words import REACHES_PEOPLE
from atlas.tools.campaign_execution import displayed, leaves_work_waiting, run
from atlas.tools.connected import selected_connection, using
from atlas.tools.email_send import NO_ADDRESS
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error


async def send(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if campaign is None or context.task is None:
            raise ValueError("Choose an existing campaign in an active task.")
        if (
            type(args.get("expected_revision")) is not int
            or args["expected_revision"] != campaign.revision
        ):
            raise ValueError("Campaign revision changed; read the current plan.")
        if context.database.execute(
            "SELECT 1 FROM campaign_providers WHERE campaign_id=?",
            (campaign.id,),
        ).fetchone():
            raise ValueError(
                "This campaign has provider-owned sends; do not switch routes and replay touches."
            )
        row = next(
            (
                row
                for row in campaign_progress.people(context.database, campaign.plan, campaign.id)
                if f"{campaign.plan.prospect_list_id}:{row.row}" == args.get("person_id")
            ),
            None,
        )
        step_id = str(args.get("sequence_step_id", ""))
        if row is None or not is_address(row.prospect.email):
            raise ValueError("Choose a current, unexcluded person with a resolved email.")
        if previous := campaign_messages.receipt(
            context.database, campaign.id, row.prospect.email, step_id
        ):
            await _record_sent(campaign, previous, row.prospect.email, context)
            return json.dumps(
                displayed(
                    {
                        **previous,
                        "message": "This recipient/sequence step already has a "
                        "receipt; nothing resent.",
                    },
                    context,
                )
            )

        return await _deliver(campaign, row, step_id, args, context)
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


async def _deliver(
    campaign: Campaign, row: ProspectRow, step_id: str, args: JsonObject, context: ToolContext
) -> str:
    def check() -> None:
        _ready(campaign, row, step_id, context)

    # A reply since the last check stops the follow-up; reading before the slot is taken lets
    # a mailbox that can't be read now be tried again later.
    try:
        await campaign_threads.replied(
            context.database, using(context), campaign.id, row.prospect.email
        )
    except campaign_threads.Unchecked as error:
        raise ValueError(str(error) + " Nothing was sent; try again shortly.") from error
    check()
    prepared = campaign_work.prepared(
        context.database, campaign.id, campaign.plan, row, "draft", sequence_step_id=step_id
    )
    assert prepared is not None
    reach = selected_connection(context, "mail", campaign.plan.sender_connection_id)
    if reach.account.casefold() not in {
        value.casefold() for value in campaign.plan.sender_accounts
    }:
        raise ValueError("The connected sender does not match the plan's selected mailbox.")
    arguments: JsonObject = {
        PLATFORM: "email",
        "account": reach.account,
        "to": [row.prospect.email],
        "subject": prepared["value"]["subject"],
        "body": prepared["value"]["body"],
    }

    position = next(
        index for index, step in enumerate(campaign.plan.sequence) if step.id == step_id
    )
    if position:
        previous = _previous(campaign, row, position, context)
        arguments["thread_id"] = previous["thread_id"]

    def reserve(operation_id: str) -> None:
        campaign_messages.reserve(
            context.database,
            campaign.id,
            row.prospect.email,
            step_id,
            str(args["person_id"]),
            operation_id,
            reach.connection.id,
            now=context.clock().timestamp(),
        )

    result = await run(
        campaign,
        DRAFT_EXTERNAL_MESSAGE,
        arguments,
        ("sending",),
        reach.connection.id,
        context,
        identity="send:" + row.prospect.email.casefold() + ":" + step_id,
        check=check,
        reserved=reserve,
    )
    await _record_sent(campaign, result, row.prospect.email, context)
    return json.dumps(result)


async def _record_sent(
    campaign: Campaign, receipt: JsonObject, email: str, context: ToolContext
) -> None:
    if (
        receipt.get("status") == "completed"
        and campaign.plan.crm_sync
        and campaign.plan.crm_connection_id
    ):
        from atlas.tools.campaign_check import confirm_sent

        receipt["crm_sync"] = await confirm_sent(
            campaign.id, receipt, email, campaign.plan.sender_connection_id, context
        )


def _ready(campaign: Campaign, row: ProspectRow, step_id: str, context: ToolContext) -> None:
    plan = campaign.plan
    if (
        plan.mode != "send"
        or "sending" not in plan.requirements
        or DRAFT_EXTERNAL_MESSAGE not in current_names(context.offered)
    ):
        raise ValueError("This plan/task does not cover sending.")
    # A campaign Atlas runs never sends without its footer: nothing is reserved until it can.
    if business_address() is None and stackless_campaigns.funding(context.database, campaign):
        raise ValueError(NO_ADDRESS)
    current = next(
        (
            person
            for person in campaign_progress.people(context.database, plan, campaign.id)
            if person.row == row.row
        ),
        None,
    )
    if current != row:
        raise ValueError("This recipient changed or was excluded before sending.")
    if campaign_events.stopped(context.database, campaign.id, row.prospect.email):
        raise ValueError("This person replied or was suppressed; stop their owned follow-ups.")
    step = next((step for step in plan.sequence if step.id == step_id), None)
    if step is None:
        raise ValueError("Choose a sequence step from the current plan.")
    position = plan.sequence.index(step)
    if position:
        previous = _previous(campaign, row, position, context)
        if float(previous["occurred_at"]) + step.delay_days * 86400 > context.clock().timestamp():
            raise ValueError("This follow-up is not due; use the bounded routine scheduler.")
    elif step.delay_days:
        raise ValueError(
            "Resolve the first touch time in the campaign schedule, not a follow-up delay."
        )
    claimed = context.database.execute(
        "SELECT count(DISTINCT email),max(email=?) FROM campaign_messages WHERE campaign_id=?",
        (row.prospect.email.casefold(), campaign.id),
    ).fetchone()
    if claimed[0] >= plan.desired_count and not claimed[1]:
        raise ValueError(
            "The requested campaign count is already reserved; reconcile existing work."
        )
    if plan.schedule != "now":
        try:
            due = datetime.fromisoformat(plan.schedule)
        except ValueError as error:
            raise ValueError(
                "Resolve sending time as now or an ISO timestamp with timezone."
            ) from error
        if due.tzinfo is None or due.timestamp() > context.clock().timestamp():
            raise ValueError("This send is not due; use the existing bounded routine scheduler.")
    timing_ready(context.database, campaign, row.prospect.email, step_id, context.clock())
    checklist = campaign_progress.checklist(row, plan, context.database, campaign.id)[
        "requirements"
    ]
    if any(
        item["status"] != "completed"
        for name, item in checklist.items()
        if name not in {"draft", "sending", "crm"}
    ):
        raise ValueError("Complete current required preparation before sending.")
    assessed = campaign_work.prepared(context.database, campaign.id, plan, row, "qualification")
    if assessed and assessed["value"].get("qualifies") is not True:
        raise ValueError("This person did not qualify; leave them out of sending.")
    draft = campaign_work.prepared(
        context.database, campaign.id, plan, row, "draft", sequence_step_id=step_id
    )
    if not draft or draft["value"].get("sequence_step_id") != step_id:
        raise ValueError("Prepare the current personalized draft for this sequence step.")


def _previous(
    campaign: Campaign, row: ProspectRow, position: int, context: ToolContext
) -> JsonObject:
    step = campaign.plan.sequence[position - 1]
    previous = campaign_events.sent_step(context.database, campaign.id, row.prospect.email, step.id)
    if previous is None:
        raise ValueError("A follow-up needs a confirmed earlier send; check campaign events first.")
    if previous["connection_id"] != campaign.plan.sender_connection_id:
        raise ValueError(
            "This owned conversation belongs to another mailbox; resolve the sender change."
        )
    return previous


register(
    "SendCampaignMessage",
    {
        "description": "Send one current campaign message through its selected connected "
        "mailbox. "
        + REACHES_PEOPLE
        + " Actual authenticated sending scope is checked by the existing dispatcher. "
        "Recipient/sequence slots are durable across chats and wording changes. Unknown and "
        "pending receipts cannot replay. Provider acceptance never establishes delivery. Future "
        "timing uses the goal's routine. Not for an email outside a campaign (DraftExternalMessage "
        "instead). Returns the send's operation id and status (waiting on its card, completed, "
        "failed or uncertain) with the mailbox's result, or the earlier receipt when that step "
        "was already sent.",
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
                "person_id": {
                    "type": "string",
                    "description": "Required. The person it goes to, from ReadCampaign.",
                },
                "sequence_step_id": {
                    "type": "string",
                    "description": "Required. The sequence step whose draft it sends.",
                },
            },
            "required": ["campaign_id", "expected_revision", "person_id", "sequence_step_id"],
            "additionalProperties": False,
        },
    },
    send,
    needs=Account("mail"),
    ends_run=leaves_work_waiting,
    namespace="atlas",
    step=("run", "prepared campaign outreach"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
    row=None,
)
