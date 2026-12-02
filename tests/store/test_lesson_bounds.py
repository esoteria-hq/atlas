"""Which cards a lesson may never rest on (`store.lesson_bounds`): one whose starting change the
Decision model was sure is a buyer's, about money or something the user asked to watch, one on an
Open item the user's own work opened, and one on an Open item with a deadline. A marginal card
(a podcast invitation the model scored low on all of them) may."""

import json
from contextlib import closing

from atlas.store import (
    action_reviews,
    cards_log,
    execution_cards,
    lesson_bounds,
    open_items,
    wake_up_rows,
)
from atlas.store.db import connect, transaction
from tests.store.cards_log_records import DAY, NOW, draft, users_chat, wake_up

SURE = 0.7


def scored(task_id: str, scores: dict[str, float]) -> None:
    """The Decision model's scores for the change that started `task_id`'s work."""
    with closing(connect()) as database, transaction(database):
        row = wake_up_rows.first_of(database, task_id)
        assert row is not None
        database.execute(
            "INSERT INTO ambient_decisions(observation_id,decided_at,woke,scores_json,item_id,"
            "model) VALUES(?,?,1,?,NULL,'decider')",
            (row.id, NOW, json.dumps(scores)),
        )


def on_item(task_id: str, *, by: str, deadline: float | None = None) -> None:
    """`task_id`'s card on an Open item the work of `by` (a task id) opened."""
    with closing(connect()) as database, transaction(database):
        values: dict[str, object] = {
            "goal_key": f"goal-{task_id}",
            "text": f"Dana's pilot ({task_id}).",
            "done_when": "The pilot is signed or dropped.",
            "next": "Check for Dana's reply.",
            "waiting_on": "them",
            "check_at": NOW + DAY,
        }
        if deadline is not None:
            values["deadline"] = deadline
        item = open_items.add(database, values, evidence="Dana wrote.", task_id=by, now=NOW)
        execution_cards.belong(database, task_id, item.id)


def never() -> dict[str, lesson_bounds.Never]:
    with closing(connect()) as database:
        lines = cards_log.lines(database, NOW - DAY, NOW + DAY)
        return lesson_bounds.never(database, lines, sure=SURE)


def test_a_buyers_or_moneys_card_is_never_a_lesson_and_a_marginal_one_may_be() -> None:
    buyer, money, marginal = (wake_up(thread) for thread in ("dana-1", "invoice-1", "podcast-1"))
    scored(buyer, {"buyer": 0.9, "money": 0.1})
    scored(money, {"buyer": 0.2, "money": SURE})
    scored(marginal, {"buyer": 0.3, "money": 0.2, "asked_to_watch": 0.1})
    cards = {name: draft(task) for name, task in (("buyer", buyer), ("money", money))}
    podcast = draft(marginal)

    found = never()

    assert found.get(cards["buyer"]) == "buyer"
    assert found.get(cards["money"]) == "money"
    assert podcast not in found


def test_a_card_on_an_item_the_user_asked_to_watch_or_with_a_deadline_is_never_a_lesson() -> None:
    chat_card = users_chat()
    with closing(connect()) as database:
        chat_task = action_reviews.task_for(database, chat_card)
        assert chat_task is not None
    watched, due, own = (wake_up(thread) for thread in ("watch-1", "due-1", "own-1"))
    on_item(watched, by=chat_task.id)
    on_item(due, by=due, deadline=NOW + 2 * DAY)
    on_item(own, by=own)
    cards = {task: draft(task) for task in (watched, due, own)}

    found = never()

    assert found.get(cards[watched]) == "watched"
    assert found.get(cards[due]) == "deadline"
    assert cards[own] not in found
