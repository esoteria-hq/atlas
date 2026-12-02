"""Twilio SMS setup, exact sends and signed callbacks through public engine interfaces."""

import base64
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from atlas import config
from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.left_out_pages import left_out

type Json = dict[str, Any]

ACCOUNT = "AC11111111111111111111111111111111"
KEY_SID = "SK22222222222222222222222222222222"
NUMBER = "+14155550100"
MESSAGE = "SM33333333333333333333333333333333"
BASE = f"https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT}"


class TwilioApi:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.replies: dict[tuple[str, str], tuple[int, Json]] = {}
        self.number_account = ACCOUNT
        self.number = NUMBER
        self.sms = True

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if reply := self.replies.get((request.method, str(request.url))):
            return httpx.Response(reply[0], json=reply[1])
        if request.url.path.endswith("/IncomingPhoneNumbers.json"):
            assert request.url.params["PhoneNumber"] == NUMBER
            assert (
                base64.b64decode(request.headers["authorization"][6:]).decode()
                == f"{KEY_SID}:api-key-secret"
            )
            return httpx.Response(
                200,
                json={
                    "incoming_phone_numbers": [
                        {
                            "account_sid": self.number_account,
                            "phone_number": self.number,
                            "capabilities": {"sms": self.sms},
                        }
                    ]
                },
            )
        if request.url == f"https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT}.json":
            assert (
                base64.b64decode(request.headers["authorization"][6:]).decode()
                == f"{ACCOUNT}:webhook-auth-token"
            )
            return httpx.Response(200, json={"sid": ACCOUNT, "status": "active"})
        raise AssertionError(f"Unexpected Twilio request: {request.method} {request.url}")


def twilio_providers(vendor: TwilioApi) -> Providers:
    """Use an independent HTTP boundary for setup and actual selected-account execution."""
    return Providers(
        Provider(
            OAuthApp("twilio", "Twilio", "", "", "", "", ()),
            httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
        )
    )


@pytest.fixture
def twilio_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TwilioApi]]:
    vendor = TwilioApi()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=twilio_providers(vendor), run_briefs=False
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), vendor


def connect_twilio(rpc: Rpc) -> Json:
    """Verify an account API key, its SMS number and a separate private webhook Auth Token."""
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "twilio",
            "key": "api-key-secret",
            "settings": {"account_sid": ACCOUNT, "api_key_sid": KEY_SID, "from_number": NUMBER},
            "secrets": {"webhook_auth_token": "webhook-auth-token"},
        },
    )
    assert added["refused"] is None, added
    return added["connection"]


def test_twilio_setup_verifies_selected_number_and_keeps_the_webhook_token_private(
    twilio_engine: tuple[Rpc, TwilioApi],
) -> None:
    rpc, vendor = twilio_engine
    connection = connect_twilio(rpc)
    assert connection["provider"] == "twilio"
    public = json.dumps(rpc.call("connection.list"))
    assert "api-key-secret" not in public and "webhook-auth-token" not in public
    assert any(r.url.path.endswith("IncomingPhoneNumbers.json") for r in vendor.requests)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("account_sid", "ACwrong"),
        ("api_key_sid", "SKwrong"),
        ("from_number", "whatsapp:+14155550100"),
        ("from_number", "14155550100"),
    ],
)
def test_twilio_rejects_invalid_or_unsupported_account_assets_without_network(
    twilio_engine: tuple[Rpc, TwilioApi], field: str, value: str
) -> None:
    rpc, vendor = twilio_engine
    settings = {"account_sid": ACCOUNT, "api_key_sid": KEY_SID, "from_number": NUMBER, field: value}
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "twilio",
            "key": "api-key-secret",
            "settings": settings,
            "secrets": {"webhook_auth_token": "webhook-auth-token"},
        },
    )
    assert added["connection"] is None and added["refused"]
    assert vendor.requests == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("number_account", "AC44444444444444444444444444444444"),
        ("number", "+14155550199"),
        ("sms", False),
    ],
)
def test_twilio_setup_requires_actual_account_number_ownership_and_sms_capability(
    twilio_engine: tuple[Rpc, TwilioApi], field: str, value: object
) -> None:
    rpc, vendor = twilio_engine
    setattr(vendor, field, value)
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "twilio",
            "key": "api-key-secret",
            "settings": {"account_sid": ACCOUNT, "api_key_sid": KEY_SID, "from_number": NUMBER},
            "secrets": {"webhook_auth_token": "webhook-auth-token"},
        },
    )
    assert added["connection"] is None and added["refused"]
    assert rpc.call("connection.list")["connections"] == []


def test_twilio_wrong_private_auth_token_never_persists_a_connected_account(
    twilio_engine: tuple[Rpc, TwilioApi],
) -> None:
    rpc, vendor = twilio_engine
    vendor.replies[("GET", f"https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT}.json")] = (
        401,
        {"code": 20003, "message": "Authenticate"},
    )
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "twilio",
            "key": "api-key-secret",
            "settings": {"account_sid": ACCOUNT, "api_key_sid": KEY_SID, "from_number": NUMBER},
            "secrets": {"webhook_auth_token": "wrong-token"},
        },
    )
    assert added["connection"] is None and "Auth Token" in added["refused"]
    assert rpc.call("connection.list")["connections"] == []


def sms(**changes: object) -> Json:
    """An independent provider message response in the selected SMS account and number."""
    return {
        "sid": MESSAGE,
        "account_sid": ACCOUNT,
        "from": NUMBER,
        "to": "+14155550123",
        "body": "Hello Priya",
        "status": "queued",
        "num_media": "0",
        **changes,
    }


@pytest.mark.parametrize(
    ("action", "bound"), [("list_messages", "From"), ("list_received_messages", "To")]
)
def test_twilio_lists_only_the_selected_sms_direction_with_safe_pagination(
    twilio_engine: tuple[Rpc, TwilioApi], fake_openai: FakeOpenAI, action: str, bound: str
) -> None:
    rpc, vendor = twilio_engine
    connect_twilio(rpc)
    page = (
        sms()
        if bound == "From"
        else sms(**{"from": "+14155550123", "to": NUMBER, "direction": "inbound"})
    )
    url = str(
        httpx.URL(
            BASE + "/Messages.json", params={"PageSize": 5, "PageToken": "page-two", bound: NUMBER}
        )
    )
    vendor.replies[("GET", url)] = (
        200,
        {
            "messages": [page],
            "next_page_uri": f"/2010-04-01/Accounts/{ACCOUNT}/Messages.json?PageToken=page-three",
        },
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "twilio", "action": action, "arguments": {"PageSize": 5, "PageToken": "page-two"}},
    )
    assert result["response"]["messages"][0]["sid"] == MESSAGE
    assert "PageToken=page-three" in result["response"]["next_page_uri"]
    assert vendor.requests[-1].url == url


@pytest.mark.parametrize(
    "wrong",
    [
        {"account_sid": "AC44444444444444444444444444444444"},
        {"from": "+14155550199"},
        {"from": "whatsapp:+14155550100"},
        {"num_media": "1"},
    ],
)
def test_twilio_message_read_refuses_other_account_number_or_channel_results(
    twilio_engine: tuple[Rpc, TwilioApi], fake_openai: FakeOpenAI, wrong: Json
) -> None:
    rpc, vendor = twilio_engine
    connect_twilio(rpc)
    vendor.replies[("GET", BASE + f"/Messages/{MESSAGE}.json")] = (200, sms(**wrong))
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "twilio", "action": "get_message", "arguments": {"Sid": MESSAGE}},
    )
    assert "outside" in result["error"] and "response" not in result


@pytest.mark.parametrize(
    "extra",
    [
        {"From": "+14155550199"},
        {"AccountSid": "AC44444444444444444444444444444444"},
        {"StatusCallback": "https://other.example/events"},
        {"MediaUrl": ["https://other.example/image.png"]},
        {"SendAt": "2027-01-01T00:00:00Z"},
    ],
)
def test_twilio_rejects_sender_account_callback_media_and_schedule_overrides(
    twilio_engine: tuple[Rpc, TwilioApi], fake_openai: FakeOpenAI, extra: Json
) -> None:
    rpc, vendor = twilio_engine
    connect_twilio(rpc)
    before = len(vendor.requests)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "twilio",
            "action": "send_message",
            "arguments": {"To": "+14155550123", "Body": "Hello Priya", **extra},
        },
    )
    assert "error" in result and len(vendor.requests) == before


@pytest.mark.parametrize("app", ["twilio", "Twilio"])
def test_twilio_sending_waits_for_review_and_posts_the_exact_bound_form(
    twilio_engine: tuple[Rpc, TwilioApi], fake_openai: FakeOpenAI, app: str
) -> None:
    rpc, vendor = twilio_engine
    connected = connect_twilio(rpc)
    vendor.replies[("POST", BASE + "/Messages.json")] = (201, sms())
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": app,
                "action": "send_message",
                "arguments": {"To": "+14155550123", "Body": "Hello Priya"},
            },
            call_id="sms-send",
        )
    )
    fake_openai.reply("Review the SMS.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send this exact SMS to Priya"))
    assert not any(r.method == "POST" for r in vendor.requests)
    lines = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
    assert lines["To"] == "+14155550123" and lines["Body"] == "Hello Priya"
    decide(rpc, card, "approve")
    finished = updates_until_settled(rpc)[-1]
    assert finished["status"] == "sent", finished
    assert finished["provider_accepted"] == "Twilio"
    assert finished["result_id"] == MESSAGE
    listed = rpc.call("approval.list", {"include_recent": True})["cards"]
    receipt = next(item for item in listed if item["id"] == card["id"])
    assert (receipt["provider_accepted"], receipt["result_id"]) == ("Twilio", MESSAGE)
    [sent] = [r for r in vendor.requests if r.method == "POST"]
    assert sent.headers["content-type"] == "application/x-www-form-urlencoded"
    assert httpx.QueryParams(sent.content.decode())["From"] == NUMBER
    assert httpx.QueryParams(sent.content.decode())["Body"] == "Hello Priya"
    assert "webhook-auth-token" not in sent.content.decode()
    with pytest.raises(RpcError):
        rpc.call(
            "connection.update",
            {"connection_id": connected["id"], "settings": {"from_number": "+14155550199"}},
        )


def test_twilio_never_texts_someone_left_out_however_their_number_is_written(
    twilio_engine: tuple[Rpc, TwilioApi], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = twilio_engine
    connect_twilio(rpc)
    config.save_rep_timezone("America/Los_Angeles")
    left_out("(415) 555-0123", by="them", why="STOP", name="Priya Rao")

    refused, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "twilio",
            "action": "send_message",
            "arguments": {"To": "+14155550123", "Body": "Hello Priya"},
        },
    )

    assert refused["error"] == (
        "Atlas leaves Priya Rao (+14155550123) out of every draft: they asked not to be written"
        " to (STOP)."
    )
    assert not any(r.method == "POST" for r in vendor.requests)


def test_twilio_send_on_a_card_made_before_they_were_left_out_sends_nothing(
    twilio_engine: tuple[Rpc, TwilioApi], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = twilio_engine
    connect_twilio(rpc)
    vendor.replies[("POST", BASE + "/Messages.json")] = (201, sms())
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "twilio",
                "action": "send_message",
                "arguments": {"To": "+14155550123", "Body": "Hello Priya"},
            },
            call_id="sms-send",
        )
    )
    fake_openai.reply("Review the SMS.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send this exact SMS to Priya"))
    left_out("+1 415-555-0123", by="them", why="STOP", name="Priya Rao")

    decide(rpc, card, "approve")

    finished = updates_until_settled(rpc)[-1]
    assert finished["status"] == "failed"
    assert "Priya Rao" in finished["problem"]
    assert not any(r.method == "POST" for r in vendor.requests)
