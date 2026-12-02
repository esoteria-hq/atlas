"""Focused visible execution cards acknowledge only their own durable notifications."""

from tests.api.atlas_goals import make_atlas_goal, make_open_item_check
from tests.api.rpc import Rpc
from tests.api.test_routine_cards import wait_for_card
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_multiple_visible_cards_acknowledge_their_notices_without_hiding_unseen_work(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    owners: list[str] = []
    for number in range(3):
        routine = rpc.call(
            "routine.save",
            {
                "name": f"Renewals {number}",
                "instruction": f"Review renewal group {number}",
                "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
            },
        )["routine"]
        make_atlas_goal(routine["id"])
        make_open_item_check(routine["id"])
        fake_openai.reply(
            ToolCall(
                "PublishResultCard",
                {
                    "title": f"Renewal group {number} is stuck",
                    "text": "Atlas couldn't read the renewal dates.",
                    "category": "answer",
                    "reason": "Keeps the renewals on time.",
                    "stuck_reason": "The renewal sheet can't be read.",
                    "stuck_fix": "try_again",
                },
            )
        )
        task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
        wait_for_card(rpc, task_id, "waiting")
        owners.append(task_id)
    assert len(set(owners)) == 3
    notices = rpc.call(
        "notification.claim", {"device_id": "mac", "viewing_execution_ids": owners[:2]}
    )["notifications"]
    assert [notice["execution_id"] for notice in notices] == owners[2:]
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
