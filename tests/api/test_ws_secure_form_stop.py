"""Stopping a task or interrupting a chat settles its waiting Secure Form cards."""

from contextlib import closing
from typing import Any

import pytest

from atlas.secure_form_fields import FormRequest
from atlas.store import secure_forms, tasks
from atlas.store import sessions as stored
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import script_browser_step
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

type Json = dict[str, Any]

SIGN_IN = "https://app.acme-widgets.example/login"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)
LOGIN_FORM: Json = {
    "origin": "https://app.acme-widgets.example",
    "reason": "Sign in to Acme",
    "login": True,
    "fields": [
        {"id": "username", "label": "Email", "kind": "username", "target": {"ref": 4}},
        {"id": "password", "label": "Password", "kind": "password", "target": {"ref": 5}},
    ],
}
VALUES = {"username": "dana@acme-widgets.example", "password": "correct-horse-battery-9"}


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)


def _asked(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json, Json]:
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM, call_id="form"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme for me")
    [asked] = [event["payload"]["form"] for event in events if event["type"] == "secure_form.card"]
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    return session, asked, task


@pytest.mark.parametrize("how", ["task.stop", "session.interrupt"])
@pytest.mark.parametrize("uncertain", [False, True])
def test_stopping_ends_a_waiting_secure_form(
    how: str,
    uncertain: bool,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session, asked, task = _asked(fake_openai, rpc)
    if uncertain:
        fake_cloud_computer.times_out_next("/browser/fill-private")
        with pytest.raises(RpcError, match="page may hold"):
            rpc.call("secure_form.submit", {"form_id": asked["id"], "values": VALUES})
        [shown] = rpc.call("secure_form.list", {"session_id": session})["forms"]
        assert shown["state"] == "uncertain"
    rpc.received()

    if how == "session.interrupt":
        assert rpc.call("session.interrupt", {"session_id": session}) == {"status": "interrupted"}
    else:
        assert rpc.call("task.stop", {"task_id": task["id"]}) == {"accepted": True}

    ended = [e["payload"]["form"] for e in rpc.received() if e["type"] == "secure_form.card"]
    assert [(f["id"], f["state"]) for f in ended] == [(asked["id"], "ended")]
    [listed] = rpc.call("secure_form.list", {"session_id": session})["forms"]
    assert listed["state"] == "ended"


def test_task_stop_leaves_forms_of_other_tasks_untouched(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session, asked, task = _asked(fake_openai, rpc)
    with closing(connect()) as database, database:
        message_id = stored.add_message(
            database, session, stored.Message("user", "Other turn"), now=20
        )
        other_task = tasks.begin(
            database,
            session_id=session,
            message_id=message_id,
            instruction="Other turn",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=20,
        )
        other_form = secure_forms.ask(
            database,
            FormRequest.model_validate(LOGIN_FORM),
            session_id=session,
            tool_call_id="other-form",
            task_id=other_task.id,
            now=20,
        )
    rpc.received()

    assert rpc.call("task.stop", {"task_id": task["id"]}) == {"accepted": True}

    ended = [e["payload"]["form"] for e in rpc.received() if e["type"] == "secure_form.card"]
    assert [(f["id"], f["state"]) for f in ended] == [(asked["id"], "ended")]
    by_id = {
        f["id"]: f["state"] for f in rpc.call("secure_form.list", {"session_id": session})["forms"]
    }
    assert by_id == {asked["id"]: "ended", other_form.id: "waiting"}


def test_task_stop_leaves_an_in_flight_secure_form_submission_untouched(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, asked, task = _asked(fake_openai, rpc)
    hold = fake_cloud_computer.private_fill_hold = Hold()
    try:
        submitted = rpc.send("secure_form.submit", {"form_id": asked["id"], "values": VALUES})
        hold.wait_reached()
        rpc.received()

        assert rpc.call("task.stop", {"task_id": task["id"]}) == {"accepted": True}

        ended = [
            e["payload"]["form"]
            for e in rpc.received()
            if e["type"] == "secure_form.card" and e["payload"]["form"]["state"] == "ended"
        ]
        assert ended == []
        [still_uncertain] = rpc.call("secure_form.list", {"session_id": session})["forms"]
        assert still_uncertain["state"] == "uncertain"

        hold.release()
        assert rpc.answer(submitted)["form"]["state"] == "filled"
    finally:
        hold.release()
