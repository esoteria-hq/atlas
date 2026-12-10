"""Read back exact provider content before launching personalized campaign preparation."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.campaign_types import Plan, parse_plan
from atlas.connections.instantly_drafts import as_html
from atlas.connections.instantly_reads import Campaign
from atlas.integrations.instantly_zones import instantly_zone
from atlas.tools.registry import JsonObject, ToolContext


def validate(found: Campaign, leads: list[JsonObject], context: ToolContext) -> None:
    if context.action.campaign_leads is None:
        return
    row = context.database.execute(
        "SELECT r.plan_json,p.sequence_json FROM campaign_operations o "
        "JOIN campaign_revisions r ON r.campaign_id=o.campaign_id AND r.revision=o.revision "
        "JOIN campaign_providers p ON p.campaign_id=o.campaign_id "
        "WHERE o.task_id=? AND o.call_id=? AND p.external_id=?",
        (
            context.run_state.task.id if context.run_state.task else "",
            context.run_state.tool_call_id,
            found.summary.id,
        ),
    ).fetchone()
    if row is None:
        raise ValueError("No bound provider preparation matches this launch.")
    plan, sequence = parse_plan(json.loads(row[0])), json.loads(row[1])
    compare(found, leads, plan, sequence, context.action.campaign_leads, context.clock())


def compare(
    found: Campaign,
    leads: list[JsonObject],
    plan: Plan,
    sequence: list[JsonObject],
    prepared: dict[str, JsonObject],
    now: datetime,
) -> None:
    expected = {str(lead["email"]).casefold(): lead for lead in prepared.values()}
    actual = {str(lead.get("email", "")).casefold(): lead for lead in leads}
    if set(expected) != set(actual) or len(leads) != len(expected):
        raise ValueError(
            "Provider preparation skipped or changed recipients; reconcile before launch."
        )
    for email, lead in expected.items():
        if variables(actual[email]) != lead.get("custom_variables"):
            raise ValueError("Provider personalized drafts changed; reconcile before launch.")
    observed = [
        (step.wait_days, [(v.subject, v.html) for v in step.variants]) for step in found.steps
    ]
    intended = [
        (
            0 if index == len(sequence) - 1 else step["then_wait_days"],
            [(step["subject"], as_html(step["body"]))],
        )
        for index, step in enumerate(sequence)
    ]
    window = plan.send_window
    if window is None:
        raise ValueError("Provider launch requires a saved sending window.")
    days = [
        day.title()
        for day in ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
        if day in window.days
    ]
    schedule = (
        ",".join(days)
        + " "
        + window.start
        + "-"
        + window.end
        + " "
        + (instantly_zone(ZoneInfo(window.timezone), now) or "")
    )
    if (
        observed != intended
        or set(found.accounts) != set(plan.sender_accounts)
        or found.cc
        or found.bcc
        or not found.stop_on_reply
        or found.schedule != (schedule,)
        or found.daily_limit != window.daily_limit
        or found.start_date
        or found.end_date
    ):
        raise ValueError(
            "Provider sequence, sender or sending settings changed; reconcile before launch."
        )


def variables(lead: JsonObject) -> JsonObject:
    value = lead.get("payload", lead.get("custom_variables", {}))
    if not isinstance(value, dict):
        return {}
    from typing import cast

    return {key: item for key, item in cast(JsonObject, value).items() if key.startswith("atlas")}
