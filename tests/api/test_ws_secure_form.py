"""The Secure Form through the chat socket: a run asks for private values with RequestUserForm,
the cloud computer checks every target first, and the card waits; the user's values go on their
own request, the engine fills the page with them and carries the run on with a receipt per
field, and no value reaches a model message, history, Trace, log line or file under ATLAS_HOME
(docs/specs/2026-10-29-cloud-computer.md, The Secure Form)."""

import base64
import json
import logging
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any, get_args

import pytest

from atlas.api.contracts.secure_forms import SecureFormFieldKind
from atlas.approvals import secure_form_fills
from atlas.integrations.cloud_computer_private_fill import (
    FieldCheck,
    FieldReceipt,
    PrivateFillReceipt,
)
from atlas.secure_form_fields import FieldKind
from atlas.store import secure_forms
from atlas.store.db import connect
from tests.api.atlas_goals import make_open_item_check
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import script_browser_step
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

PASSWORD = "correct-horse-battery-9"
USERNAME = "dana@acme-widgets.example"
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
        {
            "id": "password",
            "label": "Password",
            "kind": "password",
            "target": {"label": "Password"},
        },
    ],
}


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)


def _asked(fake_openai: FakeOpenAI, rpc: Rpc, form: Json = LOGIN_FORM) -> tuple[str, Json]:
    """A chat where Atlas opened the sign-in page and asked for `form`: its session and the card
    the event carried."""
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", form, call_id="form"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign in to Acme for me")
    [asked] = [event["payload"]["form"] for event in events if event["type"] == "secure_form.card"]
    return session, asked


def _outputs(request: Json) -> dict[str, Json]:
    return {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(request)
        if item["type"] == "function_call_output"
    }


def _told(fake_openai: FakeOpenAI) -> str:
    """The user's latest words as the model read them."""
    users = [item for item in conversation(fake_openai.requests[-1]) if item.get("role") == "user"]
    return str(users[-1]["content"])


def _receipt(fake_openai: FakeOpenAI) -> Json:
    """The receipt the run was told of its form's fill, as the user's answer."""
    for item in reversed(conversation(fake_openai.requests[-1])):
        if item.get("role") == "user" and str(item["content"]).startswith('{"secure_form"'):
            return json.JSONDecoder().raw_decode(str(item["content"]))[0]
    raise AssertionError("The run was told no receipt.")


def _fills(fake: FakeCloudComputer) -> list[Json]:
    return [each.body for each in fake.requests if each.path == "/browser/fill-private"]


def test_a_login_form_is_checked_shown_and_filled_and_its_values_go_nowhere_else(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A profile with no Vault key: what is typed can only be used once.
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    caplog.set_level(logging.DEBUG)
    session, asked = _asked(fake_openai, rpc)
    [opened] = [r for r in fake_cloud_computer.requests if r.path == "/browser/navigate"]
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    assert opened.body["task_id"] == child["parent_id"]

    assert (asked["reason"], asked["state"], asked["tool_call_id"]) == (
        "Sign in to Acme",
        "waiting",
        "form",
    )
    assert [(f["id"], f["label"], f["secret"]) for f in asked["fields"]] == [
        ("username", "Email", False),
        ("password", "Password", True),
    ]
    assert (asked["code_only"], asked["submit_after_fill"]) == (False, False)
    [checked] = [
        each.body
        for each in fake_cloud_computer.requests
        if each.path == "/browser/fill-private/preflight"
    ]
    assert checked["fields"] == [
        {"id": "username", "kind": "username", "target": {"ref": 4}},
        {"id": "password", "kind": "password", "target": {"label": "Password"}},
    ]
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == [asked]
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")

    fake_openai.reply(ToolCall("ClickElement", {"ref": 6}, call_id="click"))
    fake_openai.reply("Signed in to Acme.")
    filled = rpc.call(
        "secure_form.submit",
        {"form_id": asked["id"], "values": {"username": USERNAME, "password": PASSWORD}},
    )["form"]
    events = rpc.events_until_complete(session_id=session)

    assert filled["state"] == "filled"
    assert [(each["id"], each["status"]) for each in filled["receipt"]] == [
        ("username", "filled"),
        ("password", "filled"),
    ]
    [typed] = _fills(fake_cloud_computer)
    assert typed["origin"] == "https://app.acme-widgets.example"
    assert typed["fields"] == [
        {"id": "username", "kind": "username", "target": {"ref": 4}, "value": USERNAME},
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    ]
    assert typed["submit_after_fill"] is False
    told = _receipt(fake_openai)
    assert told["fields"] == [
        {"id": "username", "status": "filled"},
        {"id": "password", "status": "filled"},
    ]
    assert told["submitted"] is False
    assert "isn't the user's approval to submit" in told["next"]
    assert told["saved"] == "Use once: nothing was saved to the Vault."
    assert events[-1]["payload"]["text"] == "Signed in to Acme."

    history = rpc.call("session.history", {"session_id": session})
    stored = b"".join(path.read_bytes() for path in isolated_home.rglob("*") if path.is_file())
    for seen in (
        json.dumps(fake_openai.requests),
        json.dumps(events),
        json.dumps(rpc.received()),
        json.dumps(history),
        caplog.text,
        stored.decode(errors="replace"),
    ):
        assert PASSWORD not in seen
        assert USERNAME not in seen


def test_a_field_the_page_closes_to_atlas_is_refused_before_the_card_with_its_reason(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    reason = (
        "The field is in a part of the page closed to Atlas (a closed shadow root), so nothing "
        "was typed in it: take over to fill it."
    )
    fake_cloud_computer.preflight = (
        FieldCheck("username", "reachable", one_line=True),
        FieldCheck("password", "refused", "closed_shadow_root", reason),
    )
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM, call_id="form"))
    fake_openai.reply("I can't reach the password field, so take over to sign in.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Sign in to Acme for me")

    refused = _outputs(fake_openai.requests[-1])["form"]
    assert f"The Password field can't be filled. {reason}" in refused["error"]
    assert "RequestTakeOver" in refused["error"]
    assert not [event for event in events if event["type"] == "secure_form.card"]
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == []
    assert not _fills(fake_cloud_computer)


def test_submit_after_fill_is_only_for_a_single_line_field(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    code = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Enter your Acme code",
        "submit_after_fill": True,
        "fields": [{"id": "code", "label": "Code", "kind": "otp", "target": {"label": "Code"}}],
    }
    fake_cloud_computer.preflight = (FieldCheck("code", "reachable", one_line=False),)
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", code, call_id="form"))
    fake_openai.reply("I'll send it without submitting.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Enter my Acme code")

    assert "single-line" in _outputs(fake_openai.requests[-1])["form"]["error"]
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == []


@pytest.mark.parametrize("kind", ["password", "security_code", "card_number"])
def test_submit_after_fill_is_only_for_a_one_time_code(
    kind: str, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # A lone password or security code pressed in would submit a form half made: a payment with
    # no card number, say.
    lone = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Confirm the payment",
        "submit_after_fill": True,
        "fields": [{"id": "secret", "label": "Secret", "kind": kind, "target": {"ref": 5}}],
    }
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", lone, call_id="form"))
    fake_openai.reply("I'll send it without submitting.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Pay for it")

    assert "one-time code" in _outputs(fake_openai.requests[-1])["form"]["error"]
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == []


def test_a_field_not_of_its_values_kind_is_pointed_elsewhere_before_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    misfit = (
        "That isn't a password field, so the password wasn't typed in it: a password goes only "
        "into a field that hides it. Point it at the page's password field."
    )
    fake_cloud_computer.preflight = (
        FieldCheck("username", "reachable", one_line=True),
        FieldCheck("password", "refused", "not_a_password_field", misfit),
    )
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", LOGIN_FORM, call_id="form"))
    fake_openai.reply("I'll read the page again.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Sign in to Acme for me")

    told = _outputs(fake_openai.requests[-1])["form"]["error"]
    assert misfit in told
    assert "ReadPageElements" in told and "RequestTakeOver" not in told
    assert not [event for event in events if event["type"] == "secure_form.card"]


def test_a_field_shown_hidden_is_filled_as_a_secret_and_a_username_is_always_shown(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    form = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Sign in to Acme",
        "fields": [
            {
                "id": "username",
                "label": "Email",
                "kind": "username",
                "secret": True,
                "target": {"ref": 4},
            },
            {
                "id": "phrase",
                "label": "Recovery phrase",
                "kind": "plain",
                "secret": True,
                "target": {"label": "Password"},
            },
        ],
    }

    session, card = _asked(fake_openai, rpc, form)

    [checked] = [
        each.body
        for each in fake_cloud_computer.requests
        if each.path == "/browser/fill-private/preflight"
    ]
    assert [(f["id"], f["kind"]) for f in checked["fields"]] == [
        ("username", "username"),
        ("phrase", "other_secret"),
    ]
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == [card]
    assert [(f["id"], f["secret"]) for f in card["fields"]] == [
        ("username", False),
        ("phrase", True),
    ]


def test_a_secret_typed_into_the_form_is_blanked_when_a_page_shows_it_later(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, asked = _asked(fake_openai, rpc)
    welcome = "https://app.acme-widgets.example/welcome"
    echoed = f"[7]<p />Your new password is {PASSWORD}. Your email is {USERNAME}."
    fake_cloud_computer.page(welcome, title="Welcome to Acme", snapshot=echoed)

    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": welcome}, call_id="welcome"))
    fake_openai.reply("Signed in to Acme.")
    rpc.call(
        "secure_form.submit",
        {"form_id": asked["id"], "values": {"username": USERNAME, "password": PASSWORD}},
    )
    rpc.events_until_complete(session_id=session)

    [read] = [
        json.dumps(outputs["welcome"])
        for outputs in map(_outputs, fake_openai.requests)
        if "welcome" in outputs
    ][-1:]
    assert PASSWORD not in json.dumps(fake_openai.requests)
    assert "Your new password is [REDACTED]." in read
    assert USERNAME in read


def test_a_code_form_submits_once_filled_and_shows_no_explanation(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    code = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Enter your Acme code",
        "submit_after_fill": True,
        "fields": [{"id": "code", "label": "Code", "kind": "otp", "target": {"label": "Code"}}],
    }
    session, asked = _asked(fake_openai, rpc, code)
    assert (asked["code_only"], asked["submit_after_fill"]) == (True, True)
    assert asked["fields"][0]["secret"] is True

    fake_openai.reply("Signed in.")
    rpc.call("secure_form.submit", {"form_id": asked["id"], "values": {"code": "482913"}})
    rpc.events_until_complete(session_id=session)

    [typed] = _fills(fake_cloud_computer)
    assert typed["submit_after_fill"] is True
    assert _receipt(fake_openai)["submitted"] is True


def test_a_second_submit_while_the_first_fills_types_nothing_and_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    code = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Enter your Acme code",
        "submit_after_fill": True,
        "fields": [{"id": "code", "label": "Code", "kind": "otp", "target": {"label": "Code"}}],
    }
    session, asked = _asked(fake_openai, rpc, code)
    fake_openai.reply("Signed in.")
    answer = {"form_id": asked["id"], "values": {"code": "482913"}}
    hold = fake_cloud_computer.private_fill_hold = Hold()
    first = rpc.send("secure_form.submit", answer)
    hold.wait_reached()
    # Without the claim the second would reach the fill too: let it go after a while so a test
    # of the old behaviour fails instead of hanging.
    safety = threading.Timer(10, hold.release)
    safety.start()
    try:
        with pytest.raises(RpcError, match="already being submitted"):
            rpc.call("secure_form.submit", answer)
        with pytest.raises(RpcError, match="already being submitted"):
            rpc.call("secure_form.dismiss", {"form_id": asked["id"]})
    finally:
        hold.release()
        safety.cancel()
    filled = rpc.answer(first)["form"]
    rpc.events_until_complete(session_id=session)

    assert filled["state"] == "filled"
    assert len(_fills(fake_cloud_computer)) == 1


def test_dismissing_the_form_is_a_no_and_the_run_carries_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, asked = _asked(fake_openai, rpc)

    fake_openai.reply("OK, I won't sign in.")
    dismissed = rpc.call("secure_form.dismiss", {"form_id": asked["id"]})["form"]
    rpc.events_until_complete(session_id=session)

    assert dismissed["state"] == "declined"
    assert "they declined" in _told(fake_openai)
    assert "Don't ask for it again now" in _told(fake_openai)
    assert not _fills(fake_cloud_computer)
    with pytest.raises(RpcError, match="no longer waits"):
        rpc.call("secure_form.submit", {"form_id": asked["id"], "values": {}})


def test_the_users_next_message_ends_the_waiting_form_and_the_run_reads_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, asked = _asked(fake_openai, rpc)

    fake_openai.reply("OK, I'll leave Acme for now.")
    events = rpc.submit(session, "Never mind, skip Acme")

    [ended] = [e["payload"]["form"] for e in events if e["type"] == "secure_form.card"]
    assert ended["state"] == "ended"
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == [ended]
    told = _told(fake_openai)
    assert 'Secure Form "Sign in to Acme"' in told
    assert "wrote in the chat instead" in told
    assert "question" not in told
    assert "]\nNever mind, skip Acme" in told
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history if m["role"] == "rep"] == [
        "Sign in to Acme for me",
        "Never mind, skip Acme",
    ]
    assert not _fills(fake_cloud_computer)
    with pytest.raises(RpcError, match="no longer waits"):
        rpc.call("secure_form.submit", {"form_id": asked["id"], "values": {}})


def test_doing_it_on_the_screen_takes_over_and_hand_back_carries_the_run_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, asked = _asked(fake_openai, rpc)

    on_screen = rpc.call("secure_form.on_screen", {"form_id": asked["id"]})["form"]
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    fake_openai.reply("You're signed in; carrying on.")
    handed = rpc.call("screen.hand_back", {"session_id": session, "continue_session": True})
    rpc.events_until_complete(session_id=session)

    assert on_screen["state"] == "on_screen"
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "sign-in")
    assert any(each.path == "/screen/take-over" for each in fake_cloud_computer.requests)
    assert handed["continuation"] == "queued"
    assert "on the Screen themselves" in json.dumps(fake_openai.requests[-1]["input"])
    assert not _fills(fake_cloud_computer)


def test_a_missed_field_is_remapped_from_its_held_value_and_dropped_once_the_run_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    session, asked = _asked(fake_openai, rpc)
    fake_cloud_computer.private_fill = PrivateFillReceipt(
        fields=(
            FieldReceipt("username", "filled"),
            FieldReceipt("password", "missing", None, "Atlas couldn't find this field."),
        )
    )
    remap = {"form_id": asked["id"], "fields": [{"id": "password", "ref": 5}]}

    def the_field_is_found_from_now_on(_request: Json) -> bool:
        fake_cloud_computer.private_fill = None
        return True

    fake_openai.reply(
        ToolCall("RemapSecureFormFields", remap, call_id="remap"),
        when=the_field_is_found_from_now_on,
    )
    fake_openai.reply(ToolCall("RemapSecureFormFields", remap, call_id="again"))
    fake_openai.reply("Signed in.")
    rpc.call(
        "secure_form.submit",
        {"form_id": asked["id"], "values": {"username": USERNAME, "password": PASSWORD}},
    )
    rpc.events_until_complete(session_id=session)

    told = _receipt(fake_openai)
    assert told["fields"][1]["status"] == "missing"
    assert "password" in told["next"] and "RemapSecureFormFields" in told["next"]
    first, second = _fills(fake_cloud_computer)
    # The remap carries the field's kind, so the password still goes only into a password field.
    assert second["fields"] == [
        {"id": "password", "kind": "password", "target": {"ref": 5}, "value": PASSWORD}
    ]
    outputs = _outputs(fake_openai.requests[-1])
    assert outputs["remap"]["fields"] == [{"id": "password", "status": "filled"}]
    assert "no value any more" in outputs["again"]["error"]
    assert PASSWORD not in json.dumps(fake_openai.requests)
    assert secure_form_fills.held_fields(asked["id"], clock.now.timestamp()) == []
    assert len(first["fields"]) == 2


def test_a_background_runs_sign_in_is_a_login_cards_form_on_approvals(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Atlas's own check never shows a form itself: it leaves a login card, whose own sign-in
    work holds the form on Approvals and carries on with the user's Submit
    (docs/specs/2026-10-29-cloud-computer.md, Routines and logins)."""
    card_id, form = _login_card_form(fake_openai, rpc)
    card = rpc.call("execution.get", {"task_id": card_id})["card"]

    assert (form["reason"], form["state"]) == ("Sign in to Acme", "waiting")
    assert card["needs_you"] is True
    fake_openai.reply("Signed in to Acme.", when=_signing_in)
    rpc.call(
        "secure_form.submit",
        {"form_id": form["id"], "values": {"username": USERNAME, "password": PASSWORD}},
    )
    _until(rpc, card_id, "completed")

    assert [field["value"] for field in _fills(fake_cloud_computer)[0]["fields"]] == [
        USERNAME,
        PASSWORD,
    ]
    assert "Filled 2 of 2 fields of the Secure Form." in json.dumps(fake_openai.requests[-1])
    assert PASSWORD not in json.dumps(fake_openai.requests)
    after = rpc.call("execution.get", {"task_id": card_id})["card"]
    assert after["secure_forms"][0]["state"] == "filled"


def _login_card_form(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    """A routine's run that left a login card for the Acme sign-in, the user's Continue on it, and
    the card's own sign-in work waiting on its Secure Form: the card's id and the form."""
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
    _until(rpc, task_id, "completed")
    [card_id] = {
        _outputs(request)["card"]["login_card"]
        for request in fake_openai.requests
        if "card" in _outputs(request)
    }
    assert rpc.call("task.continue", {"task_id": card_id})["accepted"]
    deadline = time.monotonic() + HANG_GUARD
    while not (forms := rpc.call("execution.get", {"task_id": card_id})["card"]["secure_forms"]):
        assert time.monotonic() < deadline, "The card's sign-in never asked for the login."
        time.sleep(0.02)
    _until(rpc, card_id, "waiting")
    [form] = forms
    return card_id, form


def test_a_login_cards_sign_in_fills_the_login_saved_for_its_site_once_the_user_continues(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A routine wakes its chat, which signs in with the saved Vault login first: the
    card's own sign-in work does the same once the user's Continue puts them there."""
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    login = {"sites": [SIGN_IN], "username": USERNAME, "password": PASSWORD}
    entry_id = rpc.call("vault.save_login", {"login": login})["id"]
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
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    _until(rpc, task_id, "completed")
    [card_id] = {
        _outputs(request)["card"]["login_card"]
        for request in fake_openai.requests
        if "card" in _outputs(request)
    }
    assert not _fills(fake_cloud_computer)

    fields = [
        {"reference": f"vault.{entry_id}.username", "ref": 4},
        {"reference": f"vault.{entry_id}.password", "ref": 5},
    ]
    fake_openai.reply(ToolCall("OpenUrl", {"url": SIGN_IN}), when=_signing_in)
    fake_openai.reply(ToolCall("ListVaultEntries", {}), when=_signing_in)
    fake_openai.reply(
        ToolCall("FillVaultLogin", {"fields": fields}, call_id="fill"), when=_signing_in
    )
    fake_openai.reply(ToolCall("ClickElement", {"ref": 6}), when=_signing_in)
    fake_openai.reply(ToolCall("ReportSignedIn", {}), when=_signing_in)
    fake_openai.reply("Signed in to Acme.", when=_signing_in)
    assert rpc.call("task.continue", {"task_id": card_id})["accepted"]
    _until(rpc, card_id, "completed")

    [typed] = _fills(fake_cloud_computer)
    assert [field["value"] for field in typed["fields"]] == [USERNAME, PASSWORD]
    filled = next(
        outputs["fill"] for outputs in map(_outputs, fake_openai.requests) if "fill" in outputs
    )
    assert filled["message"] == "Filled the sign-in fields."
    assert not rpc.call("execution.get", {"task_id": card_id})["card"]["secure_forms"]
    assert PASSWORD not in json.dumps(fake_openai.requests)


def _signing_in(body: Json) -> bool:
    """A request of a login card's own sign-in work, the one background run that shows a form."""
    return any(tool.get("name") == "RequestUserForm" for tool in body.get("tools", []))


def _until(rpc: Rpc, task_id: str, status: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        [task] = [
            task
            for task in rpc.call("task.list", {"task_id": task_id})["tasks"]
            if task["id"] == task_id
        ]
        if task["status"] == status:
            return
        time.sleep(0.02)
    raise AssertionError(f"The task never got to {status}.")


def test_a_held_value_is_dropped_once_the_run_it_was_handed_to_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    session, asked = _asked(fake_openai, rpc)
    fake_cloud_computer.private_fill = PrivateFillReceipt(
        fields=(
            FieldReceipt("username", "filled"),
            FieldReceipt("password", "missing", None, "Atlas couldn't find this field."),
        )
    )

    fake_openai.reply("The password field is gone, so I stopped.")
    rpc.call(
        "secure_form.submit",
        {"form_id": asked["id"], "values": {"username": USERNAME, "password": PASSWORD}},
    )
    rpc.events_until_complete(session_id=session)

    assert "password" in _receipt(fake_openai)["next"]
    deadline = time.monotonic() + HANG_GUARD
    while secure_form_fills.held_fields(asked["id"], clock.now.timestamp()):
        assert time.monotonic() < deadline, "the held value was never dropped"
        time.sleep(0.02)


def test_a_background_tasks_held_value_is_dropped_once_the_task_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    """A login card's sign-in work runs in the background: when it ends, the value held for a
    remap goes with it, not when the window passes."""
    card_id, form = _login_card_form(fake_openai, rpc)
    fake_cloud_computer.private_fill = PrivateFillReceipt(
        fields=(
            FieldReceipt("username", "filled"),
            FieldReceipt("password", "missing", None, "Atlas couldn't find this field."),
        )
    )
    fake_openai.reply("The password field is gone, so I stopped.", when=_signing_in)

    rpc.call(
        "secure_form.submit",
        {"form_id": form["id"], "values": {"username": USERNAME, "password": PASSWORD}},
    )
    _until(rpc, card_id, "completed")

    deadline = time.monotonic() + HANG_GUARD
    while secure_form_fills.held_fields(form["id"], clock.now.timestamp()):
        assert time.monotonic() < deadline, "the held value outlived its task"
        time.sleep(0.02)


def test_the_wire_names_the_same_field_kinds_the_tool_takes() -> None:
    assert get_args(SecureFormFieldKind.__value__) == get_args(FieldKind.__value__)


def test_a_lost_code_fill_response_blocks_replay_and_leaves_screen_recovery(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    code = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Enter your Acme code",
        "submit_after_fill": True,
        "fields": [{"id": "code", "label": "Code", "kind": "otp", "target": {"label": "Code"}}],
    }
    session, asked = _asked(fake_openai, rpc, code)
    answer = {"form_id": asked["id"], "values": {"code": "482913"}}
    fake_cloud_computer.times_out_next("/browser/fill-private")

    with pytest.raises(RpcError, match="page may hold"):
        rpc.call("secure_form.submit", answer)

    [uncertain] = rpc.call("secure_form.list", {"session_id": session})["forms"]
    assert uncertain["state"] == "uncertain"
    with pytest.raises(RpcError, match="may already have been filled"):
        rpc.call("secure_form.submit", answer)
    assert len(_fills(fake_cloud_computer)) == 1

    recovered = rpc.call("secure_form.on_screen", {"form_id": asked["id"]})["form"]
    assert recovered["state"] == "on_screen"


def test_a_known_refusal_still_allows_the_user_to_submit_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, asked = _asked(fake_openai, rpc)
    answer = {"form_id": asked["id"], "values": {"username": USERNAME, "password": PASSWORD}}
    fake_cloud_computer.refuse_next("/browser/fill-private", 409, "The page is on another site.")

    with pytest.raises(RpcError, match="another site"):
        rpc.call("secure_form.submit", answer)

    [waiting] = rpc.call("secure_form.list", {"session_id": session})["forms"]
    assert waiting["state"] == "waiting"
    fake_openai.reply("Signed in.")
    filled = rpc.call("secure_form.submit", answer)["form"]
    rpc.events_until_complete(session_id=session)
    assert filled["state"] == "filled"


def test_dismissing_an_uncertain_code_fill_preserves_the_unknown_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    code = {
        "origin": "https://app.acme-widgets.example",
        "reason": "Enter your Acme code",
        "submit_after_fill": True,
        "fields": [{"id": "code", "label": "Code", "kind": "otp", "target": {"label": "Code"}}],
    }
    session, asked = _asked(fake_openai, rpc, code)
    fake_cloud_computer.times_out_next("/browser/fill-private")
    with pytest.raises(RpcError, match="page may hold"):
        rpc.call("secure_form.submit", {"form_id": asked["id"], "values": {"code": "482913"}})

    fake_openai.reply("I'll check the page before going on.")
    dismissed = rpc.call("secure_form.dismiss", {"form_id": asked["id"]})["form"]
    rpc.events_until_complete(session_id=session)

    told = _told(fake_openai)
    assert dismissed["state"] == "declined"
    assert "fill outcome is unknown" in told
    assert "code may already have been submitted" in told
    assert "Read the page freshly before any further input" in told
    assert "don't repeat the fill or submit" in told
    assert "Don't ask for it again now" in told
    assert "482913" not in told
    assert len(_fills(fake_cloud_computer)) == 1


def test_a_submission_claim_survives_its_connection_closing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, clock: MovableClock
) -> None:
    session, asked = _asked(fake_openai, rpc)
    with closing(connect()) as database:
        assert secure_forms.begin_submission(database, asked["id"], now=clock.now.timestamp())

    [uncertain] = rpc.call("secure_form.list", {"session_id": session})["forms"]
    assert uncertain["state"] == "uncertain"
    assert uncertain["savable"] is False
    with pytest.raises(RpcError, match="may already have been filled"):
        rpc.call(
            "secure_form.submit",
            {"form_id": asked["id"], "values": {"username": USERNAME, "password": PASSWORD}},
        )
    assert not _fills(fake_cloud_computer)
