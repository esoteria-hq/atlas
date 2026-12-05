"""Typed Task inspection with a bounded durable checklist preview, and a chat's hand-overs: the
Subagents of its turns that asked the user to Take over, with the call that started each."""

import json
import sqlite3

from pydantic import ValidationError

from atlas.api.contracts.campaigns import CampaignView
from atlas.api.contracts.computer import HumanControlPurpose, HumanControlRequest
from atlas.api.contracts.tasks import TaskTodoPageView, TaskView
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
    """The checklist as the rep reads it: an item's note keeps only its sentences for the rep, as
    a step's result does (`shown_summary`); live 2026-10-20 a note named `WriteDocument` and
    `WriteFile`."""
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


# Take over's reason as the wire's purpose, which the desktop words the Screen by.
_PURPOSES: dict[str, HumanControlPurpose] = {
    "auth": "sign-in",
    "captcha": "verification",
    "payment": "manual",
    "other": "manual",
}


def take_over_words(arguments: JsonObject) -> tuple[HumanControlPurpose, str]:
    """The requested Screen purpose and instruction, from the tool arguments."""
    reason, instruction = take_over_asked(arguments)
    return _PURPOSES.get(reason, "manual"), instruction


def human_control(database: sqlite3.Connection, task: tasks.Task) -> HumanControlRequest | None:
    """The step the task last asked the user for on the Screen, from its completed Take over call
    alone (never inferred from prose), kept once it carries on so the settled card names it."""
    names = (BROWSER_ASK_USER, *old_names(BROWSER_ASK_USER))
    if (arguments := screen_hand_overs.asked(database, task.id, names)) is None:
        return None
    try:
        purpose, instruction = take_over_words(json.loads(arguments))
        return HumanControlRequest(task_id=task.id, purpose=purpose, reason=instruction)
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
