"""WhatsApp account setup and signed callback behavior through public engine interfaces."""

import hashlib
import hmac
import json
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.left_out_pages import left_out

APP_SECRET = "meta-app-example-secret"
SETTINGS = {"waba": "7001", "phone": "8001", "app_id": "9001"}


class MetaApi:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.components = [{"type": "BODY", "text": "Hello {{1}}"}]
        self.template_status = "APPROVED"
        self.send_reply: dict[str, Any] | None = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/v26.0/9001":
            assert request.headers["authorization"] == "Bearer 9001|" + APP_SECRET
            return httpx.Response(200, json={"id": "9001"})
        assert request.headers["authorization"] == "Bearer whatsapp-example-key"
        if request.url.path == "/v26.0/7001/phone_numbers":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "8001",
                            "display_phone_number": "+1 415 555 0100",
                            "verified_name": "Acme",
                        }
                    ]
                },
            )
        if request.url.path == "/v26.0/7001/subscribed_apps":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"whatsapp_business_api_data": {"id": "9001", "name": "Acme messaging"}}
                    ]
                },
            )
        if request.url.path == "/v26.0/7001/message_templates":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "name": "hello",
                            "language": "en_US",
                            "status": self.template_status,
                            "components": self.components,
                        }
                    ]
                },
            )
        if request.method == "POST" and request.url.path == "/v26.0/8001/messages":
            if self.send_reply is not None:
                return httpx.Response(200, json=self.send_reply)
            return httpx.Response(
                200,
                json={
                    "messaging_product": "whatsapp",
                    "contacts": [{"input": "14155550200", "wa_id": "14155550200"}],
                    "messages": [{"id": "wamid.out1"}],
                },
            )
        raise AssertionError(f"Unexpected Meta request: {request.method} {request.url}")


@pytest.fixture
def whatsapp_engine(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> Iterator[tuple[Rpc, TestClient, MetaApi]]:
    paths.config_file().write_text("messaging:\n  public_url: https://atlas.acme.test\n")
    vendor = MetaApi()
    provider = Provider(
        OAuthApp(
            provider="whatsapp_business",
            name="WhatsApp Business",
            client_id="",
            client_secret="",
            authorize_url="",
            token_url="",
            scopes=(),
        ),
        httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
    )
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(provider),
                clock=clock,
                run_briefs=False,
                restart_within=0,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def connect_whatsapp(rpc: Rpc, **settings: str) -> dict[str, Any]:
    return rpc.call(
        "connection.add_key",
        {
            "connector": "whatsapp_business",
            "key": "whatsapp-example-key",
            "settings": {**SETTINGS, **settings},
            "secrets": {"app_secret": APP_SECRET},
        },
    )


def test_whatsapp_checks_waba_phone_and_app_before_connecting(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
) -> None:
    rpc, _, vendor = whatsapp_engine
    bad = connect_whatsapp(rpc, phone="other-phone")
    assert bad["connection"] is None
    connected = connect_whatsapp(rpc)
    assert connected["refused"] is None
    assert connected["connection"]["settings"] == SETTINGS
    assert APP_SECRET not in json.dumps(connected["connection"])
    assert connected["setup"]["callback_url"].startswith(
        "https://atlas.acme.test/events/whatsapp_business/"
    )
    assert all(request.method == "GET" for request in vendor.requests)


def inbound(clock: MovableClock, *, phone: str = "8001") -> bytes:
    return json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "7001",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {"phone_number_id": phone},
                                "messages": [
                                    {
                                        "id": "wamid.in1",
                                        "from": "14155550200",
                                        "timestamp": str(int(clock.now.timestamp())),
                                        "type": "text",
                                        "text": {"body": "Hi Acme"},
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
    ).encode()


def test_whatsapp_signature_and_challenge_protect_durable_inbound_events(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi], fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    rpc, browser, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    assert connected["refused"] is None
    setup = connected["setup"]
    path = urlsplit(str(setup["callback_url"])).path
    challenge = browser.get(
        path,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": setup["verification_token"],
            "hub.challenge": "challenge42",
        },
    )
    assert challenge.status_code == 200 and challenge.text == "challenge42"
    raw = inbound(clock)
    assert (
        browser.post(path, content=raw, headers={"x-hub-signature-256": "sha256=wrong"}).status_code
        == 403
    )
    signed = "sha256=" + hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    for _ in range(2):
        assert (
            browser.post(path, content=raw, headers={"x-hub-signature-256": signed}).status_code
            == 200
        )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "whatsapp_business", "connection": connected["connection"]["id"]},
    )
    assert len(result["events"]) == 1
    assert result["events"][0]["body"] == "Hi Acme"


def receive(browser: TestClient, callback: str, raw: bytes) -> None:
    signature = "sha256=" + hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    result = browser.post(
        urlsplit(callback).path, content=raw, headers={"x-hub-signature-256": signature}
    )
    assert result.status_code == 200, result.text


def propose_message(
    rpc: Rpc,
    fake: FakeOpenAI,
    action: str,
    arguments: dict[str, Any],
    app: str = "whatsapp_business",
) -> dict[str, Any]:
    fake.reply(ToolCall("RunAppAction", {"app": app, "action": action, "arguments": arguments}))
    fake.reply("Review this WhatsApp message.")
    session = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session, "Send this exact WhatsApp message"))


def template_arguments() -> dict[str, Any]:
    return {
        "to": "14155550200",
        "expected_components": [{"type": "BODY", "text": "Hello {{1}}"}],
        "template": {
            "name": "hello",
            "language": {"code": "en_US"},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": "Priya"}]}],
        },
    }


@pytest.mark.parametrize("app", ["whatsapp_business", "WhatsApp Business"])
def test_whatsapp_template_send_rechecks_snapshot_and_records_acceptance(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    app: str,
) -> None:
    rpc, _, vendor = whatsapp_engine
    connected = connect_whatsapp(rpc)
    found, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "whatsapp_business", "query": "template"}
    )
    assert found["usage_guides"]["whatsapp_business"] == "using-whatsapp-business"
    card = propose_message(rpc, fake_openai, "send_template", template_arguments(), app=app)
    assert not any(r.method == "POST" for r in vendor.requests)
    decide(rpc, card, "approve")
    finished = updates_until_settled(rpc)[-1]
    assert finished["status"] == "sent"
    assert finished["lifecycle"]["provider_accepted"] == "WhatsApp Business"
    assert finished["lifecycle"]["result_id"] == "wamid.out1"
    [sent] = [r for r in vendor.requests if r.method == "POST"]
    body = json.loads(sent.content)
    assert body == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "type": "template",
        "to": "14155550200",
        "template": template_arguments()["template"],
    }
    evidence, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {
            "provider": "whatsapp_business",
            "connection": connected["connection"]["id"],
            "message_id": "wamid.out1",
        },
    )
    assert evidence["delivery_status"] == "accepted"
    assert evidence["events"][0]["to"] == "14155550200"


@pytest.mark.parametrize("change", ["text", "status"])
def test_whatsapp_does_not_send_a_template_changed_since_review(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    change: str,
) -> None:
    rpc, _, vendor = whatsapp_engine
    connect_whatsapp(rpc)
    card = propose_message(rpc, fake_openai, "send_template", template_arguments())
    if change == "text":
        vendor.components = [{"type": "BODY", "text": "Changed {{1}}"}]
    else:
        vendor.template_status = "PAUSED"
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    assert not any(r.method == "POST" for r in vendor.requests)


def test_whatsapp_text_send_requires_recipient_inbound_and_expires_while_waiting(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc, browser, vendor = whatsapp_engine
    connected = connect_whatsapp(rpc)
    arguments = {"to": "14155550200", "text": {"body": "Hello Priya"}}
    refused, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "whatsapp_business", "action": "send_text", "arguments": arguments},
    )
    assert "24 hours" in refused["error"]
    receive(browser, connected["setup"]["callback_url"], inbound(clock))
    card = propose_message(rpc, fake_openai, "send_text", arguments)
    clock.now += timedelta(hours=25)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    assert not any(r.method == "POST" for r in vendor.requests)


def test_whatsapp_text_send_uses_the_verified_window_and_exact_body(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc, browser, vendor = whatsapp_engine
    connected = connect_whatsapp(rpc)
    receive(browser, connected["setup"]["callback_url"], inbound(clock))
    arguments = {"to": "14155550200", "text": {"body": "Hello Priya"}}
    card = propose_message(rpc, fake_openai, "send_text", arguments)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = [r for r in vendor.requests if r.method == "POST"]
    assert json.loads(sent.content) == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "type": "text",
        **arguments,
    }


LEFT_OUT = (
    "Atlas leaves Priya Rao ({}) out of every draft: the user asked it to (She asked to stop). The"
    " user can lift it by telling Atlas to write to them again."
)


@pytest.mark.parametrize(
    ("handle", "shown"),
    [("+1 (415) 555-0200", "14155550200"), ("whatsapp:+1 415 555 0200", "whatsapp:14155550200")],
)
def test_whatsapp_never_messages_someone_left_out_however_their_number_is_written(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    handle: str,
    shown: str,
) -> None:
    rpc, _, vendor = whatsapp_engine
    connect_whatsapp(rpc)
    left_out(handle, by="user", why="She asked to stop", name="Priya Rao")

    refused, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "whatsapp_business", "action": "send_template", "arguments": template_arguments()},
    )

    assert refused["error"] == LEFT_OUT.format(shown)
    assert not any(r.method == "POST" for r in vendor.requests)


def test_whatsapp_send_on_a_card_made_before_they_were_left_out_sends_nothing(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = whatsapp_engine
    connect_whatsapp(rpc)
    card = propose_message(rpc, fake_openai, "send_template", template_arguments())
    left_out("+1 (415) 555-0200", by="user", why="the user said to stop", name="Priya Rao")

    decide(rpc, card, "approve")

    finished = updates_until_settled(rpc)[-1]
    assert finished["status"] == "failed"
    assert finished["lifecycle"]["problem"] == (
        "Atlas leaves Priya Rao (14155550200) out of every draft: you asked it to (you said to"
        " stop). You can lift it by telling Atlas to write to them again."
    )
    assert not any(r.method == "POST" for r in vendor.requests)


@pytest.mark.parametrize(
    "extra",
    [
        {"phone_id": "other"},
        {"waba_id": "other"},
        {"callback": "https://other.example"},
        {"text": {"body": "Hello", "preview_url": True}},
    ],
)
def test_whatsapp_rejects_bound_asset_and_unsupported_payload_overrides(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    extra: dict[str, Any],
) -> None:
    rpc, _, vendor = whatsapp_engine
    connect_whatsapp(rpc)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "whatsapp_business",
            "action": "send_text",
            "arguments": {"to": "14155550200", "text": {"body": "Hello"}, **extra},
        },
    )
    assert "error" in result
    assert not any(r.method == "POST" for r in vendor.requests)
