"""Continue on a run of a stopped routine: refused for its other runs, accepted for the run that
stopped its own routine by closing the Open item it served, which that Stop lets go on."""

from dataclasses import replace

from atlas.store import open_item_routines, open_items, tasks
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import NOW, asked, run_of, scheduled_from


def test_continue_carries_on_the_run_that_closed_its_routines_item(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with connect() as database:
        asking = asked(database, "Follow Acme's contract")
        item = open_items.add(
            database,
            {
                "goal_key": "acme-contract",
                "text": "Get Acme's signed contract.",
                "done_when": "The signed contract is in.",
                "next": "Look for the contract.",
                "waiting_on": "them",
                "check_at": NOW + 3600,
            },
            evidence="The user asked Atlas to follow it.",
            task_id=asking.id,
            now=NOW,
        )
        follow_up = scheduled_from(database, asking)
        open_item_routines.tie(database, item.id, follow_up.id, NOW)
        runs = [run_of(database, follow_up, check=True) for _ in range(2)]
        for number, run in enumerate(runs):
            database.execute(
                "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)",
                (follow_up.id, run.id, NOW, f"manual:{number}"),
            )
        closing_run, other = runs
        open_item_routines.stop_for(database, replace(item, status="dropped"), closing_run, NOW + 1)
        tasks.finish(database, closing_run, "failed", now=NOW + 2, result="Lost the mailbox.")

    assert rpc.call("task.continue", {"task_id": other.id}) == {"accepted": False}
    fake_openai.reply("Closed it.")
    assert rpc.call("task.continue", {"task_id": closing_run.id}) == {"accepted": True}
