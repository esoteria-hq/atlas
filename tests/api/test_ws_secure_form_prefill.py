"""Pre-filled Secure Form fields: non-secret defaults pass through, secret defaults and
secret-shaped values are refused."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from atlas.secure_form_fields import FormField
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_secure_form import LOGIN_FORM, SIGN_IN, SIGN_IN_PAGE, USERNAME
from tests.api.tool_runs import script_browser_step
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SIGN_IN, title="Sign in to Acme", snapshot=SIGN_IN_PAGE)


def _outputs(request: Json) -> dict[str, Json]:
    return {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(request)
        if item["type"] == "function_call_output"
    }


@pytest.mark.parametrize(
    "kind", ["password", "otp", "card_number", "security_code", "other_secret"]
)
def test_secret_kinds_reject_non_empty_default_value(kind: str) -> None:
    with pytest.raises(ValidationError, match="default_value"):
        FormField.model_validate(
            {
                "id": "secret",
                "label": "Secret",
                "kind": kind,
                "target": {"ref": 5},
                "default_value": "not-allowed",
            }
        )


def test_plain_field_marked_secret_rejects_default_value() -> None:
    with pytest.raises(ValidationError, match="default_value"):
        FormField.model_validate(
            {
                "id": "token",
                "label": "Token",
                "kind": "plain",
                "secret": True,
                "target": {"ref": 5},
                "default_value": "not-allowed",
            }
        )


def test_username_and_plain_fields_accept_default_value() -> None:
    user = FormField.model_validate(
        {
            "id": "username",
            "label": "Email",
            "kind": "username",
            "target": {"ref": 4},
            "default_value": USERNAME,
        }
    )
    plain = FormField.model_validate(
        {
            "id": "account",
            "label": "Account",
            "kind": "plain",
            "target": {"ref": 4},
            "default_value": "AC-100",
        }
    )
    assert user.default_value == USERNAME
    assert plain.default_value == "AC-100"


def test_secret_shaped_default_value_is_refused_before_preflight(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    smuggled = {
        **LOGIN_FORM,
        "fields": [
            {
                **LOGIN_FORM["fields"][0],
                "default_value": "ghp_1234567890abcdef1234567890abcdef1234",
            },
            LOGIN_FORM["fields"][1],
        ],
    }
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": SIGN_IN}, call_id="open"))
    fake_openai.reply(ToolCall("RequestUserForm", smuggled, call_id="form"))
    fake_openai.reply("I won't pre-fill secrets.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Sign in to Acme")

    assert "Keep values out" in _outputs(fake_openai.requests[-1])["form"]["error"]
    assert rpc.call("secure_form.list", {"session_id": session})["forms"] == []
    assert not [
        r for r in fake_cloud_computer.requests if r.path == "/browser/fill-private/preflight"
    ]
