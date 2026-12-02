"""A coding job's end that brings nothing new ends the woken turn in silence, as Grok Bot's revival
lets it ("If it is stale, irrelevant, already handled, or a duplicate … just stay silent",
subagent-revival-prompt.ts, line 112): it is not reminded it owes a reply, as a click's wake is,
and the words it ends on alone are not sent for it."""

import pytest

from atlas import paths
from atlas.harness.coding_job_news import WOKEN
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import commit
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_coding_jobs import LAUNCH, RELAY, coding_agent
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, task_note
from tests.fakes.reviewer import blocked, review

ALREADY_TOLD = "I already told them the login fix is done; nothing new to say."


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _allowed_on_its_card(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """A launch Auto Review held, allowed on its card: the job starts under a turn that already
    answered, so its end wakes the chat with a hidden turn. The chat's session and the job's id."""
    review(fake_openai, blocked("Nobody asked for this coding job.", None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": "Nobody asked for it."}
    fake_openai.reply(coding_agent(LAUNCH, "first"))
    fake_openai.reply(coding_agent(retry, "retry"))
    fake_openai.reply("It needs your approval first.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Fix the login loop in our site's repo")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    fake_openai.reply("The coding job has started.")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    rpc.events_until_complete(session_id=session)
    [job] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    return session, job["id"]


def test_a_jobs_end_with_nothing_new_brings_no_message(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _allowed_on_its_card(fake_openai, rpc)
    said = rpc.call("session.history", {"session_id": session})["messages"][-1]["text"]
    asked = len(fake_openai.requests)
    fake_openai.reply(ALREADY_TOLD)

    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed.")
    events = rpc.events_until_complete(session_id=session)

    # One call: its words alone end the turn, with no reminder (`UNSENT_WAKE_REPLY`) that a click's
    # wake owes a reply, which would have made a second.
    woken = fake_openai.requests[asked:]
    assert len(woken) == 1
    assert WOKEN in task_note(woken[0])
    assert not [event for event in events if event["type"] == "message.sent"]
    assert rpc.call("session.history", {"session_id": session})["messages"][-1]["text"] == said
