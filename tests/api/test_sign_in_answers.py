"""The user's answer on a sign-in card carries the work on only while the work still waits on
that card, also when the answer finishes after the cloud computer's fill."""

import base64
import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.store import sessions as stored
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.atlas_goals import make_open_item_check
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import script_browser_step
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.waits import quiet_for, until

type Json = dict[str, Any]

PASSWORD = "correct-horse-battery-9"
USERNAME = "dana@acme-widgets.example"
SIGN_IN = "https://app.acme-widgets.example/login"
LOOKALIKE = "https://acme-widgets.example.attacker.test/login"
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
WORK_FORM: Json = {**LOGIN_FORM, "reason": "Sign in to Acme with your work login"}
LOOKALIKE_FORM: Json = {**WORK_FORM, "origin": "https://acme-widgets.example.attacker.test"}
VALUES = {"username": USERNAME, "password": PASSWORD}


@pytest.fixture(autouse=True)
def vault_and_computer(
    monkeypatch: pytest.MonkeyPatch, fake_cloud_computer: FakeCloudComputer
) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    fake_cloud_computer.page(LOOKALIKE, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    yield


@pytest.fixture
def fill_held(fake_cloud_computer: FakeCloudComputer) -> Iterator[Hold]:
    hold = fake_cloud_computer.private_fill_hold = Hold()
    yield hold
    hold.release()


def _signing_in(body: Json) -> bool:
    return any(tool.get("name") == "RequestUserForm" for tool in body.get("tools", []))


def _task(rpc: Rpc, task_id: str) -> Json:
    [task] = [t for t in rpc.call("task.list", {"task_id": task_id})["tasks"] if t["id"] == task_id]
    return task


def _outputs(request: Json) -> dict[str, Json]:
    return {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(request)
        if item["type"] == "function_call_output"
    }


def _login_card_form(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Acme invoices",
            "instruction": "Download Acme's invoices",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("LeaveLoginCard", {"address": SIGN_IN}, call_id="card"))
    fake_openai.reply("The invoices wait for the Acme sign-in.")
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}), when=_signing_in)
    fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM), when=_signing_in)
    fake_openai.reply("Asked the user to sign in.", when=_signing_in)

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    until(lambda: _task(rpc, task_id)["status"] == "completed")
    [card_id] = {
        _outputs(request)["card"]["login_card"]
        for request in fake_openai.requests
        if "card" in _outputs(request)
    }
    assert rpc.call("task.continue", {"task_id": card_id})["accepted"]
    [form] = until(lambda: rpc.call("execution.get", {"task_id": card_id})["card"]["secure_forms"])
    until(lambda: _task(rpc, card_id)["status"] == "waiting")
    return card_id, form


def test_a_stop_while_a_login_cards_form_fills_holds_once_the_fill_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, fill_held: Hold
) -> None:
    card_id, form = _login_card_form(fake_openai, rpc)
    asked = len(fake_openai.requests)
    submitted = rpc.send("secure_form.submit", {"form_id": form["id"], "values": VALUES})
    fill_held.wait_reached()

    assert rpc.call("task.stop", {"task_id": card_id})["accepted"]
    fill_held.release()
    filled = rpc.answer(submitted)["form"]

    assert filled["state"] == "filled"
    assert _task(rpc, card_id)["status"] == "stopped"
    assert quiet_for(1.0, lambda: _task(rpc, card_id)["status"] != "stopped")
    assert len(fake_openai.requests) == asked


def _chat_form(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM, call_id="form"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme for me")
    [asked] = [event["payload"]["form"] for event in events if event["type"] == "secure_form.card"]
    return session, asked


def _receipt_for(fake_openai: FakeOpenAI) -> str:
    for item in reversed(conversation(fake_openai.requests[-1])):
        if item.get("role") == "user" and str(item["content"]).startswith('{"secure_form"'):
            return json.JSONDecoder().raw_decode(str(item["content"]))[0]["secure_form"]
    raise AssertionError("The run was told no receipt.")


def test_a_forms_late_fill_never_answers_the_form_the_chat_asked_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fill_held: Hold
) -> None:
    session, first = _chat_form(fake_openai, rpc)
    submitted = rpc.send("secure_form.submit", {"form_id": first["id"], "values": VALUES})
    fill_held.wait_reached()
    fake_openai.reply(ToolCall("RequestUserForm", WORK_FORM, call_id="work-form"))
    rpc.submit(session, "Use my work login instead")

    fill_held.release()
    assert rpc.answer(submitted)["form"]["state"] == "filled"

    forms = rpc.call("secure_form.list", {"session_id": session})["forms"]
    [work] = [form for form in forms if form["reason"] == WORK_FORM["reason"]]
    assert work["state"] == "waiting"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "answer")
    fake_openai.reply("Signed in with your work login.")
    rpc.call("secure_form.submit", {"form_id": work["id"], "values": VALUES})
    rpc.events_until_complete(session_id=session)
    assert _receipt_for(fake_openai) == work["id"]


def test_an_allowed_logins_late_fill_never_answers_the_card_the_chat_asked_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fill_held: Hold
) -> None:
    login = {"sites": [SIGN_IN], "username": USERNAME, "password": PASSWORD}
    entry_id = rpc.call("vault.save_login", {"login": login})["id"]
    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "ref": 5},
    ]
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": LOOKALIKE}, call_id="open"))
    fake_openai.reply(ToolCall("FillVaultLogin", {"fields": fields}, call_id="fill"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme with my work login")
    [asked] = [e["payload"]["row"] for e in events if e["type"] == "saved_login.card"]
    allowed = rpc.send("saved_login.allow", {"row_id": asked["id"]})
    fill_held.wait_reached()
    fake_openai.reply(ToolCall("RequestUserForm", LOOKALIKE_FORM, call_id="work-form"))
    rpc.submit(session, "Let me type a different login")

    fill_held.release()
    assert rpc.answer(allowed)["row"]["state"] == "filled"

    [work] = rpc.call("secure_form.list", {"session_id": session})["forms"]
    assert work["state"] == "waiting"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "answer")
    fake_openai.reply("Signed in with the login you typed.")
    rpc.call("secure_form.submit", {"form_id": work["id"], "values": VALUES})
    rpc.events_until_complete(session_id=session)
    assert _receipt_for(fake_openai) == work["id"]


def _add_newer_chat_task(session_id: str) -> None:
    with closing(connect()) as database, database:
        message_id = stored.add_message(
            database, session_id, stored.Message("user", "Background update"), now=10
        )
        tasks.begin(
            database,
            session_id=session_id,
            message_id=message_id,
            instruction="Background update",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=10,
        )


def test_a_trailing_text_step_does_not_invalidate_a_secure_form(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(
        ToolCall("RequestUserForm", LOGIN_FORM, call_id="form"),
        ToolCall("SendToUser", {"content": "Fill in your Acme login above."}),
    )
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme for me")
    [asked] = [event["payload"]["form"] for event in events if event["type"] == "secure_form.card"]

    fake_openai.reply("Signed in.")
    filled = rpc.call("secure_form.submit", {"form_id": asked["id"], "values": VALUES})["form"]
    rpc.events_until_complete(session_id=session)

    assert filled["state"] == "filled"
    assert _receipt_for(fake_openai) == asked["id"]


def test_a_trailing_todo_step_does_not_invalidate_a_saved_login_ask(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    login = {"sites": [SIGN_IN], "username": USERNAME, "password": PASSWORD}
    entry_id = rpc.call("vault.save_login", {"login": login})["id"]
    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "ref": 5},
    ]
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": LOOKALIKE}, call_id="open"))
    fake_openai.reply(
        ToolCall("FillVaultLogin", {"fields": fields}, call_id="fill"),
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "sign-in", "text": "Sign in to Acme", "status": "in_progress"}],
            },
        ),
    )
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme with my work login")
    [asked] = [e["payload"]["row"] for e in events if e["type"] == "saved_login.card"]

    fake_openai.reply("Filled your saved login.")
    allowed = rpc.call("saved_login.allow", {"row_id": asked["id"]})["row"]
    rpc.events_until_complete(session_id=session)

    assert allowed["state"] == "filled"


def test_a_secure_form_from_a_non_current_chat_task_is_refused_and_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, form = _chat_form(fake_openai, rpc)
    _add_newer_chat_task(session)

    with pytest.raises(RpcError):
        rpc.call("secure_form.submit", {"form_id": form["id"], "values": VALUES})

    [listed] = rpc.call("secure_form.list", {"session_id": session})["forms"]
    assert listed["state"] == "ended"
    assert not [r for r in fake_cloud_computer.requests if r.path == "/browser/fill-private"]


def test_a_saved_login_ask_from_a_non_current_chat_task_is_refused_and_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    login = {"sites": [SIGN_IN], "username": USERNAME, "password": PASSWORD}
    entry_id = rpc.call("vault.save_login", {"login": login})["id"]
    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "ref": 5},
    ]
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": LOOKALIKE}, call_id="open"))
    fake_openai.reply(ToolCall("FillVaultLogin", {"fields": fields}, call_id="fill"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme with my work login")
    [asked] = [e["payload"]["row"] for e in events if e["type"] == "saved_login.card"]
    _add_newer_chat_task(session)

    with pytest.raises(RpcError):
        rpc.call("saved_login.allow", {"row_id": asked["id"]})

    [listed] = rpc.call("saved_login.list", {"session_id": session})["rows"]
    assert listed["state"] == "ended"
    assert not [r for r in fake_cloud_computer.requests if r.path == "/browser/fill-private"]
