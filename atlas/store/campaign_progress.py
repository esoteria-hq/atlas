"""Project each campaign person's outstanding requirements from retained observed results."""

import sqlite3
from dataclasses import asdict
from typing import Any
from urllib.parse import urlsplit

from atlas.campaign_types import Plan, Progress, Requirement
from atlas.store.campaign_lifecycles import CAMPAIGN_OPERATIONS
from atlas.store.left_out import left_out_people
from atlas.store.prospects import ProspectRow, is_left_out, list_rows
from atlas.store.rolodex_rules import is_address


def people(database: sqlite3.Connection, plan: Plan, campaign_id: str = "") -> list[ProspectRow]:
    """Select current kept candidates without changing a shared Prospect list."""
    if plan.prospect_list_id is None:
        return []
    from atlas.store.campaign_bounces import bounced

    excluded = left_out_people(database)
    rows = list_rows(database, plan.prospect_list_id, limit=10000).rows
    selected: list[ProspectRow] = []
    for row in rows:
        if (
            is_left_out(row.prospect, excluded)
            or excluded_by_plan(row, plan)
            or plan.mode == "send"
            and bounced(database, row.prospect.email)
        ):
            continue
        if campaign_id:
            from atlas.store import campaign_work

            fit = campaign_work.prepared(database, campaign_id, plan, row, "qualification")
            if fit and fit["value"].get("qualifies") is False:
                continue
        selected.append(row)
        if len(selected) == plan.desired_count:
            break
    return selected


def excluded_by_plan(row: ProspectRow, plan: Plan) -> bool:
    person = row.prospect
    website = person.website if "://" in person.website else "https://" + person.website
    domain = urlsplit(website).hostname or ""
    labels = {
        value.strip().casefold()
        for value in (
            person.name,
            person.email,
            person.company,
            person.website,
            domain.removeprefix("www."),
            person.email.partition("@")[2],
        )
        if value.strip()
    }
    return bool(labels & {value.strip().casefold() for value in plan.exclusions})


def checklist(
    row: ProspectRow, plan: Plan, database: sqlite3.Connection | None = None, campaign_id: str = ""
) -> dict[str, Any]:
    source = f"Prospect list {plan.prospect_list_id}, row {row.row}"
    found: dict[Requirement, dict[str, Any]] = {
        requirement: {"status": "pending", "source": ""} for requirement in plan.requirements
    }

    def complete(requirement: Requirement, evidence: str) -> None:
        if requirement in found:
            found[requirement] = {"status": "completed", "source": evidence}

    complete("prospecting", source)
    if is_address(row.prospect.email):
        complete("email", source)
        if row.prospect.email_status.casefold() == "verified":
            complete("verification", source + "; source reports verified")
    if row.research is not None and row.research.answer.strip():
        complete("research", source + "; " + row.research.source)
    if database is not None and campaign_id:
        from atlas.store import campaign_work

        for requirement in ("qualification", "draft"):
            work = campaign_work.prepared(database, campaign_id, plan, row, requirement)
            if work is not None and requirement in found:
                complete(requirement, "Retained " + work["value"]["kind"])
                found[requirement]["value"] = work["value"]
    sequence = _sequence(database, campaign_id, plan, row) if database and campaign_id else []
    if sequence and all(step["status"] in {"accepted", "stopped"} for step in sequence):
        complete("sending", "Retained exact message receipts or reply/suppression events")
    return {
        "sequence": sequence,
        "person_id": f"{plan.prospect_list_id}:{row.row}",
        "row": row.row,
        "name": row.prospect.name,
        "email": row.prospect.email,
        "email_status": row.prospect.email_status,
        "requirements": found,
        "research": asdict(row.research) if row.research else None,
    }


def summary(database: sqlite3.Connection, plan: Plan, campaign_id: str = "") -> Progress:
    selected = people(database, plan, campaign_id)
    remaining = sum(
        any(
            value["status"] != "completed"
            for value in checklist(row, plan, database, campaign_id)["requirements"].values()
        )
        for row in selected
    )
    from atlas.store import campaign_events, campaign_messages, campaign_providers

    outcomes = campaign_events.counts(database, campaign_id) if campaign_id else {}
    provider = campaign_providers.counts(database, campaign_id) if campaign_id else {}

    from atlas.store import campaign_crm

    crm_pending = (
        campaign_crm.pending_count(database, campaign_id, plan.crm_connection_id)
        if (campaign_id and plan.crm_sync and plan.crm_connection_id)
        else 0
    )
    return Progress(
        sent=max(outcomes.get("sent", 0), provider.get("sent", 0)),
        delivered=outcomes.get("delivered", 0),
        replied=max(outcomes.get("reply", 0), provider.get("reply", 0)),
        accepted=(campaign_messages.accepted(database, campaign_id) if campaign_id else 0),
        scheduled=provider.get("scheduled", 0),
        people=len(selected),
        unresolved=remaining + max(0, plan.desired_count - len(selected)),
        crm_pending=crm_pending,
    )


def finished(database: sqlite3.Connection, plan: Plan, campaign_id: str) -> bool:
    """Whether the campaign has no outreach or preparation left: Instantly reports its owned
    campaign completed, or every selected person, as many as the plan asks for, has each
    requirement done (each step sent, or they replied, bounced or opted out). CRM record-keeping
    goes on after; work still unknown or waiting on the rep is never finished."""
    from atlas.store import campaign_providers

    if database.execute(
        "SELECT 1 FROM campaign_operations WHERE campaign_id=? AND purpose!='recordkeeping' "
        f"AND status IN {CAMPAIGN_OPERATIONS.sql('unresolved')} LIMIT 1",
        (campaign_id,),
    ).fetchone():
        return False
    provider = campaign_providers.find(database, campaign_id)
    if provider and provider["launch_operation_id"]:
        snapshot: dict[str, Any] = provider["snapshot"] or {}
        return snapshot.get("status") == "completed" and snapshot.get("roster_matches") is True
    selected = people(database, plan, campaign_id)
    return len(selected) >= max(plan.desired_count, 1) and all(
        item["status"] == "completed"
        for row in selected
        for requirement, item in checklist(row, plan, database, campaign_id)["requirements"].items()
        if requirement != "crm"
    )


def _sequence(
    database: sqlite3.Connection, campaign_id: str, plan: Plan, row: ProspectRow
) -> list[dict[str, Any]]:
    from atlas.store import campaign_events, campaign_messages, campaign_work

    stopped = campaign_events.stopped(database, campaign_id, row.prospect.email)
    result: list[dict[str, Any]] = []
    for step in plan.sequence:
        receipt = campaign_messages.receipt(database, campaign_id, row.prospect.email, step.id)
        draft = campaign_work.prepared(
            database, campaign_id, plan, row, "draft", sequence_step_id=step.id
        )
        observed: dict[str, Any] = (receipt["result"] or {}) if receipt else {}
        accepted = bool(
            receipt
            and receipt["status"] == "completed"
            and observed.get("status") == "sent"
            and observed.get("result_id")
        )
        status = (
            "accepted"
            if accepted
            else "stopped"
            if stopped
            else (receipt["status"] if receipt else "prepared" if draft else "pending")
        )
        result.append(
            {
                "id": step.id,
                "status": status,
                "draft": draft["value"] if draft else None,
                "receipt": receipt,
            }
        )
    return result
