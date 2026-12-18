"""Typed Task inspection with a bounded durable checklist preview, and a chat's hand-overs: the
Subagents of its turns that asked the user to Take over, with the call that started each."""

import json
import sqlite3
from dataclasses import dataclass

from pydantic import ValidationError

from atlas import app_sites, apps, qr_sign_in
from atlas.api.contracts.campaigns import CampaignView
from atlas.api.contracts.computer import (
    ConnectorHandoff,
    HumanControlPurpose,
    HumanControlRequest,
    QrSignInPrompt,
    ScreenHandoffOffer,
    ScreenRequestedPayload,
)
from atlas.api.contracts.tasks import (
    TaskProgressTone,
    TaskProgressView,
    TaskStepView,
    TaskTodoPageView,
    TaskView,
)
from atlas.campaign_types import Campaign
from atlas.harness import run_admission
from atlas.store import (
    campaigns,
    chat_areas,
    chat_questions,
    delegating_calls,
    execution_cards,
    screen_hand_overs,
    task_todos,
    tasks,
)
from atlas.tool_names import old_names
from atlas.tools.cloud_computer import take_over_asked
from atlas.tools.registry import BROWSER_ASK_USER, JsonObject
from atlas.tools.step_words import shown_summary
from atlas.work_areas import WorkArea

_AREA_TONES: dict[WorkArea, TaskProgressTone] = {
    "sales": "grow",
    "marketing": "grow",
    "finance": "save",
    "operations": "save",
    "make": "neutral",
}

# Friendly connector labels derived from tool/step names so Work Under way cards never show raw
# internal tool names.
_STEP_CONNECTORS: tuple[tuple[str, str], ...] = (
    ("hubspot", "HubSpot"),
    ("salesforce", "Salesforce"),
    ("pipedrive", "Pipedrive"),
    ("apollo", "Apollo"),
    ("clay", "Clay"),
    ("instantly", "Instantly"),
    ("quickbooks", "QuickBooks"),
    ("xero", "Xero"),
    ("ramp", "Ramp"),
    ("stripe", "Stripe"),
    ("mercury", "Mercury"),
    ("brex", "Brex"),
    ("okta", "Okta"),
    ("docusign", "DocuSign"),
    ("linear", "Linear"),
    ("github", "GitHub"),
    ("notion", "Notion"),
    ("slack", "Slack"),
    ("gmail", "Mail"),
    ("mail", "Mail"),
    ("email", "Mail"),
    ("calendar", "Calendar"),
    ("meeting", "Call"),
    ("drive", "Drive"),
    ("canvas", "Canvas"),
    ("document", "Brief"),
    ("rolodex", "Rolodex"),
    ("prospect", "Prospects"),
    ("campaign", "Campaign"),
    ("crm", "CRM"),
    ("finance", "Finance"),
)


def _step_connectors(steps: list[TaskStepView]) -> list[str]:
    found: list[str] = []
    for step in steps:
        haystack = f"{step.name} {step.doing}".casefold()
        for needle, label in _STEP_CONNECTORS:
            if needle in haystack:
                if label not in found:
                    found.append(label)
                break
        if len(found) == 3:
            break
    return found


def progress_of(
    *,
    area: WorkArea | None,
    todos: TaskTodoPageView | None,
    campaigns_list: list[CampaignView],
    steps: list[TaskStepView],
    status_line: str | None,
) -> TaskProgressView | None:
    """Structured live progress for Work Under way cards from real task todos, campaigns and
    steps; None when the task has nothing concrete to report."""
    done: int | None = None
    total: int | None = None
    if todos and todos.total > 0:
        done = int(todos.counts.get("completed", 0))
        total = todos.total
    elif campaigns_list and campaigns_list[0].progress.people > 0:
        done = campaigns_list[0].progress.sent
        total = campaigns_list[0].progress.people
    active_step = next(
        (s.doing for s in reversed(steps) if s.status == "started" and s.doing), None
    )
    last_step = next((s.did for s in reversed(steps) if s.did), None)
    active_todo = (
        next(
            (item.text for item in todos.items if item.status == "in_progress" and item.text), None
        )
        if todos
        else None
    )
    step = (active_step or status_line or active_todo or last_step or "").strip() or None
    connectors = _step_connectors(steps)
    if done is None and step is None and not connectors:
        return None
    tone: TaskProgressTone = _AREA_TONES.get(area, "neutral") if area else "neutral"
    metric_label = f"{done} of {total}" if done is not None and total is not None else None
    return TaskProgressView(
        done=done,
        total=total,
        step=step,
        connectors=connectors,
        tone=tone,
        metric_label=metric_label,
    )


def view(database: sqlite3.Connection, task: tasks.Task) -> TaskView:
    """Project checklist progress without changing Task lifecycle or treating it as proof."""
    page = task_todos.page(database, task.id, limit=8)
    card = private_card(database, task)
    question = chat_questions.pending(database, task)
    return TaskView.model_validate(task).model_copy(
        update={
            "area": chat_areas.area_of(database, task.session_id),
            "optional_question_id": question.call_id if question else None,
            "human_control": human_control(database, task),
            "held_line": held_line(task),
            "result": card.communication or ""
            if card and task.id == card.task_id
            else ""
            if card
            else task.result,
            "todos": todo_page(page) if page.total and card is None else None,
            "campaigns": [
                campaign_view(database, c)
                for c in campaigns.list_campaigns(database, task_id=task.id)
            ],
        }
    )


def campaign_view(database: sqlite3.Connection, campaign: Campaign) -> CampaignView:
    """A campaign with the work area of the chat it was made in."""
    return CampaignView.model_validate(campaign).model_copy(
        update={"area": chat_areas.area_of(database, campaign.session_id)}
    )


def held_line(task: tasks.Task) -> str | None:
    """What a ready task's chat is told while Forget everything holds it back, else None."""
    return run_admission.NOT_STARTED["forgetting"].text if run_admission.held(task) else None


def todo_page(page: object) -> TaskTodoPageView:
    """The checklist as the user reads it: an item's note keeps only its sentences for the user, as
    a step's result does (`shown_summary`)."""
    view = TaskTodoPageView.model_validate(page)
    return view.model_copy(
        update={
            "items": [
                item.model_copy(update={"note": shown_summary(item.note)}) for item in view.items
            ]
        }
    )


def private_card(database: sqlite3.Connection, task: tasks.Task) -> execution_cards.Card | None:
    destination = execution_cards.owning_card(database, task.id)
    card = execution_cards.find(database, destination) if destination else None
    return card if card and card.origin_kind != "routine" else None


_PURPOSES: dict[str, HumanControlPurpose] = {
    "auth": "sign-in",
    "captcha": "verification",
    "payment": "manual",
    "other": "manual",
}


@dataclass(frozen=True)
class TakeOverDetails:
    purpose: HumanControlPurpose
    reason: str
    offers: tuple[ScreenHandoffOffer, ...] = ()


_NATIVE_NAMES: dict[str, str] = {
    "google": "Google",
    "microsoft": "Microsoft",
    "slack": "Slack",
    "github": "GitHub",
    "linear": "Linear",
    "hubspot": "HubSpot",
    "salesforce": "Salesforce",
    "notion": "Notion",
    "stripe": "Stripe",
    "quickbooks": "QuickBooks",
    "ramp": "Ramp",
    "link": "Link",
}


def _connector_display_name(provider: str) -> str:
    if provider in _NATIVE_NAMES:
        return _NATIVE_NAMES[provider]
    app = apps.app_named(provider)
    if app is not None:
        return app.name
    return provider.replace("_", " ").replace("-", " ").title()


def take_over_details(arguments: JsonObject) -> TakeOverDetails:
    """Extract screen purpose, instruction, and typed smart-handoff offers."""
    purpose, instruction = take_over_words(arguments)
    raw_url = str(arguments.get("url") or "").strip() or None
    raw_domain = str(arguments.get("domain") or "").strip() or None
    site_url = raw_url or (f"https://{raw_domain}" if raw_domain else None)
    offers: list[ScreenHandoffOffer] = []
    if site_url and (connector := app_sites.app_of(site_url)):
        offers.append(
            ConnectorHandoff(
                connector=connector,
                connector_name=_connector_display_name(connector),
                site_url=site_url,
            )
        )
    raw_qr = str(arguments.get("qr_url") or "").strip() or None
    qr_info = qr_sign_in.classify_qr_sign_in(raw_qr, page_url=site_url) if raw_qr else None
    if qr_info is not None:
        offers.append(
            QrSignInPrompt(
                kind="google_phone" if qr_info.kind == "google_phone" else "qr_link",
                url=qr_info.url,
                domain=qr_info.domain,
                label=qr_info.label,
            )
        )
    return TakeOverDetails(purpose=purpose, reason=instruction, offers=tuple(offers))


def screen_requested_payload(
    call_id: str, arguments: JsonObject, at: float | None
) -> ScreenRequestedPayload:
    """Build a `ScreenRequestedPayload` from `browser_ask_user` arguments."""
    details = take_over_details(arguments)
    return ScreenRequestedPayload(
        tool_call_id=call_id,
        purpose=details.purpose,
        reason=details.reason,
        at=at,
        offers=list(details.offers),
    )


def take_over_words(arguments: JsonObject) -> tuple[HumanControlPurpose, str]:
    """The requested Screen purpose and instruction, from the tool arguments."""
    reason, instruction = take_over_asked(arguments)
    return _PURPOSES.get(reason, "manual"), instruction


TAKE_OVER_NAMES = (BROWSER_ASK_USER, *old_names(BROWSER_ASK_USER))


def human_control(database: sqlite3.Connection, task: tasks.Task) -> HumanControlRequest | None:
    """The step the task last asked the user for on the Screen, from its completed Take over call
    alone (never inferred from prose), kept once it carries on so the settled card names it."""
    if (call := screen_hand_overs.asked(database, task.id, TAKE_OVER_NAMES)) is None:
        return None
    try:
        details = take_over_details(json.loads(call.arguments))
        return HumanControlRequest(
            task_id=task.id,
            purpose=details.purpose,
            reason=details.reason,
            offers=list(details.offers),
        )
    except (ValueError, TypeError, KeyError, ValidationError):
        return None


def started_by(database: sqlite3.Connection, task: tasks.Task) -> str | None:
    """The call of a run in the chat a Subagent works for (its top-level task's session) that
    started it, or the Subagent it works under: its cards sit under the reply holding that call.
    None for a top-level task."""
    turn = task
    while turn.parent_id:
        parent = tasks.find(database, turn.parent_id)
        if parent is None:
            return None
        turn = parent
    return None if turn is task else delegating_calls.started_in(database, task, turn.session_id)


def hand_overs(database: sqlite3.Connection, session_id: str) -> list[tasks.Task]:
    """Every Subagent of any of the chat's turns that asked the user to Take over (`human_control`),
    oldest first, whatever its status: each hand-over's card stays where it was asked, drawn
    in place in the transcript."""
    turns = [task for task in tasks.list_tasks(database, session_id) if task.parent_id is None]
    helpers = [
        helper
        for turn in turns
        for helper in tasks.with_subagents(database, turn.id)
        if helper.id != turn.id
    ]
    return sorted(
        (helper for helper in helpers if human_control(database, helper) is not None),
        key=lambda helper: (helper.created_at, helper.id),
    )
