"""A sign-in with a password the user sent in the chat, as Grok Bot uses one: FillSentValue types it
into its field on the site the user sent it for, through the cloud computer's private fill, only
once the engine finds it in the user's own words in this chat, and blanks it from everything Atlas
reads from then on (docs/guides/tools/vault.md, The sign-in order)."""

import json
from typing import Any

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import in_computer_use, script_browser_step
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

PASSWORD = "correct-horse-battery-9"
USERNAME = "dana@acme-widgets.example"
SIGN_IN = "https://app.acme-widgets.example/login"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)
SAID = f"Sign in to app.acme-widgets.example as {USERNAME}, my password is {PASSWORD}"


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)


def _chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def _sign_in(fake_openai: FakeOpenAI, rpc: Rpc, fill: Json, said: str = SAID) -> Json:
    """A chat where the user says `said`, Atlas opens the sign-in page and calls FillSentValue with
    `fill`, then answers: what the fill answered."""
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("FillSentValue", fill, call_id="fill"), when=_chat)
    fake_openai.reply("Signed in to Acme.", when=_chat)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, said)
    return next(
        json.loads(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item["type"] == "function_call_output" and item["call_id"] == "fill"
    )


def _fills(fake: FakeCloudComputer) -> list[Json]:
    return [each.body for each in fake.requests if each.path == "/browser/fill-private"]


def _fill(*fields: Json, site: str = "https://app.acme-widgets.example") -> Json:
    return {"site": site, "fields": list(fields)}


USER = {"value": USERNAME, "kind": "username", "ref": 4}
SECRET = {"value": PASSWORD, "kind": "password", "label": "Password"}


def test_a_password_the_user_sent_is_typed_on_its_site_and_blanked_from_then_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    filled = _sign_in(fake_openai, rpc, _fill(USER, SECRET))

    assert filled["fields"] == [
        {"field": "1", "status": "filled"},
        {"field": "2", "status": "filled"},
    ]
    assert PASSWORD not in json.dumps(filled)
    [typed] = _fills(fake_cloud_computer)
    assert typed["origin"] == "https://app.acme-widgets.example"
    assert typed["fields"] == [
        {"id": "1", "kind": "username", "target": {"ref": 4}, "value": USERNAME},
        {"id": "2", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    ]
    assert typed["submit_after_fill"] is False
    after = json.dumps(fake_openai.requests[-1])
    assert PASSWORD not in after
    assert "[REDACTED]" in after


def test_a_value_the_user_never_sent_in_this_chat_types_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    made_up = {"value": "hunter2-made-up-9", "kind": "password", "label": "Password"}

    refused = _sign_in(fake_openai, rpc, _fill(USER, made_up))

    assert "the user sent in this chat" in refused["error"]
    assert "RequestUserForm" in refused["error"]
    assert not _fills(fake_cloud_computer)


def test_a_page_on_another_site_than_the_user_sent_it_for_types_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    refused = _sign_in(fake_openai, rpc, _fill(SECRET, site="https://acme-widgets.example"))

    assert "https://app.acme-widgets.example" in refused["error"]
    assert "nothing was typed" in refused["error"]
    assert not _fills(fake_cloud_computer)
