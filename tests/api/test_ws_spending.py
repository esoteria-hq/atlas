"""Recorded task and profile costs never pause requested work at a dollar ceiling."""

from contextlib import closing

from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI


def _earlier_cost(amount: float, task_id: str | None = None) -> None:
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO call_allowances "
            "(id,task_id,amount,status,created_at,actual_usd,settled_at,kind) "
            "VALUES ('earlier-cost',?,0,'billed',0,?,strftime('%s','now'),'model')",
            (task_id, amount),
        )
        database.commit()


def test_a_task_above_five_dollars_can_answer_and_continue(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ask("Which year?", ["2026", "2027"]))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research the renewal")
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["wait_reason"] == "answer"
    _earlier_cost(6, task["id"])
    fake_openai.reply("The 2027 renewal is annual.")

    rpc.submit(session, "2027")

    completed = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert completed["id"] == task["id"]
    assert completed["status"] == "completed"
    assert completed["spent_usd"] > 6
    assert "limit_usd" not in completed


def test_profile_spend_above_one_hundred_dollars_does_not_block_a_new_task(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _earlier_cost(150)
    fake_openai.reply("Research complete.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Research Acme")

    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "completed"
    assert task["spent_usd"] > 0
    assert rpc.call("cost.read", {})["model_billed_usd"] > 150


def test_retired_configured_dollar_caps_do_not_block_work(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths

    paths.config_file().write_text(
        "execution:\n  task_usd: 0.000001\n  profile_day_usd: 0.000001\n"
    )
    fake_openai.reply("Research complete.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Research Acme")

    assert rpc.call("task.list", {"session_id": session})["tasks"][0]["status"] == "completed"
