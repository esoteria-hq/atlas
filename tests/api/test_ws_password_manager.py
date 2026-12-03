"""A chat signs in with the user's password manager on the cloud computer: the model reads which
manager is connected, unlocked and set to stay unlocked, has it fill the sign-in form, and learns
only which fields now hold a value; it connects one only once the user says they use it, and asks
them to set Bitwarden never to lock as they sign in, so later tasks find it unlocked
(docs/specs/2026-10-29-cloud-computer.md, Password managers, Sign-in order)."""

import json
from collections.abc import Iterator

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import Json, in_computer_use, script_browser_step
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_side_call

SIGN_IN = "https://app.acme-widgets.example/login"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer) -> Iterator[None]:
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    yield


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, *calls: tuple[str, Json]) -> list[Json]:
    """A chat asking to sign in, where the model makes `calls` in turn: what each tool answered."""
    return _chat_in(fake_openai, rpc, *calls)[0]


def _chat_in(fake_openai: FakeOpenAI, rpc: Rpc, *calls: tuple[str, Json]) -> tuple[list[Json], str]:
    """`_chat`'s answers, and the chat's session."""

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    for number, (name, arguments) in enumerate(calls):
        call = ToolCall(name, arguments, call_id=f"call-{number}")
        if name == "OpenUrl":
            script_browser_step(fake_openai, call)
        else:
            fake_openai.reply(call, when=chat)
    fake_openai.reply("Signed in to Acme.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Sign in to Acme")
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item["type"] == "function_call_output"
    }
    return [outputs[f"call-{number}"] for number in range(len(calls))], session_id


def test_the_status_says_which_manager_is_connected_and_unlocked_and_nothing_else(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.password_managers = [
        {
            "name": "1password",
            "installed": True,
            "connected": True,
            "unlocked": True,
            "stays_unlocked": False,
        },
        {
            "name": "bitwarden",
            "installed": True,
            "connected": True,
            "unlocked": True,
            "stays_unlocked": True,
        },
    ]

    (status,) = _chat(fake_openai, rpc, ("UsePasswordManager", {"action": "status"}))

    assert status["managers"] == [
        {
            "name": "1password",
            "installed": True,
            "connected": True,
            "unlocked": True,
            "stays_unlocked": False,
        },
        {
            "name": "bitwarden",
            "installed": True,
            "connected": True,
            "unlocked": True,
            "stays_unlocked": True,
        },
    ]


def test_a_connected_manager_fills_the_sign_in_and_the_model_reads_only_what_got_filled(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    (_, filled), session_id = _chat_in(
        fake_openai,
        rpc,
        ("OpenUrl", {"url": SIGN_IN}),
        ("UsePasswordManager", {"action": "fill", "manager": "1password", "ref": 4}),
    )

    assert filled["filled"] == ["username", "password"], filled
    [row] = rpc.call("saved_login.list", {"session_id": session_id})["rows"]
    assert (row["source"], row["title"], row["site"], row["username"], row["state"]) == (
        "1password",
        "1Password",
        "https://app.acme-widgets.example",
        "",
        "filled",
    )
    assert "sign-in button" in filled["next"]
    [asked] = [
        each
        for each in fake_cloud_computer.requests
        if each.path == "/browser/password-managers/fill"
    ]
    assert asked.body["manager"] == "1password" and asked.body["ref"] == 4


def test_a_fill_that_left_the_password_empty_says_what_to_try_next(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.manager_fill = {"username": False, "password": False}

    (_, filled), session_id = _chat_in(
        fake_openai,
        rpc,
        ("OpenUrl", {"url": SIGN_IN}),
        ("UsePasswordManager", {"action": "fill", "manager": "bitwarden", "ref": 4}),
    )

    assert "error" in filled
    assert "Secure Form" in filled["error"]
    [row] = rpc.call("saved_login.list", {"session_id": session_id})["rows"]
    assert (row["title"], row["state"]) == ("Bitwarden", "failed")
    assert row["reason"] == "Bitwarden filled no password here."


def test_connecting_loads_the_manager_and_hands_the_sign_in_to_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    (connected,) = _chat(
        fake_openai, rpc, ("UsePasswordManager", {"action": "connect", "manager": "bitwarden"})
    )

    assert connected["manager"]["name"] == "bitwarden"
    assert "RequestTakeOver" in connected["next"]
    # Bitwarden's own setting keeps it unlocked for later tasks; the user decides as they sign in.
    assert "Vault timeout" in connected["next"] and "Never" in connected["next"]
    assert any(
        each.path == "/browser/password-managers/connect" and each.body["manager"] == "bitwarden"
        for each in fake_cloud_computer.requests
    )


def test_connecting_1password_says_each_new_task_asks_the_user_to_unlock_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    (connected,) = _chat(
        fake_openai, rpc, ("UsePasswordManager", {"action": "connect", "manager": "1password"})
    )

    assert "RequestTakeOver" in connected["next"]
    assert "locks whenever its browser closes" in connected["next"]
    assert "Vault timeout" not in connected["next"]


def test_the_instructions_offer_a_manager_only_to_a_user_who_said_they_use_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    (described,) = _chat(
        fake_openai,
        rpc,
        (
            "GetDynamicTools",
            {"namespace": "cloud-computer", "toolName": "UsePasswordManager"},
        ),
    )

    offered_names = {tool["name"] for tool in fake_openai.requests[0].get("tools", [])}
    assert "GetDynamicTools" in offered_names
    assert "UsePasswordManager" not in offered_names
    assert described["name"] == "UsePasswordManager"
    offered = described["description"]
    # The rule: at a username-and-password sign-in no Vault login fits, check the status;
    # follow a connected manager; offer to connect one only when the user has said they use it,
    # otherwise never mention it.
    assert "no Vault login fits" in offered
    assert "If one is connected, follow it" in offered
    assert "only when the user has said they use 1Password or Bitwarden" in offered
    assert "otherwise never mention password managers" in offered
    # A locked manager is unlocked by the user with Take over; Bitwarden can be set to stay so.
    assert "stays_unlocked" in offered
