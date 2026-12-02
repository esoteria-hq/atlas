"""Poll only a bound owned Instantly campaign through authenticated existing provider clients."""

from email.utils import parseaddr
from typing import Any

from atlas.connections import campaign_opt_outs, instantly_leads, instantly_reads
from atlas.connections.reach import Reach, reach_bound
from atlas.store import campaign_bounces, campaign_events, campaign_providers, campaigns
from atlas.store.campaign_lifecycles import CAMPAIGNS
from atlas.store.rolodex_people import leave_out
from atlas.text_security import redact
from atlas.tools.campaign_provider_control import pause
from atlas.tools.connected import using
from atlas.tools.registry import ToolContext


async def check(campaign_id: str, context: ToolContext) -> tuple[bool, list[str]]:
    found = campaign_providers.find(context.database, campaign_id)
    if found is None:
        return False, []
    if not {"ListInstantlyCampaigns", "ListInstantlyReplies"} <= context.offered:
        raise ValueError("This task does not permit the selected provider campaign/reply reads.")
    reach = reach_bound(using(context), found["connection_id"])
    if reach is None or reach.connection.provider != found["provider"]:
        raise ValueError("The bound provider workspace is unavailable; do not substitute another.")
    campaign = await instantly_reads.campaign(reach, found["external_id"])
    if campaign.summary.id != found["external_id"]:
        raise ValueError("The provider returned a different campaign.")
    leads = await instantly_leads.campaign_leads(reach, found["external_id"])
    expected = {str(lead["email"]).casefold() for lead in found["leads"].values()}
    actual = {str(lead.get("email", "")).casefold() for lead in leads}
    matches = actual == expected
    gaps = [] if matches else ["The provider recipient roster changed; counts need reconciliation."]
    value: dict[str, Any] = {
        "name": campaign.summary.name,
        "status": campaign.summary.status,
        "roster_matches": matches,
        "scheduled": len(actual) * len(found["sequence"]),
        "sent": campaign.summary.numbers.sent,
        "reply": campaign.summary.numbers.replied,
        "stop_on_reply": campaign.stop_on_reply,
        "accounts": list(campaign.accounts),
        "bounced": campaign.summary.numbers.bounced,
        "unsubscribed": campaign.summary.numbers.unsubscribed,
    }
    changed = campaign_providers.snapshot(
        context.database, campaign_id, found["external_id"], value, now=context.clock().timestamp()
    )
    excluded = _excluded_still_queued(campaign_id, leads, expected, context)
    if excluded:
        gaps.append("A queued recipient is now an exclusion; resolve it before resuming.")
    unsafe = not campaign.stop_on_reply or not matches or excluded
    local = campaigns.find(context.database, campaign_id)
    # Atlas paused or stopped the queue, yet the provider still sends: its pause didn't land.
    unpaused = (
        local is not None
        and local.status in CAMPAIGNS.group("paused_or_stopped")
        and campaign.summary.status_code not in instantly_reads.NOT_SENDING
    )
    if unsafe or unpaused:
        if unsafe:
            campaigns.pause_for_safety(
                context.database,
                campaign_id,
                context.task.id if context.task else "",
                now=context.clock().timestamp(),
            )
        paused = await pause(campaign_id, context)
        gaps.append(
            (
                "Provider settings, roster or exclusions changed; local work paused."
                if unsafe
                else "The provider was still sending after Atlas paused it."
            )
            + " Provider control: "
            + str(paused.get("status", "unavailable") if paused else "unavailable")
        )
    changed |= await _lead_events(campaign_id, found, leads, expected, context)
    changed |= await _sent(campaign_id, found, reach, context, gaps)
    cursor = None
    for _ in range(100):
        page = await instantly_reads.replies(
            reach,
            campaign_id=found["external_id"],
            lead=None,
            unread=False,
            after=None,
            before=None,
            most=100,
            cursor=cursor,
        )
        changed |= _replies(campaign_id, found, campaign, page.replies, expected, context)
        if not page.cursor:
            break
        if page.cursor == cursor:
            gaps.append("Provider reply pagination did not advance; check again later.")
            break
        cursor = page.cursor
    else:
        gaps.append("More than 10,000 provider replies remain; this check is incomplete.")
    return changed, gaps


def _replies(
    campaign_id: str,
    found: dict[str, Any],
    campaign: instantly_reads.Campaign,
    replies: list[instantly_reads.Reply],
    expected: set[str],
    context: ToolContext,
) -> bool:
    changed = False
    historical = campaign_providers.historical_recipients(context.database, campaign_id)
    accounts = campaign_providers.historical_accounts(context.database, campaign_id) | {
        account.casefold() for account in campaign.accounts
    }
    for reply in replies:
        if (
            reply.campaign_id != found["external_id"]
            or reply.lead.casefold() not in historical
            or parseaddr(reply.to)[1].casefold() not in accounts
        ):
            continue
        changed |= campaign_events.record(
            context.database,
            campaign_id=campaign_id,
            operation_id=found["launch_operation_id"],
            connection_id=found["connection_id"],
            external_id=reply.id,
            kind="reply",
            thread_id=reply.thread_id or "",
            occurred_at=reply.at.isoformat() if reply.at else "",
            recipient=reply.lead,
            sequence_step_id="provider",
            evidence={
                "provider": found["provider"],
                "provider_campaign_id": found["external_id"],
                "kind": "authenticated provider reply read",
                "from": reply.actual_sender,
                "to": reply.to,
                "subject": reply.subject,
                "text": redact(reply.text)[:20000],
            },
            now=context.clock().timestamp(),
        )
    return changed


def _excluded_still_queued(
    campaign_id: str, leads: list[dict[str, Any]], expected: set[str], context: ToolContext
) -> bool:
    """Whether the queue still holds someone the rep has since left out, or whose address bounced
    elsewhere. The provider no longer emails a lead it marks bounced, unsubscribed or skipped (a
    negative status), nor, with stop-on-reply, one who replied."""
    queued = [
        lead
        for lead in leads
        if (email := str(lead.get("email", "")).casefold()) in expected
        and not (type(lead.get("status")) is int and lead["status"] < 0)
        and not campaign_events.stopped(context.database, campaign_id, email)
    ]
    _, left_out = instantly_leads.without_left_out(context.database, queued)
    return bool(left_out) or any(
        campaign_bounces.bounced(context.database, str(lead.get("email", ""))) for lead in queued
    )


async def _lead_events(
    campaign_id: str,
    found: dict[str, Any],
    leads: list[dict[str, Any]],
    expected: set[str],
    context: ToolContext,
) -> bool:
    changed = False
    for lead in leads:
        email = str(lead.get("email", "")).casefold()
        if email not in expected:
            continue
        status = lead.get("status")
        kind = {-1: "bounce", -2: "optout"}.get(status) if type(status) is int else None
        if kind:
            changed |= campaign_events.record(
                context.database,
                campaign_id=campaign_id,
                operation_id=found["launch_operation_id"],
                connection_id=found["connection_id"],
                external_id=str(lead.get("id", "")),
                kind=kind,
                thread_id="",
                occurred_at=str(lead.get("timestamp_updated", "")),
                recipient=email,
                sequence_step_id="provider",
                evidence={
                    "provider": found["provider"],
                    "provider_campaign_id": found["external_id"],
                    "kind": "authenticated provider lead status",
                    "lead": lead,
                },
                now=context.clock().timestamp(),
            )
            if kind == "bounce":
                # Bounce history is address-specific; a corrected address remains a usable contact.
                campaign_bounces.record(
                    context.database, campaign_id, email, now=context.clock().timestamp()
                )
            if kind == "optout":
                leave_out(
                    email,
                    by="them",
                    why=f"{found['provider'].capitalize()} reports they opted out",
                    source=f"{found['provider']} campaign {campaign_id}",
                )
                await campaign_opt_outs.suppress(email, using(context), source_campaign=campaign_id)
    return changed


async def _sent(
    campaign_id: str, found: dict[str, Any], reach: Reach, context: ToolContext, gaps: list[str]
) -> bool:
    changed = False
    recipients = campaign_providers.historical_recipients(context.database, campaign_id)
    accounts = campaign_providers.historical_accounts(context.database, campaign_id)
    cursor = None
    for _ in range(100):
        page = await instantly_reads.sent_messages(
            reach, campaign_id=found["external_id"], cursor=cursor
        )
        for message in page.replies:
            if (
                message.campaign_id != found["external_id"]
                or message.lead.casefold() not in recipients
                or parseaddr(message.actual_sender)[1].casefold() not in accounts
            ):
                continue
            changed |= campaign_events.record(
                context.database,
                campaign_id=campaign_id,
                operation_id=found["launch_operation_id"],
                connection_id=found["connection_id"],
                external_id=message.id,
                kind="sent",
                thread_id=message.thread_id or "",
                occurred_at=message.at.isoformat() if message.at else "",
                recipient=message.lead,
                sequence_step_id="provider",
                evidence={
                    "provider": found["provider"],
                    "provider_campaign_id": found["external_id"],
                    "kind": "authenticated provider sent-email read",
                    "from": message.actual_sender,
                    "to": message.lead,
                    "subject": message.subject,
                    "text": redact(message.text)[:20000],
                },
                now=context.clock().timestamp(),
            )
        if not page.cursor:
            return changed
        if page.cursor == cursor:
            gaps.append("Provider sent-mail pagination did not advance; this check is incomplete.")
            return changed
        cursor = page.cursor
    gaps.append("More than 10,000 provider sent emails remain; this check is incomplete.")
    return changed
