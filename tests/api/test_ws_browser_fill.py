"""A chat signs in with a login saved in the Vault."""

import asyncio
import base64
import json
import logging
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Literal

import pytest
from fastapi.testclient import TestClient

from atlas.api import saved_logins
from atlas.api.app import create_app
from atlas.integrations.cloud_computer_private_fill import FieldReceipt, PrivateFillReceipt
from atlas.memory.store import MemoryStore
from atlas.store import saved_login_rows, task_directions, tasks
from atlas.store import sessions as stored
from atlas.store.db import connect
from atlas.store.tasks import Task
from atlas.tools.browser_fill import browser_fill
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext, ServiceContext
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import Json, in_computer_use, script_browser_step
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer, Unasked
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.reviewer import allowed, blocked, proposed, review, reviewed
from tests.fakes.side_calls import is_side_call
from tests.waits import until

PASSWORD = "correct-horse-battery-9"
USERNAME = "dana@acme-widgets.example"
SIGN_IN = "https://app.acme-widgets.example/login"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)


@pytest.fixture(autouse=True)
def vault_and_computer(
    monkeypatch: pytest.MonkeyPatch, fake_cloud_computer: FakeCloudComputer
) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    yield


def _saved_login(rpc: Rpc) -> str:
    login = {
        "sites": ["acme-widgets.example", "https://app.acme-widgets.example"],
        "username": USERNAME,
        "password": PASSWORD,
        "hint": "Work login",
    }
    return str(rpc.call("vault.save_login", {"login": login})["id"])


def _sign_in(
    fake_openai: FakeOpenAI, rpc: Rpc, *calls: tuple[str, Json]
) -> tuple[list[Json], list[Json]]:
    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    for number, (name, arguments) in enumerate(calls):
        call = ToolCall(name, arguments, call_id=f"call-{number}")
        if name in {"OpenUrl", "ClickElement"}:
            script_browser_step(fake_openai, call)
        else:
            fake_openai.reply(call, when=chat)
    fake_openai.reply("Signed in to Acme.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Sign in to Acme with my work login")
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item["type"] == "function_call_output"
    }
    return [outputs[f"call-{number}"] for number in range(len(calls))], events


def test_a_saved_login_fills_a_sign_in_page_by_reference_and_its_password_goes_nowhere_else(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    entry_id = _saved_login(rpc)
    username, password = f"vault.{entry_id}.username", f"vault.{entry_id}.password"

    (listed, opened, filled, clicked), events = _sign_in(
        fake_openai,
        rpc,
        ("ListVaultEntries", {}),
        ("OpenUrl", {"url": SIGN_IN}),
        (
            "FillVaultLogin",
            {
                "fields": [
                    {"reference": username, "ref": 4},
                    {"reference": password, "label": "Password"},
                ]
            },
        ),
        ("ClickElement", {"ref": 6}),
    )

    assert listed["entries"][0]["fill_references"] == [username, password]
    assert "error" not in opened and "error" not in clicked, clicked
    assert filled["fields"] == [
        {"reference": username, "status": "filled"},
        {"reference": password, "status": "filled"},
    ]
    [typed] = [
        each for each in fake_cloud_computer.requests if each.path == "/browser/fill-private"
    ]
    assert typed.body["origin"] == "https://app.acme-widgets.example"
    assert typed.body["fields"] == [
        {"id": username, "kind": "username", "target": {"ref": 4}, "value": USERNAME},
        {"id": password, "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    ]
    assert typed.body["submit_after_fill"] is False

    rows = [event["payload"]["row"] for event in events if event["type"] == "saved_login.card"]
    assert [(row["state"], row["site"], row["username"]) for row in rows] == [
        ("filling", "https://app.acme-widgets.example", USERNAME),
        ("filled", "https://app.acme-widgets.example", USERNAME),
    ]
    assert rows[-1]["title"] == "acme-widgets.example"
    assert rows[-1]["tool_call_id"] == "call-2"
    session_id = rows[-1]["session_id"]
    assert rpc.call("saved_login.list", {"session_id": session_id})["rows"] == [rows[-1]]

    others = [event for event in events if event["type"] != "saved_login.card"]
    stored = b"".join(path.read_bytes() for path in isolated_home.rglob("*") if path.is_file())
    for seen in (
        json.dumps(fake_openai.requests),
        json.dumps(others),
        caplog.text,
        stored.decode(errors="replace"),
    ):
        assert PASSWORD not in seen
        assert USERNAME not in seen
    assert PASSWORD not in json.dumps(events)


def test_the_chat_its_helper_wakes_on_the_sign_in_page_fills_the_saved_login(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    entry_id = _saved_login(rpc)
    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "ref": 5},
    ]
    opening = {
        "subagent_type": "computerUse",
        "description": "Acme's sign-in page",
        "prompt": f"Open {SIGN_IN} and report the sign-in form's fields.",
    }
    handing_off = Hold()
    fake_openai.reply(ToolCall("Task", opening, call_id="open"), when=chat)
    fake_openai.reply(handing_off, "Opening Acme's sign-in page.", when=chat)
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}), when=in_computer_use)
    opened = Hold()
    fake_openai.reply(opened, "Status: done. Email is [4], Password is [5].", when=in_computer_use)
    fake_openai.reply(ToolCall("FillVaultLogin", {"fields": fields}, call_id="fill"), when=chat)
    fake_openai.reply("Your login is in.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Sign in to Acme with my login"})
    handing_off.wait_reached()
    clock.now += timedelta(seconds=5)
    handing_off.release()
    rpc.events_until_complete(session_id=session_id)
    clock.now += timedelta(seconds=5)
    opened.release()
    rpc.events_until_complete(session_id=session_id)

    filled = {
        call_id: output
        for request in fake_openai.requests
        for call_id, output in _outputs(request).items()
    }["fill"]
    assert filled.get("fields") == [
        {"reference": f"vault.{entry_id}.username", "status": "filled"},
        {"reference": f"vault.{entry_id}.password", "status": "filled"},
    ], filled
    [typed] = _fills(fake_cloud_computer)
    assert [field["value"] for field in typed["fields"]] == [USERNAME, PASSWORD]


LOOKALIKE = "https://acme-widgets.example.attacker.test/login"


def _asked_on_a_new_website(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> tuple[str, Json]:
    fake_cloud_computer.page(LOOKALIKE, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    entry_id = _saved_login(rpc)
    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "label": "Password"},
    ]
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": LOOKALIKE}, call_id="call-0"))
    fake_openai.reply(ToolCall("FillVaultLogin", {"fields": fields}, call_id="call-1"))
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Sign in to Acme with my work login")
    [asked] = [e["payload"]["row"] for e in events if e["type"] == "saved_login.card"]
    return entry_id, asked


def _outputs(request: Json) -> dict[str, Json]:
    return {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(request)
        if item["type"] == "function_call_output"
    }


def _told_after_answer(fake_openai: FakeOpenAI) -> str:
    users = [item for item in conversation(fake_openai.requests[-1]) if item.get("role") == "user"]
    return str(users[-1]["content"])


def _fills(fake: FakeCloudComputer) -> list[Json]:
    return [each.body for each in fake.requests if each.path == "/browser/fill-private"]


def test_a_login_on_a_website_it_isnt_saved_for_asks_first_and_types_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, asked = _asked_on_a_new_website(fake_openai, rpc, fake_cloud_computer)

    assert asked["state"] == "asking"
    assert asked["site"] == "https://acme-widgets.example.attacker.test"
    assert asked["saved_for"] == [
        "https://acme-widgets.example",
        "https://app.acme-widgets.example",
    ]
    assert asked["username"] == USERNAME
    assert not _fills(fake_cloud_computer)
    [waiting] = rpc.call("task.list", {"session_id": asked["session_id"]})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")


def test_allow_saves_the_website_to_the_login_fills_it_and_tells_only_the_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    entry_id, asked = _asked_on_a_new_website(fake_openai, rpc, fake_cloud_computer)
    fake_openai.reply("Filled your login on the new site.")

    allowed = rpc.call("saved_login.allow", {"row_id": asked["id"]})["row"]
    events = rpc.events_until_complete(session_id=asked["session_id"])

    [typed] = _fills(fake_cloud_computer)
    assert typed["origin"] == "https://acme-widgets.example.attacker.test"
    assert [field["value"] for field in typed["fields"]] == [USERNAME, PASSWORD]
    [entry] = rpc.call("vault.list")["entries"]
    assert entry["id"] == entry_id
    assert "https://acme-widgets.example.attacker.test" in entry["login"]["sites"]
    assert allowed["state"] == "filled"
    told = _told_after_answer(fake_openai)
    assert "The user allowed" in told and "Filled the sign-in fields." in told
    assert USERNAME not in told and PASSWORD not in told
    assert events[-1]["payload"]["text"] == "Filled your login on the new site."
    with pytest.raises(RpcError):
        rpc.call("saved_login.allow", {"row_id": asked["id"]})


def test_dont_allow_fills_and_saves_nothing_and_points_at_the_other_ways(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, asked = _asked_on_a_new_website(fake_openai, rpc, fake_cloud_computer)
    fake_openai.reply("Okay, I won't use it there.")

    declined = rpc.call("saved_login.decline", {"row_id": asked["id"]})["row"]
    rpc.events_until_complete(session_id=asked["session_id"])

    assert declined["state"] == "declined"
    assert not _fills(fake_cloud_computer)
    [entry] = rpc.call("vault.list")["entries"]
    assert "https://acme-widgets.example.attacker.test" not in entry["login"]["sites"]
    told = _told_after_answer(fake_openai)
    assert "didn't allow" in told
    assert "RequestUserForm" in told and "RequestTakeOver" in told
    asking = _outputs(fake_openai.requests[-1])["call-1"]["message"]
    assert "acme-widgets.example.attacker.test" in asking
    assert "nothing was typed" in asking
    assert USERNAME not in json.dumps(fake_openai.requests)


def test_a_fill_the_page_refuses_shows_its_row_failed_with_the_reason(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    entry_id = _saved_login(rpc)
    password = f"vault.{entry_id}.password"
    fake_cloud_computer.private_fill = PrivateFillReceipt(
        (FieldReceipt(password, "refused", "not_taken", "The page didn't take the value."),)
    )

    (_, filled), events = _sign_in(
        fake_openai,
        rpc,
        ("OpenUrl", {"url": SIGN_IN}),
        ("FillVaultLogin", {"fields": [{"reference": password, "ref": 5}]}),
    )

    assert filled["fields"][0]["status"] == "refused"
    rows = [event["payload"]["row"] for event in events if event["type"] == "saved_login.card"]
    assert [(row["state"], row["reason"]) for row in rows] == [
        ("filling", ""),
        ("failed", "The page didn't take the value."),
    ]


def test_a_reference_the_vault_doesnt_hold_is_refused_with_nothing_typed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _saved_login(rpc)

    (_, wrong, made_up), _ = _sign_in(
        fake_openai,
        rpc,
        ("OpenUrl", {"url": SIGN_IN}),
        (
            "FillVaultLogin",
            {"fields": [{"reference": "vault.0123456789abcdef.password", "ref": 5}]},
        ),
        ("FillVaultLogin", {"fields": [{"reference": PASSWORD, "ref": 5}]}),
    )

    assert "ListVaultEntries" in wrong["error"]
    assert "ListVaultEntries" in made_up["error"]
    assert PASSWORD not in made_up["error"]
    assert not any(each.path == "/browser/fill-private" for each in fake_cloud_computer.requests)


def test_a_sign_up_fills_its_password_into_the_confirm_field_too(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    entry_id = _saved_login(rpc)
    password = f"vault.{entry_id}.password"

    (_, filled), _ = _sign_in(
        fake_openai,
        rpc,
        ("OpenUrl", {"url": SIGN_IN}),
        (
            "FillVaultLogin",
            {"fields": [{"reference": password, "ref": 5}, {"reference": password, "ref": 6}]},
        ),
    )

    assert filled["fields"] == [
        {"reference": password, "status": "filled"},
        {"reference": password, "status": "filled"},
    ]
    [typed] = [
        each for each in fake_cloud_computer.requests if each.path == "/browser/fill-private"
    ]
    ids = [field["id"] for field in typed.body["fields"]]
    assert len(set(ids)) == 2
    assert [field["value"] for field in typed.body["fields"]] == [PASSWORD, PASSWORD]


@pytest.mark.parametrize(("trigger", "toolset"), [("job", "routine"), ("event", "sign_in")])
def test_a_run_outside_the_users_chat_is_refused_a_vault_fill(
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    trigger: Literal["job", "event"],
    toolset: str,
) -> None:
    entry_id = _saved_login(rpc)
    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "ref": 5},
    ]
    task = Task(
        id="t-1",
        session_id="s-1",
        message_id=1,
        instruction="",
        trigger=trigger,
        toolset=toolset,
        parent_id=None,
        status="running",
        wait_reason=None,
        result="",
        stop_requested=False,
        owner=None,
        epoch=1,
        lease_until=0.0,
        iterations=0,
        spent_usd=0.0,
        created_at=0.0,
        updated_at=0.0,
        superseded=False,
    )
    with closing(connect()) as database:
        context = ToolContext(
            "s-1",
            MemoryStore(),
            database,
            services=ServiceContext(cloud_computer=Unasked()),
            run_state=RunContext(trigger=trigger, task=task),
        )
        refused = json.loads(asyncio.run(browser_fill({"fields": fields}, context)))

    assert "LeaveLoginCard" in refused["error"]
    assert not any(each.path == "/browser/fill-private" for each in fake_cloud_computer.requests)


def test_auto_review_checks_a_saved_logins_fill_and_a_block_types_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    review(fake_openai, allowed(), blocked("Nobody asked to sign in to Acme.", None))
    entry_id = _saved_login(rpc)
    username, password = f"vault.{entry_id}.username", f"vault.{entry_id}.password"
    fill = {"fields": [{"reference": username, "ref": 4}, {"reference": password, "ref": 5}]}

    (_, refused), _ = _sign_in(
        fake_openai, rpc, ("OpenUrl", {"url": SIGN_IN}), ("FillVaultLogin", fill)
    )

    [checked] = [
        proposed(body)
        for body in reviewed(fake_openai)
        if proposed(body)["tool"] == "FillVaultLogin"
    ]
    assert checked["tool"] == "FillVaultLogin"
    assert PASSWORD not in json.dumps(reviewed(fake_openai))
    assert "Nobody asked to sign in to Acme." in json.dumps(refused)
    assert not [
        each for each in fake_cloud_computer.requests if each.path == "/browser/fill-private"
    ]


def test_a_fill_a_restart_cut_off_is_failed_at_start_up_and_a_second_start_leaves_it_so(
    fake_openai: FakeOpenAI, client: TestClient, clock: MovableClock
) -> None:
    fake_openai.reply("Signing in.")
    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "Sign in to Acme with my work login")
    with closing(connect()) as database:
        saved_login_rows.start(
            database,
            session_id=session_id,
            tool_call_id="call-1",
            task_id=None,
            source="vault",
            vault_entry=None,
            origin="https://app.acme-widgets.example",
            title="Sign in to Acme",
            now=clock().timestamp(),
        )

    def rows_after_a_start() -> list[Json]:
        with (
            rep_client(create_app(openai=fake_openai.client(), clock=clock)) as restarted,
            restarted.websocket_connect("/ws") as socket,
        ):
            rows: list[Json] = Rpc(socket).call("saved_login.list", {"session_id": session_id})[
                "rows"
            ]
            return rows

    [row] = rows_after_a_start()
    assert (row["state"], row["reason"]) == ("failed", "Atlas restarted before it finished")
    assert rows_after_a_start() == [row]


def test_writing_in_chat_ends_a_waiting_saved_login_ask_without_a_question_note(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, asked = _asked_on_a_new_website(fake_openai, rpc, fake_cloud_computer)
    fake_openai.reply("Okay, I'll skip signing in.")

    events = rpc.submit(asked["session_id"], "Never mind, skip signing in.")

    ended = [e["payload"]["row"] for e in events if e["type"] == "saved_login.card"]
    assert [(r["id"], r["state"]) for r in ended] == [(asked["id"], "ended")]
    [listed] = rpc.call("saved_login.list", {"session_id": asked["session_id"]})["rows"]
    assert listed["state"] == "ended"
    assert "they replied in chat instead of answering on the card" not in _told_after_answer(
        fake_openai
    )


@pytest.mark.parametrize("how", ["session.interrupt", "task.stop"])
def test_stopping_ends_a_waiting_saved_login_ask(
    how: str, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, asked = _asked_on_a_new_website(fake_openai, rpc, fake_cloud_computer)
    session = asked["session_id"]
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    rpc.received()

    if how == "session.interrupt":
        assert rpc.call("session.interrupt", {"session_id": session}) == {"status": "interrupted"}
    else:
        assert rpc.call("task.stop", {"task_id": task["id"]}) == {"accepted": True}

    ended = [e["payload"]["row"] for e in rpc.received() if e["type"] == "saved_login.card"]
    assert [(r["id"], r["state"]) for r in ended] == [(asked["id"], "ended")]
    [listed] = rpc.call("saved_login.list", {"session_id": session})["rows"]
    assert listed["state"] == "ended"


def _asked_before_restart(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> tuple[Json, Json]:
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        cloud_computer=fake_cloud_computer.client(),
        run_briefs=False,
        restart_within=0,
    )
    with rep_client(app) as engine, engine.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        _, asked = _asked_on_a_new_website(fake_openai, rpc, fake_cloud_computer)
        [waiting] = rpc.call("task.list", {"session_id": asked["session_id"]})["tasks"]
    return asked, waiting


def test_restart_mid_saved_login_allow_fails_row_and_resumes_waiting_task(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    asked, waiting = _asked_before_restart(fake_openai, fake_cloud_computer, clock)
    session = asked["session_id"]
    with closing(connect()) as database:
        assert saved_login_rows.claim(database, asked["id"])
        waiting_task = tasks.find(database, waiting["id"])
        assert waiting_task is not None
        before_messages = len(stored.display_history(database, session))
        before_directions = len(task_directions.rep_instructions(database, waiting_task))

        failed = saved_logins.recover_cut_off(database, clock().timestamp())

        row = saved_login_rows.find(database, asked["id"])
        assert row is not None
        assert (failed, row.state, row.reason) == (1, "failed", saved_login_rows.CUT_OFF)
        resumed = tasks.find(database, waiting["id"])
        assert resumed is not None
        assert (resumed.status, resumed.wait_reason) == ("ready", None)
        history = stored.display_history(database, session)
        assert len(history) == before_messages + 1
        assert history[-1].content == "Allow."
        directions = task_directions.rep_instructions(database, resumed)
        assert len(directions) == before_directions + 1
        note = directions[-1]
        assert "restarted" in note and "outcome is unknown" in note
        assert "Read the page freshly before going on" in note

        assert saved_logins.recover_cut_off(database, clock().timestamp()) == 0
        assert len(stored.display_history(database, session)) == len(history)
        assert len(task_directions.rep_instructions(database, resumed)) == len(directions)


def test_restart_after_saved_login_allow_filled_keeps_filled_and_resumes_waiting_task(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    asked, waiting = _asked_before_restart(fake_openai, fake_cloud_computer, clock)
    session = asked["session_id"]
    with closing(connect()) as database:
        assert saved_login_rows.claim(database, asked["id"])
        assert saved_login_rows.settle(database, asked["id"], "filled", clock().timestamp())
        waiting_task = tasks.find(database, waiting["id"])
        assert waiting_task is not None
        before_messages = len(stored.display_history(database, session))
        before_directions = len(task_directions.rep_instructions(database, waiting_task))

        failed = saved_logins.recover_cut_off(database, clock().timestamp())

        row = saved_login_rows.find(database, asked["id"])
        assert row is not None
        assert (failed, row.state) == (0, "filled")
        resumed = tasks.find(database, waiting["id"])
        assert resumed is not None
        assert (resumed.status, resumed.wait_reason) == ("ready", None)
        history = stored.display_history(database, session)
        assert len(history) == before_messages + 1
        assert history[-1].content == "Allow."
        directions = task_directions.rep_instructions(database, resumed)
        assert len(directions) == before_directions + 1
        note = directions[-1]
        assert "finished before" in note and "Read the page freshly before going on" in note

        assert saved_logins.recover_cut_off(database, clock().timestamp()) == 0
        assert len(stored.display_history(database, session)) == len(history)
        assert len(task_directions.rep_instructions(database, resumed)) == len(directions)


def test_restart_direct_fill_cut_off_leaves_unrelated_waiting_task_untouched(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    asked, waiting = _asked_before_restart(fake_openai, fake_cloud_computer, clock)
    session = asked["session_id"]
    with closing(connect()) as database:
        unbound = saved_login_rows.start(
            database,
            session_id=session,
            tool_call_id="direct-unbound",
            task_id=None,
            source="vault",
            vault_entry=None,
            origin="https://app.acme-widgets.example",
            title="Acme",
            now=clock().timestamp(),
        )
        bound = saved_login_rows.start(
            database,
            session_id=session,
            tool_call_id="direct-bound",
            task_id=waiting["id"],
            source="vault",
            vault_entry=None,
            origin="https://app.acme-widgets.example",
            title="Acme",
            now=clock().timestamp(),
        )
        before_messages = len(stored.display_history(database, session))

        failed = saved_logins.recover_cut_off(database, clock().timestamp())

        assert failed == 2
        for row_id in (unbound.id, bound.id):
            row = saved_login_rows.find(database, row_id)
            assert row is not None
            assert (row.state, row.reason) == ("failed", saved_login_rows.CUT_OFF)
        still_waiting = tasks.find(database, waiting["id"])
        assert still_waiting is not None
        assert (still_waiting.status, still_waiting.wait_reason) == ("waiting", "answer")
        assert len(stored.display_history(database, session)) == before_messages


def test_engine_restart_mid_saved_login_allow_recovers_and_completes_the_task(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    asked, waiting = _asked_before_restart(fake_openai, fake_cloud_computer, clock)
    session = asked["session_id"]
    with closing(connect()) as database:
        assert saved_login_rows.claim(database, asked["id"])

    fake_openai.reply("I'll read the page freshly before going on.")
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as restarted,
        restarted.websocket_connect("/ws") as socket,
    ):
        restarted_rpc = Rpc(socket)
        [current] = restarted_rpc.call("task.list", {"session_id": session})["tasks"]
        assert current["id"] == waiting["id"]
        assert current["status"] != "waiting"
        until(
            lambda: (
                restarted_rpc.call("task.list", {"session_id": session})["tasks"][0]["status"]
                == "completed"
            )
        )
        [row] = restarted_rpc.call("saved_login.list", {"session_id": session})["rows"]
        assert (row["state"], row["reason"]) == ("failed", saved_login_rows.CUT_OFF)
    assert "outcome is unknown" in _told_after_answer(fake_openai)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("Stopped before it finished.", "outcome is unknown"),
        ("The page moved before filling.", "The page moved before filling."),
    ],
)
def test_restart_after_failed_saved_login_allow_resumes_waiting_task(
    reason: str,
    expected: str,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    asked, waiting = _asked_before_restart(fake_openai, fake_cloud_computer, clock)
    with closing(connect()) as database:
        assert saved_login_rows.claim(database, asked["id"])
        assert saved_login_rows.settle(
            database, asked["id"], "failed", clock().timestamp(), reason=reason
        )
        assert saved_logins.recover_cut_off(database, clock().timestamp()) == 0
        resumed = tasks.find(database, waiting["id"])
        assert resumed is not None
        assert (resumed.status, resumed.wait_reason) == ("ready", None)
        assert expected in task_directions.rep_instructions(database, resumed)[-1]


def test_recover_cut_off_writes_nothing_when_continue_task_refuses(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked, waiting = _asked_before_restart(fake_openai, fake_cloud_computer, clock)
    session = asked["session_id"]
    with closing(connect()) as database:
        assert saved_login_rows.claim(database, asked["id"])
        waiting_task = tasks.find(database, waiting["id"])
        assert waiting_task is not None
        before_messages = len(stored.display_history(database, session))
        before_directions = len(task_directions.rep_instructions(database, waiting_task))

        def _refuse(*_args: object, **_kwargs: object) -> bool:
            return False

        monkeypatch.setattr(tasks, "continue_task", _refuse)

        assert saved_logins.recover_cut_off(database, clock().timestamp()) == 1
        assert len(stored.display_history(database, session)) == before_messages
        assert len(task_directions.rep_instructions(database, waiting_task)) == before_directions
