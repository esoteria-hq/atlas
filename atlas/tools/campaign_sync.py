"""Correct only a bound paused provider queue; never recreate leads or replay their sent steps."""

import json
from dataclasses import replace
from datetime import datetime

import httpx
from pydantic import BaseModel, ConfigDict, Field

from atlas.authority import AuthorityChanged
from atlas.campaign_types import Campaign
from atlas.connections import campaign_updates, instantly_leads, instantly_reads
from atlas.connections.instantly_drafts import as_html
from atlas.connections.reach import Reach, reach_bound
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store import campaign_operations, campaign_progress, campaign_providers, campaigns, tasks
from atlas.tools.campaign_execution import displayed, leaves_work_waiting
from atlas.tools.campaign_launch import provider_preparation
from atlas.tools.campaign_provider_validation import compare
from atlas.tools.campaign_skills import unchanged
from atlas.tools.connected import using
from atlas.tools.registry import (
    Account,
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


async def sync(args: JsonObject, context: ToolContext) -> str:
    try:
        campaign = campaigns.find(context.database, str(args.get("campaign_id", "")))
        if (
            campaign is None
            or context.run_state.task is None
            or args.get("expected_revision") != campaign.revision
        ):
            raise ValueError("Read the current campaign revision in an active correction task.")
        if campaign.status != "paused":
            raise ValueError("Pause the owned campaign before correcting provider content.")
        unchanged(campaign, context)
        found = campaign_providers.find(context.database, campaign.id)
        if found is None or found["connection_id"] != campaign.plan.sender_connection_id:
            raise ValueError(
                "Use the existing bound provider account; route changes cannot replay sends."
            )
        reach = reach_bound(using(context), found["connection_id"])
        if reach is None:
            raise ValueError(
                "The bound provider workspace is unavailable; do not substitute another."
            )
        observed = await instantly_reads.campaign(reach, found["external_id"])
        if observed.summary.status_code not in instantly_reads.NOT_SENDING:
            raise ValueError(
                "The provider is still sending or unknown; confirm pause before correcting it."
            )
        previous = campaigns.find(context.database, campaign.id, revision=found["revision"])
        if previous is None or [step.id for step in previous.plan.sequence] != [
            step.id for step in campaign.plan.sequence
        ]:
            raise ValueError(
                "Do not reorder/reset an accepted sequence; keep its existing step identities."
            )
        leads, sequence = provider_preparation(
            campaign,
            campaign_progress.people(context.database, campaign.plan, campaign.id),
            context,
        )
        actual = await instantly_leads.campaign_leads(reach, found["external_id"])
        commands = _commands(
            found,
            actual,
            leads,
            sequence,
            campaign,
            context.clock(),
            campaign_providers.historical_recipients(context.database, campaign.id),
        )
        nested = replace(context, action=replace(context.action, campaign_leads=leads))
        results: list[JsonObject] = []
        for method, item_id, body in commands:
            result = await _perform(campaign, reach, method, item_id, body, nested)
            results.append(result)
            if result.get("status") != "completed":
                return json.dumps({**result, "operations": results})
        current = await instantly_reads.campaign(reach, found["external_id"])
        remaining = await instantly_leads.campaign_leads(reach, found["external_id"])
        compare(current, remaining, campaign.plan, sequence, leads, context.clock())
        campaigns.require_owner(
            context.database,
            context.run_state.task,
            context.run_state.instruction_revision,
            context.clock().timestamp(),
        )
        campaign_providers.prepared(
            context.database, campaign.id, found, leads, sequence, campaign.revision
        )
        return json.dumps(
            {
                "status": "completed",
                "operations": results,
                "message": "Corrected paused owned queue and verified it. Resume requires "
                "current sending scope.",
            }
        )
    except (ValueError, TypeError, ProviderError, httpx.HTTPError) as error:
        return tool_error(str(error))


def _commands(
    found: JsonObject,
    actual: list[JsonObject],
    leads: dict[str, JsonObject],
    sequence: list[JsonObject],
    campaign: Campaign,
    now: datetime,
    owned: set[str],
) -> list[tuple[str, str, JsonObject]]:
    expected = {str(lead["email"]).casefold(): lead for lead in leads.values()}
    known = {str(lead.get("email", "")).casefold(): lead for lead in actual}
    if set(known) - owned or any(
        lead.get("campaign") != found["external_id"] or not lead.get("id") for lead in actual
    ):
        raise ValueError(
            "Provider roster contains unowned identities; reconcile before any correction."
        )
    changes: list[tuple[str, str, JsonObject]] = []
    for email, lead in known.items():
        if email not in expected:
            changes.append(("deleteLead", str(lead["id"]), {}))
        else:
            changes.append(
                (
                    "patchLead",
                    str(lead["id"]),
                    {"custom_variables": expected[email]["custom_variables"]},
                )
            )
    adding = [lead for email, lead in expected.items() if email not in known and email not in owned]
    if set(expected) & owned - set(known):
        raise ValueError(
            "A previously owned lead disappeared; never recreate it and reset progress."
        )
    for start in range(0, len(adding), 1000):
        changes.append(
            (
                "bulkAddLeads",
                found["external_id"],
                {
                    "campaign_id": found["external_id"],
                    "leads": adding[start : start + 1000],
                    "skip_if_in_workspace": True,
                },
            )
        )
    body = _settings(campaign, sequence, now)
    changes.append(("patchCampaign", found["external_id"], body))
    return changes


def _settings(campaign: Campaign, sequence: list[JsonObject], now: datetime) -> JsonObject:
    window = campaign.plan.send_window
    if window is None:
        raise ValueError("Resolve the saved sending window.")
    from zoneinfo import ZoneInfo

    from atlas.connections.instantly_drafts import DAYS
    from atlas.integrations.instantly_zones import instantly_zone

    body: JsonObject = {
        "sequences": [
            {
                "steps": [
                    {
                        "type": "email",
                        "delay_unit": "days",
                        "delay": 0 if index == len(sequence) - 1 else step["then_wait_days"],
                        "variants": [{"subject": step["subject"], "body": as_html(step["body"])}],
                    }
                    for index, step in enumerate(sequence)
                ]
            }
        ],
        "email_list": list(campaign.plan.sender_accounts),
        "daily_limit": window.daily_limit,
        "cc_list": [],
        "bcc_list": [],
        "stop_on_reply": True,
        "campaign_schedule": {
            "schedules": [
                {
                    "name": "Atlas",
                    "timing": {"from": window.start, "to": window.end},
                    "days": {str(index): day in window.days for index, day in enumerate(DAYS)},
                    "timezone": instantly_zone(
                        ZoneInfo(window.timezone),
                        now,
                    ),
                }
            ]
        },
    }
    return body


async def _perform(
    campaign: Campaign,
    reach: Reach,
    method: str,
    item_id: str,
    body: JsonObject,
    context: ToolContext,
) -> JsonObject:
    assert context.run_state.task is not None
    arguments = {
        "method": method,
        "id": item_id,
        "body": body,
        "connection_id": reach.connection.id,
    }
    if (
        context.decision.authorize is None
        or await context.decision.authorize(
            "stacked_sales_action",
            {
                "kind": "owned campaign correction",
                "connection_id": reach.connection.id,
                "account": reach.account,
                "effect": arguments,
            },
            context,
        )
        is not False
    ):
        raise ValueError(
            "This exact paused queue correction is not covered by the authenticated request."
        )
    receipt = campaign_operations.begin(
        context.database,
        campaign,
        context.run_state.task,
        context.run_state.instruction_revision,
        "EditInstantlyCampaignQueue",
        arguments,
        ("draft", "sending"),
        now=context.clock().timestamp(),
        historical=True,
        identity=json.dumps([campaign.revision, arguments], sort_keys=True),
    )
    if receipt["reused"]:
        return displayed(receipt, context)
    task = context.run_state.task
    prior = context.decision.authority_guard

    def guard() -> None:
        if prior:
            prior()
        try:
            campaign_operations.current(
                context.database,
                campaign,
                task,
                context.run_state.instruction_revision,
                context.clock().timestamp(),
                historical=True,
            )
            current = campaigns.find(context.database, campaign.id)
            if current is None or current.status != "paused":
                raise AuthorityChanged(
                    "The current owned queue must remain paused during correction."
                )
            unchanged(campaign, context)
            current_leads, _ = provider_preparation(
                campaign,
                campaign_progress.people(context.database, campaign.plan, campaign.id),
                context,
            )
        except ValueError as error:
            raise AuthorityChanged(str(error)) from error
        if current_leads != context.action.campaign_leads:
            raise AuthorityChanged("Recipients or drafts changed during paused queue correction.")

    from atlas.authority import guarded

    result: JsonObject
    dispatched = False
    try:
        with guarded(guard):
            guard()
            dispatched = True
            result = await campaign_updates.call(reach, method, item_id, body)
    except (ProviderError, httpx.HTTPError, AuthorityChanged) as error:
        result = {
            "error": str(error),
            "uncertain": (dispatched and isinstance(error, (httpx.HTTPError, AuthorityChanged)))
            or (isinstance(error, ProviderError) and may_have_done(error)),
        }
    tasks.complete_step(context.database, task, receipt["call_id"], json.dumps(result))
    status = campaign_operations.finish(
        context.database, receipt["operation_id"], result, now=context.clock().timestamp()
    )
    if status == "uncertain":
        campaign_operations.mark_uncertain(context.database, task.id, receipt["call_id"])
    return displayed({**receipt, "status": status, "result": result}, context)


class EditInstantlyCampaignQueueParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaign_id: str = Field(description="Required. The campaign's id.")
    expected_revision: int = Field(
        ge=1,
        description="Required. The campaign's revision as ReadCampaign gave it.",
    )


register(
    "EditInstantlyCampaignQueue",
    schema_from_model(
        "Correct a bound paused owned Instantly queue from current retained drafts. "
        "Update existing lead variables in place, remove only owned "
        "excluded/suppressed recipients and add only new eligible people. "
        "Never recreate disappeared leads, reorder accepted steps or reset "
        "sent progress. Current scope and exact durable receipts apply; "
        "unknown writes block replay. Nothing launches until a separately current resume/launch. "
        "Not for a campaign that is sending, nor to launch one (LaunchCampaign). Returns whether "
        "the correction completed and each Instantly operation it ran.",
        EditInstantlyCampaignQueueParams,
    ),
    sync,
    needs=Account("instantly"),
    ends_run=leaves_work_waiting,
    namespace="atlas",
    step=("update", "the paused campaign queue"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
    row=None,
)
