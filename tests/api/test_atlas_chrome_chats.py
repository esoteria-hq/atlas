"""A chat's messages in Atlas's Chrome or on a cloud computer: the next message carries on in the
Chrome the previous one used, and chats never share one."""

import base64
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.loop_passes import cloud_upkeep_passes
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import until

PRICING = "https://acme.com/pricing"
SIGN_IN = "https://app.acme-widgets.example/login"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)
OPEN_PRICING = ToolCall("OpenUrl", {"url": PRICING})
OPEN_SIGN_IN = ToolCall("OpenUrl", {"url": SIGN_IN})
READ = ToolCall("ReadPageText", {})


@pytest.fixture(autouse=True)
def atlas_chrome(fake_cloud_computer: FakeCloudComputer) -> None:
    name_atlas_chrome()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="The Team plan is $40.")
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)


@dataclass(frozen=True)
class Sent:
    task: str
    browsed_as: set[str]
    at: set[int]


def _chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def _messages(rpc: Rpc, session: str) -> set[str]:
    listed = rpc.call("task.list", {"session_id": session})["tasks"]
    return {task["id"] for task in listed if not task["parent_id"]}


def _sending(rpc: Rpc, fake: FakeCloudComputer, session: str, doing: Callable[[], object]) -> Sent:
    before, asked = _messages(rpc, session), len(fake.requests)
    doing()
    [task] = (_messages(rpc, session) - before) or [_newest(rpc, session)]
    browsed = _browsed(fake, asked)
    return Sent(task, {each["task_id"] for each in browsed}, {each["epoch"] for each in browsed})


def _browsed(fake: FakeCloudComputer, asked: int) -> list[Json]:
    return [
        request.body
        for request in fake.requests[asked:]
        if request.path.startswith("/browser/")
        and request.path not in {"/browser/release", "/browser/evidence"}
    ]


def _newest(rpc: Rpc, session: str) -> str:
    return rpc.call("task.list", {"session_id": session})["tasks"][-1]["id"]


def _helped(fake_openai: FakeOpenAI, *calls: ToolCall, report: Hold | None = None) -> None:
    start = {"subagent_type": "computerUse", "description": "The page", "prompt": "Do it."}
    fake_openai.reply(ToolCall("Task", {**start, "run_in_background": False}), when=_chat)
    for call in calls:
        fake_openai.reply(call, when=in_computer_use)
    fake_openai.reply(*([report] if report else []), "Status: done", when=in_computer_use)


def _browse(
    fake_openai: FakeOpenAI, rpc: Rpc, fake: FakeCloudComputer, session: str, *calls: ToolCall
) -> Sent:
    _helped(fake_openai, *calls)
    fake_openai.reply("Done.", when=_chat)
    return _sending(rpc, fake, session, lambda: rpc.submit(session, "Next, please."))


def test_a_chats_next_message_browses_in_the_chrome_its_previous_message_used(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]

    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)
    second = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)
    third = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)

    assert len({first.task, second.task, third.task}) == 3
    assert first.browsed_as == second.browsed_as == third.browsed_as == {first.task}


def test_two_chats_browse_in_chromes_of_their_own(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    one = rpc.call("session.create")["session_id"]
    other = rpc.call("session.create")["session_id"]

    in_one = _browse(fake_openai, rpc, fake_cloud_computer, one, OPEN_PRICING)
    in_other = _browse(fake_openai, rpc, fake_cloud_computer, other, OPEN_PRICING)
    one_again = _browse(fake_openai, rpc, fake_cloud_computer, one, READ)

    assert in_one.browsed_as == one_again.browsed_as == {in_one.task}
    assert in_other.browsed_as == {in_other.task}


def test_after_a_stopped_message_the_next_one_browses_in_a_chrome_of_its_own(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    stopping = Hold()
    _helped(fake_openai, OPEN_PRICING)
    fake_openai.reply(stopping, "Opened.", when=_chat)
    rpc.call("prompt.submit", {"session_id": session, "text": "Open Acme's pricing"})
    stopping.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    stopping.release()
    rpc.events_until_complete(session_id=session)

    second = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)

    assert second.browsed_as == {second.task}


def test_on_a_cloud_computer_a_chats_next_message_browses_in_the_chrome_its_previous_message_used(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]

    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)
    second = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)

    assert first.browsed_as == second.browsed_as == {first.task}
    assert min(second.at) > max(first.at)


def test_a_secure_form_on_the_next_message_fills_the_chrome_it_browses(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_SIGN_IN)
    form = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Sign in to Acme",
        "login": True,
        "fields": [
            {"id": "username", "label": "Email", "kind": "username", "target": {"ref": 4}},
            {"id": "password", "label": "Password", "kind": "password", "target": {"ref": 5}},
        ],
    }
    fake_openai.reply(ToolCall("RequestUserForm", form), when=_chat)
    events = rpc.submit(session, "Sign me in")
    [asked] = [e["payload"]["form"] for e in events if e["type"] == "secure_form.card"]
    fake_openai.reply("Signed in.", when=_chat)
    values = {"username": "dana@acme.com", "password": "correct-horse-9"}
    before_submit = len(fake_cloud_computer.requests)

    filled = _sending(
        rpc,
        fake_cloud_computer,
        session,
        lambda: rpc.call("secure_form.submit", {"form_id": asked["id"], "values": values}),
    )
    rpc.events_until_complete(session_id=session)

    assert filled.browsed_as == {first.task}
    claims = [
        r.body
        for r in fake_cloud_computer.requests[before_submit:]
        if r.path == "/tasks/claim" and r.body["task_id"] == first.task
    ]
    assert claims and all(c.get("browser_only") is True for c in claims), claims
    assert (
        fake_cloud_computer.fences.refused("/coding/status", {"task_id": first.task, "epoch": 1})
        is None
    )


def test_a_saved_login_on_the_next_message_fills_the_chrome_it_browses(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    login = {"sites": ["https://acme.example"], "username": "dana", "password": "correct-horse-9"}
    entry = rpc.call("vault.save_login", {"login": login})["id"]
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_SIGN_IN)
    fields = [
        {"reference": f"vault.{entry}.username", "ref": 4},
        {"reference": f"vault.{entry}.password", "ref": 5},
    ]
    fake_openai.reply(ToolCall("FillVaultLogin", {"fields": fields}), when=_chat)
    events = rpc.submit(session, "Sign in with my login")
    [asked] = [e["payload"]["row"] for e in events if e["type"] == "saved_login.card"]
    fake_openai.reply("Signed in.", when=_chat)
    before_allow = len(fake_cloud_computer.requests)

    filled = _sending(
        rpc,
        fake_cloud_computer,
        session,
        lambda: rpc.call("saved_login.allow", {"row_id": asked["id"]}),
    )
    rpc.events_until_complete(session_id=session)

    assert filled.browsed_as == {first.task}
    claims = [
        r.body
        for r in fake_cloud_computer.requests[before_allow:]
        if r.path == "/tasks/claim" and r.body["task_id"] == first.task
    ]
    assert claims and all(c.get("browser_only") is True for c in claims), claims
    assert (
        fake_cloud_computer.fences.refused("/coding/status", {"task_id": first.task, "epoch": 1})
        is None
    )


def test_hand_back_on_the_chrome_the_next_message_browses_carries_that_message_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_SIGN_IN)
    fake_openai.reply(ToolCall("RequestTakeOver", {"reason": "Fill in the form"}), when=_chat)
    fake_openai.reply("Over to you.", when=_chat)
    rpc.submit(session, "Let me fill it in")
    shown = {"session_id": session, "task_id": first.task}

    rpc.call("screen.take_over", shown)
    fake_openai.reply("Submitted.", when=_chat)
    handed = rpc.call("screen.hand_back", {**shown, "continue_session": True})

    assert handed["continuation"] == "queued"
    rpc.events_until_complete(session_id=session)
    screen = {
        r.body["task_id"] for r in fake_cloud_computer.requests if r.path.startswith("/screen/")
    }
    assert screen == {first.task}


def test_the_chrome_a_message_carries_on_in_is_renewed_while_it_runs(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upkeep = cloud_upkeep_passes(monkeypatch)
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)
    reading = Hold()
    _helped(fake_openai, READ, report=reading)
    fake_openai.reply("Read.", when=_chat)
    asked = len(fake_cloud_computer.requests)
    rpc.call("prompt.submit", {"session_id": session, "text": "What does Team cost?"})
    reading.wait_reached()

    upkeep.wait()
    [renewal, *_] = until(
        lambda: [r for r in fake_cloud_computer.requests[asked:] if r.path == "/tasks/heartbeat"]
    )
    reading.release()
    rpc.events_until_complete(session_id=session)

    [browsed_at] = {each["epoch"] for each in _browsed(fake_cloud_computer, asked)}
    assert browsed_at > max(first.at)
    assert {"task_id": first.task, "epoch": browsed_at, "browser_only": True} in renewal.body[
        "tasks"
    ]
    assert not any(
        t["task_id"] == first.task and not t.get("browser_only") for t in renewal.body["tasks"]
    ), renewal.body["tasks"]


def test_a_stale_task_claim_from_an_earlier_message_is_not_renewed_with_its_borrowed_browser(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name_cloud_computer()
    upkeep = cloud_upkeep_passes(monkeypatch)
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("Shell", {"command": "echo hi"}), when=_chat)
    fake_openai.reply("Ran.", when=_chat)
    first = _sending(rpc, fake_cloud_computer, session, lambda: rpc.submit(session, "Run echo hi."))

    reading = Hold()
    _helped(fake_openai, READ, report=reading)
    fake_openai.reply("Read.", when=_chat)
    asked = len(fake_cloud_computer.requests)
    rpc.call("prompt.submit", {"session_id": session, "text": "What does Team cost?"})
    reading.wait_reached()

    upkeep.wait()
    [renewal, *_] = until(
        lambda: [r for r in fake_cloud_computer.requests[asked:] if r.path == "/tasks/heartbeat"]
    )
    reading.release()
    rpc.events_until_complete(session_id=session)

    [browsed_at] = {each["epoch"] for each in _browsed(fake_cloud_computer, asked)}
    assert {"task_id": first.task, "epoch": browsed_at, "browser_only": True} in renewal.body[
        "tasks"
    ]
    assert not any(
        t["task_id"] == first.task and not t.get("browser_only") for t in renewal.body["tasks"]
    ), renewal.body["tasks"]


def test_a_lease_that_ran_out_unreleased_leaves_the_chat_browsing_in_its_chrome(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)
    second = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)
    fake_cloud_computer.fences.lapse(first.task)

    third = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)

    assert second.browsed_as == third.browsed_as == {first.task}
    assert max(first.at) < min(second.at) <= max(second.at) < min(third.at)


def test_stopping_a_message_that_carries_on_stops_the_chrome_at_its_epoch_and_the_next_browses(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)
    reading = Hold()
    _helped(fake_openai, READ, report=reading)
    asked = len(fake_cloud_computer.requests)
    rpc.call("prompt.submit", {"session_id": session, "text": "What does Team cost?"})
    reading.wait_reached()
    rpc.call("session.interrupt", {"session_id": session})
    reading.release()
    rpc.events_until_complete(session_id=session)
    [stopped_at] = {each["epoch"] for each in _browsed(fake_cloud_computer, asked)}
    stops = {
        (request.body["task_id"], request.body["epoch"])
        for request in fake_cloud_computer.requests[asked:]
        if request.path == "/tasks/stop"
    }

    third = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)

    assert (first.task, stopped_at) in stops
    assert third.browsed_as == {first.task}
    assert min(third.at) > stopped_at > max(first.at)


def test_deleting_a_middle_chat_task_preserves_monotonic_browser_owner_epoch(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)
    second = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)
    third = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)
    assert max(first.at) < min(second.at) <= max(second.at) < min(third.at)

    rpc.call("task.delete", {"task_id": second.task})
    fourth = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)

    assert fourth.browsed_as == {first.task}
    assert min(fourth.at) > max(third.at)


def test_resolve_cloud_computer_picks_up_newly_enabled_atlas_chrome_without_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.integrations import cloud_computer_config

    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setattr(cloud_computer_config, "_dynamic_chrome", None)
    assert cloud_computer_config.resolve_cloud_computer(None) is None

    cloud_computer_config.set_up_atlas_chrome(8792)
    resolved = cloud_computer_config.resolve_cloud_computer(None)
    assert resolved is not None
    assert cloud_computer_config.resolve_cloud_computer(None) is resolved


def test_borrowing_and_stopping_a_cloud_chats_chrome_uses_browser_only_fences(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    first = _browse(fake_openai, rpc, fake_cloud_computer, session, OPEN_PRICING)

    reading = Hold()
    _helped(fake_openai, READ, report=reading)
    asked = len(fake_cloud_computer.requests)
    rpc.call("prompt.submit", {"session_id": session, "text": "What does Team cost?"})
    reading.wait_reached()

    claims = [
        r.body
        for r in fake_cloud_computer.requests[asked:]
        if r.path == "/tasks/claim" and r.body["task_id"] == first.task
    ]
    assert claims and all(c.get("browser_only") is True for c in claims), claims
    assert (
        fake_cloud_computer.fences.refused("/coding/status", {"task_id": first.task, "epoch": 1})
        is None
    )
    assert (
        fake_cloud_computer.fences.refused("/terminal/status", {"task_id": first.task, "epoch": 1})
        is None
    )

    rpc.call("session.interrupt", {"session_id": session})
    reading.release()
    rpc.events_until_complete(session_id=session)

    stops = [
        r.body
        for r in fake_cloud_computer.requests[asked:]
        if r.path == "/tasks/stop" and r.body["task_id"] == first.task
    ]
    assert stops and all(s.get("browser_only") is True for s in stops), stops
    assert (
        fake_cloud_computer.fences.refused("/coding/status", {"task_id": first.task, "epoch": 1})
        is None
    )

    third = _browse(fake_openai, rpc, fake_cloud_computer, session, READ)
    assert third.browsed_as == {first.task}
    assert min(third.at) > stops[0]["epoch"] > max(first.at)
