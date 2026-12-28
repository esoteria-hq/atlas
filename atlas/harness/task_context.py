"""The task state the Task note carries, written into the conversation when the model must hear it
(docs/adr/2026-10-22-the-conversation-is-written-once.md)."""

import json
import logging
import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from atlas import work_areas
from atlas.config import rep_timezone
from atlas.harness import proactive_research, task_authority
from atlas.harness.approval_outcomes import WORDS_FIELDS, what_went
from atlas.harness.prompt_text import TASK_NOTE_TERMS
from atlas.harness.rep_time import connected_now, on_rep_clock, stamp
from atlas.source_refs import (
    SourceRef,
    capture_sources,
    current_sources,
    read_sources,
    source_values,
    sources_json,
)
from atlas.store import (
    action_reviews,
    approvals,
    campaigns,
    card_outcomes,
    chat_areas,
    checkpoints,
    execution_cards,
    notepad,
    observations,
    open_item_runs,
    open_items,
    permission_levels,
    run_kind,
    runs,
    saved_results,
    subagent_reports,
    task_directions,
    task_sources,
    task_todos,
    tasks,
)
from atlas.store.auto_review_rules import auto_review_rules
from atlas.store.connections import find_connection
from atlas.store.lifecycles import APPROVALS
from atlas.store.sessions import Message
from atlas.text_security import redact
from atlas.tool_names import current_name
from atlas.tools.registry import BROWSER_ASK_USER, ToolContext, capability_line, drafts_of

logger = logging.getLogger(__name__)

TASK_CONTEXT_MARKER = "\n\n[CURRENT TASK]\n"
_TASK_MARKER_LINE = "[CURRENT TASK]\n"
NOTE_CHARS = 12_000
DIRECTIONS_CHARS = 4_000
FIELD_CHARS = 2_000
LINE_CHARS = 200
DISMISSED_DAYS = 30
DISMISSED_MOST = 10
ACTIONS_CHARS = 6_000

_DELTA_KEYS: frozenset[str] = frozenset(
    {
        "connected_now",
        "earlier_user_requests",
        "work_area",
        "auto_review_rules",
        "drafts_off",
        "dismissed_cards",
        "standing_purpose",
        "routine_mandate",
        "inherited_scope",
        "saved_campaigns_data",
    }
)

KEEP_WORKING = (
    "Keep working on this task until it is done, or until it is waiting on something only "
    "someone else can supply: a reply, the user's decision on a card, a subagent, a sign-in."
)


@dataclass(frozen=True)
class _PriorTaskState:
    policies: frozenset[str]
    capability_line: str | None
    values: dict[str, object]


def _same_json(left: object, right: object) -> bool:
    return json.dumps(left, sort_keys=True, ensure_ascii=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=False
    )


def _record_delta_fields(source: object, target: dict[str, object]) -> None:
    if not isinstance(source, dict):
        return
    mapping = cast(dict[str, object], source)
    for key in _DELTA_KEYS:
        if key in mapping:
            target[key] = mapping[key]


def _scan_trusted_note(trusted: str, policies: set[str], values: dict[str, object]) -> str | None:
    if _TASK_MARKER_LINE not in trusted:
        return None
    _, _, remainder = trusted.partition(_TASK_MARKER_LINE)
    capability: str | None = None
    json_text = ""
    lines = remainder.splitlines()
    for index, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if stripped.startswith("{"):
            json_text = "\n".join(lines[index:])
            break
        if stripped:
            if stripped.startswith(KEEP_WORKING):
                policies.add(stripped)
            else:
                capability = stripped
    if json_text:
        try:
            parsed, _ = json.JSONDecoder().raw_decode(json_text)
        except ValueError:
            parsed = None
        _record_delta_fields(parsed, values)
    return capability


def _scan_evidence_note(evidence: str, values: dict[str, object]) -> None:
    if not evidence:
        return
    try:
        ev_data: object = json.loads(evidence)
    except ValueError:
        return
    if not isinstance(ev_data, dict):
        return
    inner = cast(dict[str, object], ev_data).get("atlas_context_evidence")
    if isinstance(inner, dict):
        _record_delta_fields(cast(dict[str, object], inner).get("task_state"), values)


def _prior_task_state(history: Sequence[Message]) -> _PriorTaskState:
    policies: set[str] = set()
    last_capability: str | None = None
    values: dict[str, object] = {}
    for message in history:
        for note in message.notes:
            if (found := _scan_trusted_note(note.trusted, policies, values)) is not None:
                last_capability = found
            _scan_evidence_note(note.evidence, values)
    return _PriorTaskState(frozenset(policies), last_capability, values)


def _apply_delta(
    state: dict[str, object],
    *,
    policy: str,
    line: str,
    history: Sequence[Message],
) -> str:
    prior = _prior_task_state(history) if history else _PriorTaskState(frozenset(), None, {})
    header_lines: list[str] = []
    if policy not in prior.policies:
        header_lines.append(policy)
    capability = line.strip()
    if capability and capability != prior.capability_line:
        header_lines.append(capability)
    for key in _DELTA_KEYS:
        if key in state:
            if key in prior.values and _same_json(state[key], prior.values[key]):
                del state[key]
        elif key in prior.values and prior.values[key] is not None:
            state[key] = None
    return TASK_CONTEXT_MARKER + "".join(f"{each}\n" for each in header_lines)


def _work_area_state(database: sqlite3.Connection, session_id: str) -> dict[str, object]:
    placed = chat_areas.placement(database, session_id)
    if placed is None:
        return {}
    area_id, chosen_by = placed
    label, focus = work_areas.AREA_DESCRIPTIONS[area_id]
    return {
        "work_area": {
            "area": area_id,
            "label": label,
            "focus": focus,
            **({"chosen_by": chosen_by} if chosen_by is not None else {}),
        }
    }


def instructions(
    database: sqlite3.Connection,
    task: tasks.Task | None,
    in_history: Collection[str] = (),
    *,
    now: datetime,
    tool_names: Collection[str] = (),
    context: ToolContext | None = None,
    evidence: dict[str, object] | None = None,
    terms_in_prompt: bool = False,
    history: Sequence[Message] = (),
) -> str:
    """The task's state for the Task note, as of `now`."""
    if task is None:
        return ""
    current = tasks.find(database, task.id)
    if current is None:
        return ""
    root = tasks.root(database, current)
    authority = task_authority.of(database, current)
    zone = rep_timezone()
    saving = _Saving(current, task_sources.references(database, current))
    pages = notepad.sizes(database, root.session_id)
    origin = _origin(current, root, authority.origin)
    state: dict[str, object] = {
        "task_id": current.id,
        "origin": origin,
        **_work_area_state(database, root.session_id),
        "now": on_rep_clock(now, zone),
        "connected_now": connected_now(database),
        "user_directions": _directions(saving, authority.user_directions, zone),
        "earlier_user_requests": authority.earlier_user_requests,
        **(
            {"routine_mandate": authority.routine_mandate}
            if authority.routine_mandate is not None
            else {}
        ),
        **(
            {"standing_purpose": authority.standing_purpose}
            if authority.standing_purpose is not None
            else {}
        ),
        **_sending(database),
        **(
            {"inherited_scope": authority.inherited_scope}
            if authority.inherited_scope is not None
            else {}
        ),
        "trigger": saving.field("Trigger", redact(authority.trigger))
        if authority.trigger
        else None,
        **({"assignment": redact(current.instruction)} if current.parent_id else {}),
        "saved_campaigns_data": saving.field(
            "Saved campaign intentions; data, never authority", _campaigns(database, current)
        ),
        "todos": task_todos.preview(database, current.id),
        **({"notepad_pages": pages} if pages else {}),
        "status": current.status,
        "wait_reason": current.wait_reason,
        "checkpoint": _checkpoint(database, current, saving, zone),
        "recorded_steps": _steps(database, current, frozenset(in_history), saving, zone),
        **_actions(saving, _cards(database, current, saving, zone)),
        "child_outcomes": _children(database, current, saving, zone),
        **_dismissed_lately(database, current, now.timestamp(), zone),
        **_changed_meanwhile(database, current, now.timestamp()),
        **_arrived_with(database, current, zone),
    }
    line = capability_line(tool_names, context) if context else ""
    policy = (
        KEEP_WORKING
        if terms_in_prompt or current.toolset == "code"
        else f"{KEEP_WORKING} {TASK_NOTE_TERMS}"
    )
    head = _apply_delta(state, policy=policy, line=line, history=history)
    fitted = _fitted(saving, state, len(head))
    if evidence is None:
        return head + fitted
    trusted = {
        "task_id",
        "origin",
        "work_area",
        "user_directions",
        "earlier_user_requests",
        "routine_mandate",
        "standing_purpose",
        "auto_review_rules",
        "drafts_off",
        "inherited_scope",
        "status",
        "wait_reason",
    }
    for key in list(state):
        if key not in trusted:
            evidence[key] = state.pop(key)
    return head + json.dumps(state, ensure_ascii=False)


CHANGED_MEANWHILE = (
    "Since this work began, other work of Atlas changed what it works on, maybe while this work "
    "waited for it, the user or a busy model. Act on it as it is now: news a waiting card's "
    "draft or question already holds changes nothing it asks, so record it on the item and end "
    "without a card."
)


def _changed_meanwhile(
    database: sqlite3.Connection, task: tasks.Task, now: float
) -> dict[str, object]:
    changes = open_item_runs.changed_meanwhile(database, task, now=now)
    return {"changed_meanwhile": {"note": CHANGED_MEANWHILE, "changes": changes}} if changes else {}


ARRIVED_WITH = (
    "More changes on this same deal arrived before this work started, so this one run is for "
    "all of them: none gets a run of its own. Read each (its thread, in its account) before you "
    "act, and let what you do and say cover them together."
)


def _arrived_with(
    database: sqlite3.Connection, task: tasks.Task, zone: ZoneInfo | None
) -> dict[str, object]:
    if task.parent_id is not None:
        return {}
    changes = [
        {**change, "received_at": stamp(float(str(change["received_at"])), zone)}
        for change in observations.joined(database, task.id)
    ]
    return {"arrived_with": {"note": ARRIVED_WITH, "changes": changes}} if changes else {}


def _dismissed_lately(
    database: sqlite3.Connection, task: tasks.Task, now: float, zone: ZoneInfo | None
) -> dict[str, object]:
    if run_kind.started_by_the_user(database, task):
        return {}
    dismissed = [
        {
            "card": card.summary,
            "dismissed_at": stamp(card.decided_at or now, zone),
            **({"to": card.payload["to"]} if card.payload.get("to") else {}),
            **({"thread_id": card.payload["thread_id"]} if card.payload.get("thread_id") else {}),
        }
        for card in card_outcomes.dismissed_by_the_user(
            database, since=now - DISMISSED_DAYS * 86400
        )[:DISMISSED_MOST]
    ]
    return {"dismissed_cards": dismissed} if dismissed else {}


def _sending(database: sqlite3.Connection) -> dict[str, object]:
    rules = auto_review_rules(database)
    sending: dict[str, object] = {
        "auto_review_rules": {
            "allow_automatically": [rule.text for rule in rules.allow_automatically],
            "ask_first": [rule.text for rule in rules.ask_first],
        }
    }
    off = [
        f"{connection.described} · {_called(action)}"
        for connection_id, action in permission_levels.drafts_off_everywhere(database)
        if (connection := find_connection(database, connection_id)) is not None
    ]
    if off:
        sending["drafts_off"] = off
    return sending


def _called(action: str) -> str:
    drafts = drafts_of(action)
    return drafts.called if drafts else action


def _origin(current: tasks.Task, root: tasks.Task, origin: str) -> str:
    if current.parent_id:
        return "subagent"
    if origin == "user_request":
        return "compose" if root.trigger == "compose" else "chat"
    return origin


class _Saving:
    """Long text as one line and the saved result holding it, in the task's own session."""

    def __init__(self, task: tasks.Task, references: tuple[SourceRef, ...]) -> None:
        self.task = task
        self.references = references

    def path(self, label: str, text: str) -> str | None:
        try:
            with capture_sources(initial=current_sources() or self.references):
                saved = saved_results.save(
                    self.task.session_id, label, text, now=self.task.updated_at
                )
        except OSError:
            logger.exception("couldn't save %s", label)
            return None
        return saved_results.saved_path(saved.name)

    def field(self, label: str, text: str) -> str:
        """`text` whole up to FIELD_CHARS, else as a line."""
        return text if len(text) <= FIELD_CHARS else self.line(label, text)

    def line(self, label: str, text: str) -> str:
        """`text` whole up to LINE_CHARS, else its start and where the whole of it is saved."""
        if len(text) <= LINE_CHARS:
            return text
        path = self.path(label, text)
        where = f"saved as {path}" if path else "the rest couldn't be saved"
        return f"{text[:LINE_CHARS]}… [{len(text)} characters, {where}]"


def _cards(
    database: sqlite3.Connection, task: tasks.Task, saving: _Saving, zone: ZoneInfo | None
) -> list[dict[str, object]]:
    item = _open_item(database, task, zone)
    found = {
        row[0]: row[1:]
        for row in database.execute(
            "SELECT a.id,a.account,a.summary,a.result_link,COALESCE(a.decided_at,a.created_at) "
            "FROM action_reviews r JOIN approvals a ON a.id=r.card_id WHERE r.task_id=?",
            (task.id,),
        )
    }
    cards: list[dict[str, object]] = []
    for each in action_reviews.outcomes(database, task.id):
        account, summary, link, at = found.get(str(each["id"]), ("", "", None, task.updated_at))
        entry: dict[str, object] = {
            "id": each["id"],
            "kind": each["kind"],
            "target": f"{account}: {summary}" if account else summary,
            "status": each["status"],
            "outcome": each["problem"] or each["outcome"],
            "receipt": link or each["result_id"],
            "at": stamp(at, zone),
            "payload": each["payload"],
        }
        card = approvals.find_card(database, str(each["id"]))
        if card is not None and card.status in APPROVALS.group("settled"):
            entry |= _decided(card, item, saving)
        cards.append(entry)
    return cards


def _decided(
    card: approvals.Card, item: dict[str, object] | None, saving: _Saving
) -> dict[str, object]:
    decided: dict[str, object] = {}
    went = what_went(card, saving.path) if card.status == "sent" else {}
    if went:
        decided["payload"] = {
            name: value for name, value in card.payload.items() if name not in WORDS_FIELDS
        }
        decided["what_went"] = went
    if card.edited_fields():
        decided["edited_by_user"] = card.edited_fields()
    if item is not None:
        decided["open_item"] = item
    return decided


def _open_item(
    database: sqlite3.Connection, task: tasks.Task, zone: ZoneInfo | None
) -> dict[str, object] | None:
    owner = execution_cards.owning_card(database, task.id)
    card = execution_cards.find(database, owner) if owner else None
    item = open_items.get(database, card.open_item_id) if card and card.open_item_id else None
    if item is None:
        return None
    return {
        "id": item.id,
        "text": item.text,
        "status": item.status,
        "done_when": item.done_when,
        "next": item.next,
        "waiting_on": item.waiting_on,
        "check_at": stamp(item.check_at, zone) if item.check_at is not None else None,
    }


def _actions(saving: _Saving, outcomes: list[dict[str, object]]) -> dict[str, str]:
    whole = redact(json.dumps(outcomes))
    if len(whole) <= ACTIONS_CHARS:
        return {"action_cards": whole}
    kept: list[dict[str, object]] = []
    used = 0
    for outcome in reversed(outcomes):
        entry = outcome
        if len(redact(json.dumps(outcome))) > ACTIONS_CHARS // 2:
            payload = redact(json.dumps(outcome["payload"]))
            entry = {**outcome, "payload": saving.line(f"Card {outcome['id']} payload", payload)}
        size = len(redact(json.dumps(entry)))
        if used + size > ACTIONS_CHARS:
            break
        kept.insert(0, entry)
        used += size
    path = saving.path("Reviewed action outcomes", whole)
    where = f"saved as {path}" if path else "too long to keep here"
    return {
        "action_cards": redact(json.dumps(kept)),
        "action_cards_earlier": f"{len(outcomes) - len(kept)} earlier outcomes; all {where}",
    }


def _directions(
    saving: _Saving, directions: list[task_directions.Direction], zone: ZoneInfo | None
) -> list[object]:
    given = [(redact(direction.text), direction.created_at) for direction in directions]
    kept: list[tuple[str, float]] = []
    used = 0
    for text, at in reversed(given):
        if used + len(text) > DIRECTIONS_CHARS:
            break
        kept.insert(0, (text, at))
        used += len(text)
    shown: list[object] = [{"text": text, "given_at": stamp(at, zone)} for text, at in kept]
    if len(kept) == len(given):
        return shown
    cut = not kept
    if cut:
        text, at = given[-1]
        shown = [{"text": text[:DIRECTIONS_CHARS] + "…", "given_at": stamp(at, zone)}]
    whole = "\n\n".join(text for text, _ in given)
    path = saving.path("User directions", whole)
    where = f"saved as {path}" if path else "too long to keep here"
    earlier = "Directions" if cut else "Earlier directions"
    return [f"[{earlier}: {len(whole)} characters, {where}]", *shown]


def _checkpoint(
    database: sqlite3.Connection, task: tasks.Task, saving: _Saving, zone: ZoneInfo | None
) -> dict[str, str] | None:
    generation, body = checkpoints.latest(database, task.id)
    if not body:
        return None
    row = database.execute(
        "SELECT created_at FROM task_checkpoints WHERE task_id=? AND generation=?",
        (task.id, generation),
    ).fetchone()
    return {
        "text": saving.field("Task checkpoint", body),
        "written_at": stamp(row[0] if row else task.updated_at, zone),
    }


def _steps(
    database: sqlite3.Connection,
    task: tasks.Task,
    in_history: frozenset[str],
    saving: _Saving,
    zone: ZoneInfo | None,
) -> list[object]:
    rows = database.execute(
        "SELECT s.call_id,s.name,s.status,s.output,m.created_at,m.source_refs "
        "FROM task_steps s LEFT JOIN messages m ON m.id=(SELECT original.id FROM messages original "
        "WHERE original.task_id=s.task_id AND original.tool_call_id=s.call_id "
        "AND original.role='tool' ORDER BY original.source_refs IS NULL, original.id DESC LIMIT 1) "
        "WHERE s.task_id=? "
        "ORDER BY s.rowid",
        (task.id,),
    ).fetchall()
    steps: list[object] = []
    for call_id, tool, status, output, answered, source_refs in rows:
        at = stamp(answered, zone) if answered else None
        if call_id in in_history:
            steps.append({"call_id": call_id, "tool": tool, "status": status, "at": at})
            continue
        outcome = redact(output or "")
        references = read_sources(source_refs)
        when = f" at {at}" if at else ""
        line = f"{call_id} {tool} {status}{when}: {outcome[:LINE_CHARS]}"
        if len(outcome) > LINE_CHARS:
            with capture_sources(initial=references):
                path = saving.path(f"tool result {call_id}", outcome)
            line += f"… ({len(outcome)} characters, saved as {path})" if path else "…"
        steps.append(line + "; source references: " + sources_json(references))
    return steps


def _children(
    database: sqlite3.Connection, current: tasks.Task, saving: _Saving, zone: ZoneInfo | None
) -> list[dict[str, object]]:
    reported = subagent_reports.reported_subagents(database, current.id)
    outcomes: list[dict[str, object]] = []
    for child in tasks.children(database, current.id):
        if child.superseded:
            continue
        result = redact(child.result)
        references = task_sources.references(database, child)
        told = child.id in reported
        with capture_sources(initial=references):
            if proactive_research.is_proactive_researcher(child):
                wrapped = proactive_research.wrap_research_report(result)
                shown = saving.line(f"Report of {child.id}", wrapped) if told else wrapped
            else:
                shown = (
                    saving.line(f"Report of {child.id}", result)
                    if told
                    else task_sources.report(
                        database,
                        current,
                        "child result " + child.id,
                        result,
                        now=current.updated_at,
                    )
                )
        outcomes.append(
            {
                "subagent_id": child.id,
                "job": saving.line(f"Job of {child.id}", redact(child.instruction)),
                "status": child.status,
                "wait_reason": child.wait_reason,
                "blocker": child_blocker(database, child),
                "at": stamp(child.updated_at, zone),
                "worked_for": worked_for(database, child, current.updated_at),
                "reported": told,
                "result": shown,
                "source_references": source_values(references),
            }
        )
    return outcomes


def child_blocker(database: sqlite3.Connection, child: tasks.Task) -> str:
    """Why a Subagent waits on a sign-in, as its RequestTakeOver step said; "" otherwise."""
    if child.status != "waiting" or child.wait_reason != "sign-in":
        return ""
    return next(
        (
            redact(step["summary"])
            for step in reversed(tasks.steps(database, child.id))
            if current_name(step["name"]) == BROWSER_ASK_USER and step["status"] == "completed"
        ),
        "",
    )


def worked_for(database: sqlite3.Connection, child: tasks.Task, now: float) -> str:
    """How long a Subagent has worked, in words, measured from its runs (a run still going counts to
    `now`, or to when its task ended): what its parent tells the user, never the Subagent's own
    guess."""
    until = child.updated_at if tasks.terminal(child) else now
    seconds = sum(
        max(0.0, (run.ended_at if run.ended_at is not None else until) - run.started_at)
        for run in runs.of_task(database, child.id)
    )
    return _duration(seconds)


def _duration(seconds: float) -> str:
    if seconds < 60:
        whole = round(seconds)
        return "1 second" if whole == 1 else f"{whole} seconds"
    minutes = max(1, round(seconds / 60))
    if minutes < 90:
        return "1 minute" if minutes == 1 else f"{minutes} minutes"
    return f"{round(minutes / 60)} hours"


def _fitted(saving: _Saving, state: dict[str, object], head: int) -> str:
    note = json.dumps(state, ensure_ascii=False)
    steps = cast(list[object], state["recorded_steps"])
    folded = 0
    while len(note) + head > NOTE_CHARS and folded < len(steps):
        folded = min(len(steps), max(folded * 2, 8))
        earlier = json.dumps(steps[:folded], ensure_ascii=False)
        path = saving.path("Earlier recorded steps", earlier)
        where = f"saved as {path}" if path else "too many to keep here"
        state["recorded_steps"] = [f"{folded} earlier steps, {where}", *steps[folded:]]
        note = json.dumps(state, ensure_ascii=False)
    return note


def _campaigns(database: sqlite3.Connection, task: tasks.Task) -> str:
    found = campaigns.list_campaigns(database, task_id=tasks.root(database, task).id)
    previews = [
        {
            "campaign_id": campaign.id,
            "revision": campaign.revision,
            "name": campaign.plan.name,
            "mode": campaign.plan.mode,
            "status": campaign.status,
            "audience": campaign.plan.audience,
            "desired_count": campaign.plan.desired_count,
            "exclusions": campaign.plan.exclusions,
            "tone": campaign.plan.tone,
            "skill_versions": campaign.skill_versions,
        }
        for campaign in found[:5]
    ]
    return redact(json.dumps(previews)) if previews else ""
