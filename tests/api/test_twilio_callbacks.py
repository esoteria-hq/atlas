"""Signed Twilio SMS evidence reaches durable selected-account reads without sending replies."""

import base64
import hashlib
import hmac
from collections.abc import Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.test_ws_twilio_messaging import (
    ACCOUNT,
    BASE,
    MESSAGE,
    NUMBER,
    TwilioApi,
    sms,
    twilio_providers,
)
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture
def twilio_callback_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient, TwilioApi]]:
    paths.config_file().write_text("messaging:\n  public_url: https://atlas.acme.test\n")
    vendor = TwilioApi()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=twilio_providers(vendor), run_briefs=False
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def setup(rpc: Rpc) -> tuple[str, str]:
    """Read the public setup instructions returned for this verified SMS connection."""
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "twilio",
            "key": "api-key-secret",
            "settings": {
                "account_sid": ACCOUNT,
                "api_key_sid": "SK22222222222222222222222222222222",
                "from_number": NUMBER,
            },
            "secrets": {"webhook_auth_token": "webhook-auth-token"},
        },
    )
    assert added["refused"] is None, added
    callback = added["setup"]["callback_url"]
    assert callback.startswith("https://atlas.acme.test/events/twilio/")
    return added["connection"]["id"], callback


def signed(url: str, raw: bytes, token: str = "webhook-auth-token") -> dict[str, str]:
    """Generate the external legacy protocol signature over every raw form value."""
    pairs = parse_qsl(raw.decode(), keep_blank_values=True)
    values = {name: sorted({value for field, value in pairs if field == name}) for name, _ in pairs}
    message = url + "".join(name + value for name in sorted(values) for value in values[name])
    signature = base64.b64encode(
        hmac.new(token.encode(), message.encode(), hashlib.sha1).digest()
    ).decode()
    return {"Content-Type": "application/x-www-form-urlencoded", "X-Twilio-Signature": signature}


def inbound(**changed: str) -> bytes:
    """The documented inbound SMS envelope, with a private-account-bound destination."""
    return urlencode(
        {
            "AccountSid": ACCOUNT,
            "MessageSid": MESSAGE,
            "SmsStatus": "received",
            "From": "+14155550123",
            "To": NUMBER,
            "Body": " Hello Priya ",
            "NumMedia": "0",
            **changed,
        }
    ).encode()


def test_signed_inbound_is_durable_deduplicated_and_never_sends_a_reply(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, vendor = twilio_callback_engine
    connection, callback = setup(rpc)
    raw = inbound() + b"&FutureField=z&FutureField=a&FutureField=z"
    for _ in range(2):
        response = browser.post(callback, content=raw, headers=signed(callback, raw))
        assert response.status_code == 200
        assert "<Response" in response.text
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "twilio", "connection": connection, "message_id": MESSAGE},
    )
    assert len(result["events"]) == 1
    assert result["events"][0]["body"] == " Hello Priya "
    assert result["events"][0]["direction"] == "inbound"
    assert not any(request.method == "POST" for request in vendor.requests)


@pytest.mark.parametrize(
    "failure",
    [
        "missing",
        "wrong_key",
        "changed_body",
        "changed_query",
        "wrong_account",
        "wrong_number",
        "duplicate_identity",
    ],
)
def test_callback_refuses_bad_authentication_or_wrong_selected_assets_without_an_event(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi], fake_openai: FakeOpenAI, failure: str
) -> None:
    rpc, browser, _ = twilio_callback_engine
    connection, callback = setup(rpc)
    raw = inbound()
    headers = signed(callback, raw)
    target = callback
    if failure == "missing":
        headers.pop("X-Twilio-Signature")
    elif failure == "wrong_key":
        headers = signed(callback, raw, "api-key-secret")
    elif failure == "changed_body":
        raw += b"&FutureField=changed"
    elif failure == "changed_query":
        target += "?changed=1"
    elif failure == "wrong_account":
        raw = inbound(AccountSid="AC44444444444444444444444444444444")
        headers = signed(callback, raw)
    elif failure == "wrong_number":
        raw = inbound(To="+14155550199")
        headers = signed(callback, raw)
    else:
        raw += b"&MessageSid=SM44444444444444444444444444444444"
        headers = signed(callback, raw)
    response = browser.post(target, content=raw, headers=headers)
    assert response.status_code in {400, 401, 403}
    result, _ = run_tool(
        fake_openai, rpc, "ListMessagingEvents", {"provider": "twilio", "connection": connection}
    )
    assert result["events"] == []


def test_old_status_evidence_does_not_regress_delivered_message(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, _ = twilio_callback_engine
    connection, callback = setup(rpc)
    for status in ("delivered", "sent", "delivered"):
        raw = urlencode(
            {
                "AccountSid": ACCOUNT,
                "MessageSid": MESSAGE,
                "MessageStatus": status,
                "From": NUMBER,
                "To": "+14155550123",
            }
        ).encode()
        response = browser.post(callback, content=raw, headers=signed(callback, raw))
        assert response.status_code == 200
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "twilio", "connection": connection, "message_id": MESSAGE},
    )
    assert result["delivery_status"] == "delivered"
    assert len(result["events"]) == 2


def test_disconnecting_a_number_refuses_its_old_callback(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi],
) -> None:
    rpc, browser, _ = twilio_callback_engine
    connection, callback = setup(rpc)
    rpc.call("connection.remove", {"connection_id": connection})
    raw = inbound()
    response = browser.post(callback, content=raw, headers=signed(callback, raw))
    assert response.status_code in {403, 404}


def test_configured_callback_url_is_used_instead_of_untrusted_host_headers(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi],
) -> None:
    rpc, browser, _ = twilio_callback_engine
    _, callback = setup(rpc)
    raw = inbound()
    headers = signed(callback, raw) | {
        "Host": "attacker.example",
        "X-Forwarded-Host": "attacker.example",
    }
    response = browser.post(urlsplit(callback).path, content=raw, headers=headers)
    assert response.status_code == 200


def test_signature_preserves_the_original_query_and_form_encoding(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi],
) -> None:
    rpc, browser, _ = twilio_callback_engine
    _, callback = setup(rpc)
    callback += "?escaped=%2F&space=+&escaped=%2f"
    raw = inbound(Body="Plus + and Unicode café")
    response = browser.post(callback, content=raw, headers=signed(callback, raw))
    assert response.status_code == 200


def test_missing_status_addresses_require_a_previously_accepted_exact_outbound_message(
    twilio_callback_engine: tuple[Rpc, TestClient, TwilioApi], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, vendor = twilio_callback_engine
    connection, callback = setup(rpc)
    raw = urlencode(
        {"AccountSid": ACCOUNT, "MessageSid": MESSAGE, "MessageStatus": "delivered"}
    ).encode()
    assert browser.post(callback, content=raw, headers=signed(callback, raw)).status_code == 403
    vendor.replies[("POST", BASE + "/Messages.json")] = (201, sms())
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "twilio",
                "action": "send_message",
                "arguments": {"To": "+14155550123", "Body": "Hello Priya"},
            },
        )
    )
    fake_openai.reply("Review the SMS.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send this exact SMS to Priya"))
    assert not any(request.method == "POST" for request in vendor.requests)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = [request for request in vendor.requests if request.method == "POST"]
    assert httpx.QueryParams(sent.content.decode())["StatusCallback"] == callback
    assert browser.post(callback, content=raw, headers=signed(callback, raw)).status_code == 200
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "twilio", "connection": connection, "message_id": MESSAGE},
    )
    assert result["delivery_status"] == "delivered"
    [status] = [event for event in result["events"] if event["direction"] == "status"]
    assert status["from"] == NUMBER and status["to"] == "+14155550123"


def test_callback_evidence_and_deduplication_survive_engine_restart(
    fake_openai: FakeOpenAI,
) -> None:
    paths.config_file().write_text("messaging:\n  public_url: https://atlas.acme.test\n")
    vendor = TwilioApi()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=twilio_providers(vendor), run_briefs=False
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        connection, callback = setup(Rpc(socket))
        raw = inbound()
        assert browser.post(callback, content=raw, headers=signed(callback, raw)).status_code == 200
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=twilio_providers(vendor), run_briefs=False
            )
        ) as restarted,
        restarted.websocket_connect("/ws") as socket,
    ):
        assert (
            restarted.post(callback, content=raw, headers=signed(callback, raw)).status_code == 200
        )
        result, _ = run_tool(
            fake_openai,
            Rpc(socket),
            "ListMessagingEvents",
            {"provider": "twilio", "connection": connection, "message_id": MESSAGE},
        )
        assert len(result["events"]) == 1
        assert result["events"][0]["body"] == " Hello Priya "
