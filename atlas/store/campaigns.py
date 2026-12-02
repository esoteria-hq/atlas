"""Versioned campaign plans and task associations; saved intentions grant no execution authority."""

import json
import secrets
import sqlite3
from dataclasses import asdict, replace

from atlas.campaign_types import Campaign, Plan, parse_plan
from atlas.store import campaign_progress, checkpoints, connections, task_directions, tasks
from atlas.store.campaign_lifecycles import CAMPAIGNS, CampaignStatus
from atlas.store.db import transaction


def find(
    database: sqlite3.Connection, campaign_id: str, *, revision: int | None = None
) -> Campaign | None:
    row = database.execute(
        "SELECT c.revision,c.status,c.origin_task_id,c.session_id,c.created_at,c.updated_at,"
        "r.plan_json,r.skills_json,r.revision FROM campaigns c JOIN campaign_revisions r "
        "ON r.campaign_id=c.id AND r.revision=coalesce(?,c.revision) WHERE c.id=?",
        (revision, campaign_id),
    ).fetchone()
    if row is None:
        return None
    plan = parse_plan(json.loads(row[6]))
    return Campaign(
        campaign_id,
        row[8],
        row[1],
        row[2],
        row[3],
        plan,
        json.loads(row[7]),
        campaign_progress.summary(database, plan, campaign_id),
        _blockers(plan) + _control_blockers(database, campaign_id),
        row[4],
        row[5],
    )


def list_campaigns(
    database: sqlite3.Connection, *, session_id: str | None = None, task_id: str | None = None
) -> list[Campaign]:
    rows = database.execute(
        "SELECT c.id FROM campaigns c WHERE (? IS NULL OR c.session_id=?) "
        "AND (? IS NULL OR EXISTS(SELECT 1 FROM campaign_tasks t WHERE t.campaign_id=c.id "
        "AND t.task_id=?)) ORDER BY c.updated_at DESC,c.id LIMIT 100",
        (session_id, session_id, task_id, task_id),
    ).fetchall()
    return [campaign for row in rows if (campaign := find(database, row[0])) is not None]


def create(
    database: sqlite3.Connection,
    task: tasks.Task,
    plan: Plan,
    skill_versions: dict[str, str],
    direction_revision: str | None,
    *,
    now: float,
) -> Campaign:
    """Commit a first plan only for an owning task under unchanged authenticated directions."""
    campaign_id = "cmp_" + secrets.token_hex(8)
    with transaction(database):
        require_owner(database, task, direction_revision, now)
        root = tasks.root(database, task)
        database.execute(
            "INSERT INTO campaigns VALUES (?,?,?,?,?,?,?)",
            (campaign_id, 1, "draft", root.id, root.session_id, now, now),
        )
        _version(database, campaign_id, 1, task, plan, skill_versions, now)
    made = find(database, campaign_id)
    assert made is not None
    return made


def revise(
    database: sqlite3.Connection,
    task: tasks.Task,
    campaign_id: str,
    expected_revision: int,
    plan: Plan,
    skills: dict[str, str],
    direction_revision: str | None,
    *,
    now: float,
) -> Campaign:
    """Save a new plan atomically; history and completed effects remain unchanged."""
    with transaction(database):
        require_owner(database, task, direction_revision, now)
        existing = find(database, campaign_id)
        if existing is None:
            raise ValueError("That campaign does not exist.")
        if type(expected_revision) is not int or existing.revision != expected_revision:
            raise ValueError("Campaign revision changed; read the current plan before updating.")
        if existing.status == "stopped":
            raise ValueError("This campaign was stopped; request a new campaign instead.")
        if plan == existing.plan and skills == existing.skill_versions:
            database.execute(
                "INSERT OR IGNORE INTO campaign_tasks VALUES (?,?)", (campaign_id, task.id)
            )
            return existing
        outreach_changed = (
            replace(
                plan,
                crm_connection_id=existing.plan.crm_connection_id,
                crm_sync=existing.plan.crm_sync,
            )
            != existing.plan
        )
        outreach_skills = _outreach_skills(database, plan, skills)
        old_outreach_skills = _outreach_skills(database, existing.plan, existing.skill_versions)
        outreach_changed = outreach_changed or outreach_skills != old_outreach_skills
        revision = existing.revision + 1
        database.execute(
            "UPDATE campaigns SET revision=?,updated_at=?,status=CASE WHEN ? AND EXISTS("
            "SELECT 1 FROM campaign_providers p WHERE p.campaign_id=campaigns.id "
            "AND p.launch_operation_id IS NOT NULL) THEN 'paused' "
            "WHEN ? AND status='completed' THEN 'running' ELSE status END "
            "WHERE id=? AND revision=?",
            (revision, now, outreach_changed, outreach_changed, campaign_id, expected_revision),
        )
        _version(database, campaign_id, revision, task, plan, skills, now)
        if not outreach_changed:
            from atlas.store import campaign_providers

            provider = campaign_providers.find(database, campaign_id)
            if provider:
                campaign_providers.prepared(
                    database,
                    campaign_id,
                    provider,
                    provider["leads"],
                    provider["sequence"],
                    revision,
                )

    saved = find(database, campaign_id)
    assert saved is not None
    return saved


def _version(
    database: sqlite3.Connection,
    campaign_id: str,
    revision: int,
    task: tasks.Task,
    plan: Plan,
    skills: dict[str, str],
    now: float,
) -> None:
    database.execute(
        "INSERT INTO campaign_revisions VALUES (?,?,?,?,?,?,?)",
        (
            campaign_id,
            revision,
            json.dumps(asdict(plan)),
            json.dumps(skills),
            json.dumps(task_directions.rep_instructions(database, tasks.root(database, task))),
            task.id,
            now,
        ),
    )
    link_task(database, campaign_id, task)


def require_owner(
    database: sqlite3.Connection, task: tasks.Task, revision: str | None, now: float
) -> None:
    current = tasks.find(database, task.id)
    if (
        not tasks.owned(database, task, now=now)
        or current is None
        or current.superseded
        or current.wait_reason is not None
        or revision is None
        or checkpoints.revision(database, task) != revision
        or database.execute(
            "SELECT 1 FROM task_steps WHERE task_id=? AND status='uncertain'", (task.id,)
        ).fetchone()
        is not None
    ):
        raise ValueError("This task changed, stopped or is waiting; campaign update rejected.")


def _outreach_skills(
    database: sqlite3.Connection, plan: Plan, skills: dict[str, str]
) -> dict[str, str]:
    crm = connections.find_connection(database, plan.crm_connection_id)
    sender = connections.find_connection(database, plan.sender_connection_id)
    used = {route.provider for route in plan.routes}
    if sender:
        used.add(sender.provider)
    recording = {"crm-work"}
    if crm and crm.provider not in used:
        recording.add("using-" + crm.provider)
    return {name: version for name, version in skills.items() if name not in recording}


def _blockers(plan: Plan) -> tuple[str, ...]:
    if plan.mode != "send":
        return ()
    missing: list[str] = []
    if not plan.sender_connection_id or not plan.sender_accounts:
        missing.append("Choose the connected sending account.")
    if not plan.sequence:
        missing.append("Prepare the requested sequence.")
    if not plan.schedule:
        missing.append("Resolve the sending schedule.")
    return tuple(missing)


def link_task(database: sqlite3.Connection, campaign_id: str, task: tasks.Task) -> None:
    """Attach private campaign progress to both the invoking task and its owning root."""
    for task_id in {task.id, tasks.root(database, task).id}:
        database.execute(
            "INSERT OR IGNORE INTO campaign_tasks VALUES (?,?)", (campaign_id, task_id)
        )


def control(
    database: sqlite3.Connection,
    task: tasks.Task,
    campaign_id: str,
    expected_revision: int,
    action: str,
    direction_revision: str | None,
    *,
    now: float,
) -> Campaign:
    """Every lifecycle change advances the plan fence; Stop cannot be silently undone."""
    states: dict[str, CampaignStatus] = {"pause": "paused", "resume": "running", "stop": "stopped"}
    state = states.get(action)
    if state is None:
        raise ValueError("Choose pause, resume or stop.")
    with transaction(database):
        require_owner(database, task, direction_revision, now)
        found = find(database, campaign_id)
        if (
            found is None
            or type(expected_revision) is not int
            or found.revision != expected_revision
        ):
            raise ValueError("Campaign revision changed; read the current campaign.")
        if found.status == "stopped" and action != "stop":
            raise ValueError("This campaign was stopped; request a new campaign instead.")
        if found.status == state:
            link_task(database, campaign_id, task)
            return found
        revision = found.revision + 1
        CAMPAIGNS.move(database, campaign_id, state, sets={"revision": revision, "updated_at": now})
        _version(database, campaign_id, revision, task, found.plan, found.skill_versions, now)
        if action == "stop":
            _stop_goals(database, campaign_id, now)

    saved = find(database, campaign_id)
    assert saved is not None
    return saved


def stop_tasks(database: sqlite3.Connection, task_ids: list[str], *, now: float) -> list[str]:
    """The authenticated task Stop button also fences every retained campaign it displays."""
    ids: set[str] = set()
    with transaction(database):
        for task_id in task_ids:
            rows = database.execute(
                "SELECT campaign_id FROM campaign_tasks WHERE task_id=?", (task_id,)
            ).fetchall()
            for (campaign_id,) in rows:
                found = find(database, campaign_id)
                if found is None or found.status == "stopped":
                    continue
                _fence(database, found, "stopped", task_id, now)
                _stop_goals(database, campaign_id, now)
                ids.add(campaign_id)
    return sorted(ids)


def pause_for_safety(
    database: sqlite3.Connection, campaign_id: str, task_id: str, *, now: float
) -> Campaign | None:
    """A check that finds an unsafe queue pauses it without owning the campaign: pausing only
    reduces work, as Stop does, so a waiting or uncertain task never keeps the queue running."""
    with transaction(database):
        found = find(database, campaign_id)
        if found is None or found.status in CAMPAIGNS.group("paused_or_stopped"):
            return found
        _fence(database, found, "paused", task_id, now)
    return find(database, campaign_id)


def finish_if_done(database: sqlite3.Connection, campaign_id: str, *, now: float) -> bool:
    """Mark a draft or running campaign completed once nothing is left to send or prepare, so
    its task no longer offers to stop it; whether it did. A completed campaign still records its
    replies and CRM activity, and new outreach in its plan reopens it (`revise`)."""
    with transaction(database):
        row = database.execute(
            "SELECT c.status,r.plan_json FROM campaigns c JOIN campaign_revisions r "
            "ON r.campaign_id=c.id AND r.revision=c.revision WHERE c.id=?",
            (campaign_id,),
        ).fetchone()
        if (
            row is None
            or row[0] not in CAMPAIGNS.group("going")
            or not campaign_progress.finished(database, parse_plan(json.loads(row[1])), campaign_id)
        ):
            return False
        CAMPAIGNS.move(
            database,
            campaign_id,
            "completed",
            sources=CAMPAIGNS.group("going"),
            sets={"updated_at": now},
        )
    return True


def _fence(
    database: sqlite3.Connection, found: Campaign, state: CampaignStatus, task_id: str, now: float
) -> None:
    revision = found.revision + 1
    database.execute(
        "INSERT INTO campaign_revisions SELECT campaign_id,?,plan_json,"
        "skills_json,direction_json,?,? FROM campaign_revisions WHERE campaign_id=? "
        "AND revision=?",
        (revision, task_id, now, found.id, found.revision),
    )
    CAMPAIGNS.move(database, found.id, state, sets={"revision": revision, "updated_at": now})


def _control_blockers(database: sqlite3.Connection, campaign_id: str) -> tuple[str, ...]:
    control = database.execute(
        "SELECT status FROM campaign_controls WHERE campaign_id=? ORDER BY revision DESC LIMIT 1",
        (campaign_id,),
    ).fetchone()
    if control and control[0] != "completed":
        return (
            "Provider pause is " + control[0] + "; check the selected workspace. "
            "Local remaining work stays fenced.",
        )
    return ()


def _stop_goals(database: sqlite3.Connection, campaign_id: str, now: float) -> None:
    from atlas.store import routine_automation

    goals = database.execute(
        "SELECT a.routine_id FROM routine_automation a WHERE a.subject=? "
        "AND EXISTS(SELECT 1 FROM routine_origins o JOIN campaign_tasks t "
        "ON t.task_id=o.creator_task_id WHERE o.routine_id=a.routine_id AND t.campaign_id=?)",
        ("campaign:" + campaign_id, campaign_id),
    ).fetchall()
    for goal in goals:
        routine_automation.stop_tree(database, goal[0], now)
