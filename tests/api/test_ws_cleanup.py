"""Deleting tasks revokes delegated work and leaves other conversation tasks intact."""

import time

from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent


def test_deleting_an_active_task_stops_descendants_and_removes_only_its_history(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply("Earlier answer.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Earlier request")
    earlier = rpc.call("task.list")["tasks"][0]
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Analyze"},
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(child, "Obsolete answer", when=lambda r: "Your assignment:" in prompt_sent(r))
    rpc.submit(session, "Delegate analysis")
    child.wait_reached()
    listing = rpc.call("task.list")["tasks"]
    parent = next(t for t in listing if t["parent_id"] is None and t["id"] != earlier["id"])
    assert rpc.call("task.delete", {"task_id": parent["id"]})["accepted"]
    child.release()
    time.sleep(0.1)
    assert [t["id"] for t in rpc.call("task.list")["tasks"]] == [earlier["id"]]
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history] == ["Earlier request", "Earlier answer."]
    deleted = {t["id"] for t in listing if t["id"] != earlier["id"]}
    requests = [r for r in fake_cloud_computer.requests if r.path == "/tasks/delete"]
    assert {r.body["task_id"] for r in requests} == deleted


def test_deleting_a_running_session_stops_it_and_does_not_recover_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Late answer.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme"})
    hold.wait_reached()
    rpc.call("session.delete", {"session_id": session})
    hold.release()
    time.sleep(0.1)
    assert rpc.call("task.list")["tasks"] == []
    assert rpc.call("session.list")["sessions"] == []


def test_retiring_a_stopped_profile_disables_routines_and_prevents_task_recovery(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.api.app import create_app
    from atlas.cli import main
    from tests.api.rep_client import rep_client

    fake_openai.reply(ask("Which account?", ["Acme", "Globex"]))
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Research the account")
        routine = rpc.call(
            "routine.save",
            {
                "name": "Future research",
                "instruction": "Research Acme",
                "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
            },
        )["routine"]
        task = rpc.call("task.list")["tasks"][0]
        assert task["status"] == "waiting"
    main(["retire"])
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        current = rpc.call("task.list")["tasks"][0]
        assert current["id"] == task["id"]
        assert current["status"] == "stopped"
        assert current["stop_requested"] is True
        saved = rpc.call("routine.list")["routines"]
        assert next(r for r in saved if r["id"] == routine["id"])["enabled"] is False
        time.sleep(0.6)
        assert len(fake_openai.requests) == 1
