"""Truncating a chat before a message validates and checks pause state before mutating cards,
comebacks, or waiting tasks, and stops truncated asks cleanly without an 'instead' note."""

import base64
import json
from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.secure_form_fields import FormRequest
from atlas.store import (
    approvals,
    next_checks,
    secret_requests,
    secure_forms,
    tasks,
)
from atlas.store import sessions as stored
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import script_browser_step
from tests.api.widgets import ask
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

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


@pytest.fixture(autouse=True)
def vault_and_computer(
    monkeypatch: pytest.MonkeyPatch, fake_cloud_computer: FakeCloudComputer
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)


def _seed_waiting_comeback(
    session_id: str, message_id: int, *, now: float = 50.0, ready: bool = True
) -> tasks.Task:
    with closing(connect()) as database, database:
        comeback_task = tasks.begin(
            database,
            session_id=session_id,
            message_id=message_id,
            instruction="Check the open item",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json,origin_kind,admitted,stage,task_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,1,'admitted',?)",
            (
                "obs-comeback-1",
                next_checks.SOURCE,
                "open-items",
                "item-1",
                "v1",
                now,
                now,
                json.dumps({"item": "item-1", "check_at": now}),
                "internal",
                comeback_task.id,
            ),
        )
        if ready:
            tasks.requeue(database, comeback_task, now=now)
        return comeback_task


def _seed_waiting_cards(
    session_id: str, task_id: str, *, now: float = 60.0
) -> tuple[str, str, str]:
    with closing(connect()) as database, database:
        secret = secret_requests.ask(
            database,
            session_id=session_id,
            tool_call_id="secret-1",
            task_id=task_id,
            name="ACME_TOKEN",
            label="Acme token",
            description="For Acme API calls",
            now=now,
        )
        form = secure_forms.ask(
            database,
            FormRequest.model_validate(LOGIN_FORM),
            session_id=session_id,
            tool_call_id="form-1",
            task_id=task_id,
            now=now,
        )
        card = approvals.create_card(
            database,
            session_id=session_id,
            tool_call_id="approval-1",
            connection_id=None,
            account="",
            kind="mac_app.use",
            payload={"app": "Notes"},
            summary="Use Notes on Mac",
            now=now,
        )
        return secret.id, form.id, card.id


def _user_prompts(fake_openai: FakeOpenAI) -> list[str]:
    return [
        str(item["content"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("role") == "user"
    ]


@pytest.mark.parametrize("bad_target", ["missing", "assistant"])
def test_invalid_truncate_before_message_id_leaves_waiting_cards_comebacks_and_task_untouched(
    bad_target: str, fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("First reply.")
    rpc.submit(session, "First question")
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [assistant_msg] = [m for m in history if m["role"] == "atlas"]

    now = clock().timestamp()
    comeback = _seed_waiting_comeback(session, assistant_msg["id"], now=now, ready=False)

    fake_openai.reply(ask("Which quarter?", ["Q1", "Q2"]))
    rpc.submit(session, "Check the numbers")
    with closing(connect()) as database:
        tasks.requeue(database, comeback, now=clock().timestamp())
        seeded_comeback = tasks.find(database, comeback.id)
        assert seeded_comeback is not None and seeded_comeback.status == "ready"
    [waiting_task] = [
        t
        for t in rpc.call("task.list", {"session_id": session})["tasks"]
        if t["status"] == "waiting"
    ]
    question_id = rpc.call("task.questions", {"task_id": waiting_task["id"]})["question_id"]
    assert question_id is not None
    secret_id, form_id, card_id = _seed_waiting_cards(
        session, waiting_task["id"], now=clock().timestamp()
    )

    bad_id = 999999 if bad_target == "missing" else assistant_msg["id"]
    with pytest.raises(RpcError) as exc_info:
        rpc.call(
            "prompt.submit",
            {
                "session_id": session,
                "text": "Edited prompt",
                "truncate_before_message_id": bad_id,
                "confirm_truncate": True,
            },
        )
    assert exc_info.value.code == RpcErrorCode.INVALID_PARAMS

    with closing(connect()) as database:
        still_waiting = tasks.find(database, waiting_task["id"])
        assert still_waiting is not None
        assert (still_waiting.status, still_waiting.wait_reason) == ("waiting", "answer")
        still_comeback = tasks.find(database, comeback.id)
        assert still_comeback is not None and still_comeback.status == "ready"
        still_secret = secret_requests.find(database, secret_id)
        assert still_secret is not None and still_secret.state == "waiting"
        still_form = secure_forms.find(database, form_id)
        assert still_form is not None and still_form.state == "waiting"
        still_card = approvals.find_card(database, card_id)
        assert still_card is not None and still_card.status == "pending"
    assert rpc.call("task.questions", {"task_id": waiting_task["id"]})["question_id"] == question_id


@pytest.mark.parametrize("card_kind", ["question", "secure_form"])
def test_valid_truncate_before_earlier_message_settles_later_waiting_card_without_instead_note(
    card_kind: str, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("First reply.")
    rpc.submit(session, "First message")
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [first_msg] = [m for m in history if m["role"] == "rep"]

    if card_kind == "question":
        fake_openai.reply(ask("Which quarter?", ["Q1", "Q2"]))
        rpc.submit(session, "Second message")
        form_id = None
    else:
        script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
        fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM, call_id="form"))
        events = rpc.submit(session, "Sign in to Acme")
        [asked] = [e["payload"]["form"] for e in events if e["type"] == "secure_form.card"]
        form_id = asked["id"]

    [waiting_task] = [
        t
        for t in rpc.call("task.list", {"session_id": session})["tasks"]
        if t["status"] == "waiting"
    ]

    fake_openai.reply("Fresh answer to edited first message.")
    rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": "Edited first message",
            "truncate_before_message_id": first_msg["id"],
            "confirm_truncate": True,
        },
    )
    events = rpc.events_until_complete(session_id=session)
    assert events[-1]["payload"]["text"] == "Fresh answer to edited first message."

    with closing(connect()) as database:
        truncated_task = tasks.find(database, waiting_task["id"])
        assert truncated_task is not None and truncated_task.status == "stopped"
        current_task = tasks.current(database, session)
        assert current_task is not None
        assert current_task.id != waiting_task["id"]
        assert current_task.status == "completed"
        if form_id is not None:
            settled_form = secure_forms.find(database, form_id)
            assert settled_form is not None and settled_form.state == "ended"
    assert rpc.call("task.questions", {"task_id": waiting_task["id"]})["questions"] == []

    prompts = "\n".join(_user_prompts(fake_openai))
    assert "Edited first message" in prompts
    assert "replied in chat instead" not in prompts
    assert "wrote in the chat instead" not in prompts


def test_paused_task_with_valid_truncate_raises_session_busy_without_cutting_comebacks_or_cards(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("First reply.")
    rpc.submit(session, "First message")
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [first_msg] = [m for m in history if m["role"] == "rep"]

    now = clock().timestamp()
    comeback = _seed_waiting_comeback(session, first_msg["id"], now=now, ready=False)
    with closing(connect()) as database, database:
        msg_id = stored.add_message(
            database, session, stored.Message("user", "Paused turn"), now=now
        )
        paused = tasks.begin(
            database,
            session_id=session,
            message_id=msg_id,
            instruction="Paused turn",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=now,
        )
        tasks.finish(database, paused, "waiting", now=now, wait_reason="reconciliation")
        tasks.requeue(database, comeback, now=now)
    secret_id, form_id, card_id = _seed_waiting_cards(session, paused.id, now=now)

    with pytest.raises(RpcError) as exc_info:
        rpc.call(
            "prompt.submit",
            {
                "session_id": session,
                "text": "Edited first message",
                "truncate_before_message_id": first_msg["id"],
                "confirm_truncate": True,
            },
        )
    assert exc_info.value.code == RpcErrorCode.SESSION_BUSY

    with closing(connect()) as database:
        still_paused = tasks.find(database, paused.id)
        assert still_paused is not None
        assert (still_paused.status, still_paused.wait_reason) == ("waiting", "reconciliation")
        still_comeback = tasks.find(database, comeback.id)
        assert still_comeback is not None and still_comeback.status == "ready"
        still_secret = secret_requests.find(database, secret_id)
        assert still_secret is not None and still_secret.state == "waiting"
        still_form = secure_forms.find(database, form_id)
        assert still_form is not None and still_form.state == "waiting"
        still_card = approvals.find_card(database, card_id)
        assert still_card is not None and still_card.status == "pending"
