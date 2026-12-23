"""Recover and withdraw only the current Compose press's pending approval."""

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_compose_questions import WHICH_PRIYA
from tests.api.test_ws_named_controls import APP, BEFORE, PRESS, request_grant
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import blocked, review


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


@pytest.mark.parametrize("method", ["task.stop", "session.interrupt"])
@pytest.mark.parametrize("pending", ["app", "explicit", "review"])
def test_stop_withdraws_the_card_of_this_voice_press(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
    pending: str,
    method: str,
) -> None:
    if pending == "review":
        monkeypatch.delenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", raising=False)
        review(fake_openai, blocked("Review this change.", None))
    else:
        monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")

    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        accepted = rpc.call("compose.submit", PRESS)
        session = accepted["session_id"]
        listed = mac.next_ask()
        assert listed["method"] == "apps.list"
        mac.answer(listed, {"apps": [APP]})
        card = card_of(rpc.events_until_complete())
        assert card["kind"] == "mac_app.use"
        wait_for_click = pending != "app"
        if wait_for_click:
            decide(rpc, card, "approve")
            read = mac.next_ask()
            assert read["method"] == "apps.state"
            mac.answer(read, BEFORE)
            card = card_of(rpc.events_until_complete())
            assert card["body"]["resumes_voice_click"]

        tasks = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
        [root] = [task for task in tasks if task["parent_id"] is None]
        assert not root["superseded"] and not root["stop_requested"]
        assert (root["status"], root["wait_reason"]) == ("waiting", "approval")
        step = root["steps"][-1]
        assert step["name"] == ("ClickInComputerApp" if wait_for_click else "ReadComputerAppState")
        assert step["call_id"].startswith("named_control_")
        assert root["compose_message_id"] == accepted["message_id"]
        assert root["pending_approval_ids"] == [card["id"]]

        if method == "task.stop":
            assert rpc.call(method, {"task_id": root["id"]}) == {"accepted": True}
        else:
            assert rpc.call(method, {"session_id": session}) == {"status": "interrupted"}
        [ended] = rpc.call("task.list", {"task_id": root["id"]})["tasks"]
        assert ended["status"] == "stopped" and not ended.get("pending_approval_ids")
        recent = rpc.call("approval.list", {"include_recent": True})["cards"]
        [withdrawn] = [entry for entry in recent if entry["id"] == card["id"]]
        assert withdrawn["status"] == "dismissed"
        with pytest.raises(RpcError):
            decide(rpc, card, "approve")
        with pytest.raises(RpcError):
            rpc.call("approval.bring_back", {"approval_id": card["id"]})
        assert mac.asks_nothing_for(0.1)


def test_compose_recovery_tracks_the_press_answering_a_question(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("AskUserQuestion", WHICH_PRIYA, call_id="ask-1"))
    fake_openai.reply("Thursday works for me.")
    first = rpc.call("compose.submit", {"instruction": "Reply to Priya", "screen": {}})
    rpc.events_until_complete()
    next_press = rpc.call("compose.submit", {"instruction": "Thursday's call", "screen": {}})
    rpc.events_until_complete()
    [task] = rpc.call("task.list", {"session_id": first["session_id"]})["tasks"]
    assert first["message_id"] != next_press["message_id"]
    assert task["compose_message_id"] == next_press["message_id"]


def test_chat_task_keeps_its_original_fields(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Hello.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Hello")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert "compose_message_id" not in task and "pending_approval_ids" not in task


def test_reused_compose_session_does_not_mix_pending_grants(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        first = request_grant(mac, rpc)
        second = request_grant(mac, rpc)
        assert first["session_id"] == second["session_id"] and first["id"] != second["id"]
        [root] = rpc.call("task.list", {"session_id": second["session_id"], "latest": True})[
            "tasks"
        ]
        assert root["pending_approval_ids"] == [second["id"]]
