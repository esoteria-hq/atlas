"""A login typed into the Secure Form, through the chat socket with the scripted model: saved to the
Vault unless the user picks Use once, the receipt the run gets saying which, and neither value
reaching a model message, event, history, log line or file under ATLAS_HOME; the Vault's own
sealed row aside (docs/specs/2026-10-29-cloud-computer.md, The Vault and The Secure Form)."""

import base64
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.saved_passwords import saved_password
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.tools.test_rolodex_page_tools import run

type Json = dict[str, Any]

PASSWORD = "correct-horse-battery-9"
USERNAME = "dana@acme-widgets.example"
ORIGIN = "https://app.acme-widgets.example"
SIGN_IN = f"{ORIGIN}/login"
SIGN_IN_PAGE = (
    "[4]<input type=email id=email />Email\n"
    "[5]<input type=password id=password />Password\n"
    "[6]<button />Sign in"
)
RULES = "At least 12 characters, one number and one symbol."
LOGIN_FORM: Json = {
    "origin": ORIGIN,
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
) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)
    yield


def _asked(fake_openai: FakeOpenAI, rpc: Rpc, form: Json = LOGIN_FORM) -> tuple[str, Json]:
    """A chat where Atlas opened the sign-in page and asked for `form`: its session and the card."""
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", form, call_id="form"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme for me")
    [asked] = [event["payload"]["form"] for event in events if event["type"] == "secure_form.card"]
    return session, asked


def _submitted(rpc: Rpc, fake_openai: FakeOpenAI, form: Json, **choice: str) -> tuple[Json, Json]:
    """The user typed the login and pressed Submit (with `choice`): the settled form, and the
    receipt the run was told."""
    fake_openai.reply("Signed in to Acme.")
    values = {"username": USERNAME, "password": PASSWORD}
    settled = rpc.call("secure_form.submit", {"form_id": form["id"], "values": values, **choice})
    rpc.events_until_complete(session_id=form["session_id"])
    for item in reversed(conversation(fake_openai.requests[-1])):
        if item.get("role") == "user" and str(item["content"]).startswith('{"secure_form"'):
            return settled["form"], json.JSONDecoder().raw_decode(str(item["content"]))[0]
    raise AssertionError("The run was told no receipt.")


def _logins(rpc: Rpc) -> list[Json]:
    return [entry for entry in rpc.call("vault.list")["entries"] if entry["kind"] == "login"]


def test_a_login_is_saved_to_the_vault_by_default_and_the_receipt_says_so(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    session, asked = _asked(fake_openai, rpc, {**LOGIN_FORM, "password_rules": RULES})
    assert (asked["savable"], asked["saved"]) == (True, None)
    assert asked["password_rules"] == RULES

    filled, told = _submitted(rpc, fake_openai, asked)

    assert (filled["state"], filled["saved"]) == ("filled", "vault")
    [login] = _logins(rpc)
    assert login["login"]["sites"] == [ORIGIN]
    assert login["login"]["username"] == USERNAME
    assert login["login"]["created_by"] == "secure_form"
    assert saved_password(login["id"]) == PASSWORD
    assert "Saved to the Vault" in told["saved"]
    assert "Don't offer to save it again" in told["saved"]
    assert told["fill_references"] == [
        f"vault.{login['id']}.username",
        f"vault.{login['id']}.password",
    ]

    history = rpc.call("session.history", {"session_id": session})
    stored = b"".join(path.read_bytes() for path in isolated_home.rglob("*") if path.is_file())
    for seen in (
        json.dumps(fake_openai.requests),
        json.dumps(rpc.received()),
        json.dumps(history),
        caplog.text,
        stored.decode(errors="replace"),
    ):
        assert PASSWORD not in seen
        assert USERNAME not in seen


def test_use_once_fills_the_page_saves_nothing_and_the_receipt_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, asked = _asked(fake_openai, rpc)

    filled, told = _submitted(rpc, fake_openai, asked, saving="once")

    assert (filled["state"], filled["saved"]) == ("filled", "once")
    assert _logins(rpc) == []
    assert told["saved"].startswith("Use once")
    assert "Don't offer to save it again" in told["saved"]
    assert "fill_references" not in told
    [typed] = [
        each for each in fake_cloud_computer.requests if each.path == "/browser/fill-private"
    ]
    assert [field["value"] for field in typed.body["fields"]] == [USERNAME, PASSWORD]


def _saved_before(rpc: Rpc) -> str:
    """A login the user saved in Settings for the form's site and username, with another
    password: its id."""
    return rpc.call(
        "vault.save_login",
        {
            "login": {
                "sites": [ORIGIN],
                "username": USERNAME,
                "password": "an-old-one-1",
                "hint": "Work",
            }
        },
    )["id"]


def test_a_different_password_for_a_saved_login_replaces_it_once_the_sign_in_works(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    old = _saved_before(rpc)
    _, asked = _asked(fake_openai, rpc)
    fake_openai.reply(
        ToolCall(
            "EditVaultEntry",
            {"kind": "login", "id": old, "details": {"signed_in": True}},
            call_id="worked",
        )
    )

    _, told = _submitted(rpc, fake_openai, asked)

    [login] = _logins(rpc)
    assert login["id"] == old
    assert (login["login"]["hint"], login["login"]["created_by"]) == ("Work", "user")
    assert told["fill_references"] == [f"vault.{old}.username", f"vault.{old}.password"]
    assert "keeps the password saved before" in told["saved"]
    assert saved_password(old) == PASSWORD


def test_a_different_password_leaves_the_saved_one_until_the_sign_in_is_said_to_work(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    old = _saved_before(rpc)
    _, asked = _asked(fake_openai, rpc)

    _submitted(rpc, fake_openai, asked)

    # A mistyped password never costs the user the one that works.
    assert saved_password(old) == "an-old-one-1"
    [answer] = run(
        fake_openai,
        rpc,
        "That Acme sign-in worked",
        ("EditVaultEntry", {"kind": "login", "id": old, "details": {"signed_in": True}}),
    )
    assert "No password typed into a Secure Form in this chat" in answer["error"]
    assert saved_password(old) == "an-old-one-1"


@pytest.mark.parametrize("username", ["   ", "d" * 321], ids=["blank", "too long"])
def test_a_username_the_vault_cant_keep_is_used_once_and_the_form_still_settles(
    username: str, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, asked = _asked(fake_openai, rpc)
    fake_openai.reply("Signed in to Acme.")

    settled = rpc.call(
        "secure_form.submit",
        {"form_id": asked["id"], "values": {"username": username, "password": PASSWORD}},
    )["form"]
    rpc.events_until_complete(session_id=asked["session_id"])

    assert (settled["state"], settled["saved"]) == ("filled", "once")
    assert _logins(rpc) == []
    told = next(
        json.JSONDecoder().raw_decode(str(item["content"]))[0]
        for item in reversed(conversation(fake_openai.requests[-1]))
        if item.get("role") == "user" and str(item["content"]).startswith('{"secure_form"')
    )
    assert told["saved"].startswith("Use once: the Vault keeps a username of 1 to 320")
    assert "d" * 321 not in json.dumps(fake_openai.requests)
    assert [each.path for each in fake_cloud_computer.requests].count("/browser/fill-private") == 1


def test_only_a_login_form_with_a_username_and_password_offers_to_save(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    code = {
        "origin": ORIGIN,
        "reason": "Enter your Acme code",
        "fields": [{"id": "code", "label": "Code", "kind": "otp", "target": {"ref": 5}}],
    }
    password_only = {**LOGIN_FORM, "fields": LOGIN_FORM["fields"][1:]}

    assert _asked(fake_openai, rpc, code)[1]["savable"] is False
    _, asked = _asked(fake_openai, rpc, password_only)
    assert asked["savable"] is False

    fake_openai.reply("Signed in to Acme.")
    filled = rpc.call(
        "secure_form.submit", {"form_id": asked["id"], "values": {"password": PASSWORD}}
    )["form"]
    assert filled["saved"] == "once"
    assert _logins(rpc) == []
