"""Retain sourced Atlas assessments and drafts; prepared work is never a performed send."""

import hashlib
import json
import sqlite3
from dataclasses import asdict
from typing import Any

from atlas.campaign_types import Campaign, Plan
from atlas.store import campaigns, tasks
from atlas.store.db import transaction
from atlas.store.prospects import ProspectRow


def input_key(
    plan: Plan,
    row: ProspectRow,
    requirement: str,
    skills: dict[str, str],
    sequence_step_id: str = "",
) -> str:
    names = {"campaign", "lead-qualification", "account-research", "seller-context"}
    if requirement == "draft":
        names |= {"cold-outreach", "warm-outreach"}
    criteria: list[object] = [
        plan.audience,
        plan.exclusions,
        asdict(row),
        {name: version for name, version in skills.items() if name in names},
    ]
    if requirement == "draft":
        criteria.extend(
            [
                plan.tone,
                plan.cta,
                sequence_step_id,
                [asdict(step) for step in plan.sequence if step.id == sequence_step_id],
                plan.sender_accounts,
            ]
        )
    return hashlib.sha256(json.dumps(criteria, sort_keys=True).encode()).hexdigest()


def prepared(
    database: sqlite3.Connection,
    campaign_id: str,
    plan: Plan,
    row: ProspectRow,
    requirement: str,
    *,
    sequence_step_id: str | None = None,
) -> dict[str, Any] | None:
    step_id = (
        sequence_step_id
        if sequence_step_id is not None
        else (plan.sequence[0].id if plan.sequence else "")
    )
    found = database.execute(
        "SELECT value_json,evidence_json FROM campaign_work WHERE campaign_id=? "
        "AND person_id=? AND requirement=? AND input_key=?",
        (
            campaign_id,
            f"{plan.prospect_list_id}:{row.row}",
            requirement,
            input_key(plan, row, requirement, _skills(database, campaign_id), step_id),
        ),
    ).fetchone()
    return {"value": json.loads(found[0]), "evidence": json.loads(found[1])} if found else None


def save(
    database: sqlite3.Connection,
    campaign: Campaign,
    row: ProspectRow,
    requirement: str,
    value: dict[str, Any],
    evidence: dict[str, Any],
    task: tasks.Task,
    instruction_revision: str | None,
    *,
    now: float,
) -> None:
    """Reject stale direction, plan or person snapshots; record the actual source beside a claim."""
    from atlas.store.campaign_progress import people

    with transaction(database):
        campaigns.require_owner(database, task, instruction_revision, now)
        actual = database.execute(
            "SELECT revision,status FROM campaigns WHERE id=?", (campaign.id,)
        ).fetchone()
        if actual is None or actual[0] != campaign.revision or actual[1] == "stopped":
            raise ValueError("This campaign changed or stopped; prepared work rejected.")
        observed = next(
            (
                person
                for person in people(database, campaign.plan, campaign.id)
                if person.row == row.row
            ),
            None,
        )
        if observed is None or observed != row:
            raise ValueError("The person changed or was excluded; read current campaign progress.")
        person_id = f"{campaign.plan.prospect_list_id}:{row.row}"
        database.execute(
            "INSERT INTO campaign_work VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(campaign_id,person_id,requirement,input_key) DO UPDATE SET "
            "value_json=excluded.value_json,evidence_json=excluded.evidence_json,"
            "task_id=excluded.task_id,created_at=excluded.created_at",
            (
                campaign.id,
                person_id,
                requirement,
                input_key(
                    campaign.plan,
                    row,
                    requirement,
                    campaign.skill_versions,
                    str(value.get("sequence_step_id", "")) if requirement == "draft" else "",
                ),
                json.dumps(value),
                json.dumps(evidence),
                task.id,
                now,
            ),
        )
        database.execute(
            "INSERT OR IGNORE INTO campaign_tasks VALUES (?,?)", (campaign.id, task.id)
        )
        # A draft-only or research-only campaign ends with its last prepared person.
        campaigns.finish_if_done(database, campaign.id, now=now)


def _skills(database: sqlite3.Connection, campaign_id: str) -> dict[str, str]:
    row = database.execute(
        "SELECT r.skills_json FROM campaign_revisions r JOIN campaigns c "
        "ON c.id=r.campaign_id AND c.revision=r.revision WHERE c.id=?",
        (campaign_id,),
    ).fetchone()
    return json.loads(row[0]) if row else {}
