"""A sign-up where the user lets Atlas pick the password, through the chat socket with the scripted
model: SaveVaultEntry with kind login generates a password that follows the page's password rules,
saves it as a login and answers with its fill references only, so the password reaches no model
message, event, log line or file under ATLAS_HOME (Traces included); a password the page
rejected before the account existed is replaced, and never once the sign-up went through
(docs/specs/2026-10-29-cloud-computer.md, The Vault)."""

import base64
import json
import logging
import string
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.api.rpc import Rpc
from tests.api.saved_passwords import saved_password
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
SIGN_UP = "https://app.acme-widgets.example/sign-up"
USERNAME = "dana@acme-widgets.example"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


def _chat(
    fake_openai: FakeOpenAI, rpc: Rpc, said: str, *calls: tuple[str, Json], session: str = ""
) -> tuple[list[Json], list[Json], str]:
    """A chat run (a new chat unless `session` names one) where the user says `said` and the model
    makes `calls` in turn: what each tool answered, the events streamed, and the chat."""
    for number, (name, arguments) in enumerate(calls):
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{number}"))
    fake_openai.reply("Done.")
    session = session or rpc.call("session.create")["session_id"]
    events = rpc.submit(session, said)
    outputs = {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    }
    return [outputs[f"call-{number}"] for number in range(len(calls))], events, session


def _sign_up(rules: Json | None = None) -> Json:
    details: Json = {"site": SIGN_UP, "username": USERNAME, "nickname": "Acme"}
    if rules is not None:
        details["password_rules"] = rules
    return {"kind": "login", "details": details}


def test_a_sign_up_password_is_generated_to_the_pages_rules_and_never_reaches_the_model(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    rules = {
        "min_length": 12,
        "max_length": 16,
        "required": ["uppercase", "digits", "symbols"],
        "symbols": "!@#",
    }

    (saved,), events, _ = _chat(
        fake_openai,
        rpc,
        "Sign me up for Acme, pick a password",
        ("SaveVaultEntry", _sign_up(rules)),
    )

    assert "error" not in saved, saved
    login = saved["saved"]
    assert (login["kind"], login["sites"], login["created_by"]) == (
        "login",
        ["https://app.acme-widgets.example"],
        "generated",
    )
    assert login["fill_references"] == [
        f"vault.{login['id']}.username",
        f"vault.{login['id']}.password",
    ]
    password = saved_password(login["id"])
    assert 12 <= len(password) <= 16
    assert any(each in string.ascii_uppercase for each in password)
    assert any(each in string.digits for each in password)
    assert any(each in "!@#" for each in password)
    assert not set(password) & (set(string.punctuation) - set("!@#"))
    [listed] = rpc.call("vault.list")["entries"]
    assert listed["login"]["username"] == USERNAME

    stored = b"".join(path.read_bytes() for path in isolated_home.rglob("*") if path.is_file())
    for seen in (
        json.dumps(fake_openai.requests),
        json.dumps(events),
        caplog.text,
        stored.decode(errors="replace"),
    ):
        assert password not in seen


REJECTED = {
    "rejected_before_account_existed": True,
    "page_said": "Password must not contain symbols.",
    "password_rules": {"min_length": 10, "forbidden": ["symbols"]},
}


def test_a_password_the_page_rejected_before_the_account_existed_is_replaced_to_new_rules(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    (saved,), _, session = _chat(
        fake_openai, rpc, "Sign me up for Acme, pick a password", ("SaveVaultEntry", _sign_up())
    )
    entry_id = saved["saved"]["id"]
    first = saved_password(entry_id)
    assert len(first) == 20
    assert saved["saved"]["sign_up"] == "not confirmed yet"

    (replaced,), _, _ = _chat(
        fake_openai,
        rpc,
        "It said no symbols",
        (
            "EditVaultEntry",
            {"kind": "login", "id": entry_id, "details": {"new_password": REJECTED}},
        ),
        session=session,
    )

    assert "error" not in replaced, replaced
    second = saved_password(entry_id)
    assert second != first
    assert len(second) >= 10
    assert not set(second) & set(string.punctuation)
    assert replaced["updated"]["fill_references"] == saved["saved"]["fill_references"]
    assert first not in json.dumps(fake_openai.requests)
    assert second not in json.dumps(fake_openai.requests)


def test_replacing_a_generated_password_is_refused_once_the_sign_up_went_through(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    (saved,), _, session = _chat(
        fake_openai, rpc, "Sign me up for Acme, pick a password", ("SaveVaultEntry", _sign_up())
    )
    entry_id = saved["saved"]["id"]
    first = saved_password(entry_id)

    (done, refused), _, _ = _chat(
        fake_openai,
        rpc,
        "Did it work?",
        ("EditVaultEntry", {"kind": "login", "id": entry_id, "details": {"signed_up": True}}),
        (
            "EditVaultEntry",
            {"kind": "login", "id": entry_id, "details": {"new_password": REJECTED}},
        ),
        session=session,
    )

    assert "error" not in done, done
    assert "sign_up" not in done["updated"]
    assert "Settings › Vault" in refused["error"]
    assert "ask the user" in refused["error"]
    assert saved_password(entry_id) == first


def test_only_the_chat_signing_up_replaces_a_generated_password_and_never_a_users_login(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    (saved,), _, _ = _chat(
        fake_openai, rpc, "Sign me up for Acme, pick a password", ("SaveVaultEntry", _sign_up())
    )
    generated = saved["saved"]["id"]
    users = rpc.call(
        "vault.save_login",
        {"login": {"sites": ["globex.example"], "username": USERNAME, "password": "my-own-pw-1"}},
    )["id"]
    first = saved_password(generated)

    elsewhere, theirs = _chat(
        fake_openai,
        rpc,
        "The Acme sign-up and my Globex password were rejected, make new ones",
        (
            "EditVaultEntry",
            {"kind": "login", "id": generated, "details": {"new_password": REJECTED}},
        ),
        ("EditVaultEntry", {"kind": "login", "id": users, "details": {"new_password": REJECTED}}),
    )[0]

    assert "Settings › Vault" in elsewhere["error"]
    assert "Settings › Vault" in theirs["error"]
    assert saved_password(generated) == first
    assert saved_password(users) == "my-own-pw-1"


def test_a_sign_up_already_saved_or_rules_no_password_can_follow_are_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    impossible = {"min_length": 30, "max_length": 12}

    (first, again, broken), _, _ = _chat(
        fake_openai,
        rpc,
        "Sign me up for Acme, pick a password",
        ("SaveVaultEntry", _sign_up()),
        ("SaveVaultEntry", _sign_up()),
        ("SaveVaultEntry", _sign_up(impossible)),
    )

    assert "error" not in first
    assert "already holds a login" in again["error"]
    assert "FillVaultLogin" in again["error"]
    assert broken["error"] == "min_length is longer than max_length."
    assert len(rpc.call("vault.list")["entries"]) == 1


def test_a_page_allowing_fewer_than_eight_characters_gets_no_generated_password(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    (short, eight), _, _ = _chat(
        fake_openai,
        rpc,
        "Sign me up for Acme, pick a password",
        ("SaveVaultEntry", _sign_up({"max_length": 7})),
        ("SaveVaultEntry", _sign_up({"max_length": 8})),
    )

    assert short["error"] == (
        "The page takes at most 7 characters, and the Vault never makes a password shorter than "
        "8 characters: ask the user for their own with RequestUserForm."
    )
    assert "error" not in eight
    assert len(saved_password(eight["saved"]["id"])) == 8
