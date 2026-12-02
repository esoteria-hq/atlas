"""Signed Meta evidence remains bound to the selected business, phone and credential generation."""

import hashlib
import hmac
import json
from copy import deepcopy
from typing import Any
from urllib.parse import urlencode, urlsplit

import pytest
from fastapi.testclient import TestClient

from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.test_ws_whatsapp_api import (
    APP_SECRET,
    MetaApi,
    connect_whatsapp,
    inbound,
)
from tests.api.test_ws_whatsapp_api import (
    whatsapp_engine as whatsapp_engine,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def signed(raw: bytes) -> dict[str, str]:
    """Apply the provider's external raw-body protocol, independently of the receiver."""
    return {
        "x-hub-signature-256": "sha256="
        + hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    }


def test_future_provider_time_is_refused_instead_of_opening_a_reply_window(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc, browser, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    raw = json.loads(inbound(clock))
    raw["entry"][0]["changes"][0]["value"]["messages"][0]["timestamp"] = str(
        int(clock.now.timestamp()) + 301
    )
    payload = json.dumps(raw).encode()
    response = browser.post(
        connected["setup"]["callback_url"], content=payload, headers=signed(payload)
    )
    assert response.status_code == 403
    result, _ = run_tool(fake_openai, rpc, "ListMessagingEvents", {"provider": "whatsapp_business"})
    assert result["events"] == []


@pytest.mark.parametrize("failure", ["business", "phone", "mixed_business", "mixed_phone", "body"])
def test_signed_wrong_assets_or_changed_raw_body_are_rejected_atomically(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    failure: str,
) -> None:
    rpc, browser, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    raw = json.loads(inbound(clock))
    if failure in {"business", "mixed_business"}:
        wrong = deepcopy(raw["entry"][0])
        wrong["id"] = "7002"
        raw["entry"] = [raw["entry"][0], wrong] if failure == "mixed_business" else [wrong]
    elif failure in {"phone", "mixed_phone"}:
        changes = raw["entry"][0]["changes"]
        wrong = deepcopy(changes[0])
        wrong["value"]["metadata"]["phone_number_id"] = "8002"
        raw["entry"][0]["changes"] = [changes[0], wrong] if failure == "mixed_phone" else [wrong]
    payload = json.dumps(raw).encode()
    headers = signed(payload)
    if failure == "body":
        payload += b" "
    response = browser.post(connected["setup"]["callback_url"], content=payload, headers=headers)
    assert response.status_code == 403
    result, _ = run_tool(fake_openai, rpc, "ListMessagingEvents", {"provider": "whatsapp_business"})
    assert result["events"] == []


def test_signed_delivery_read_does_not_regress_or_duplicate(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc, browser, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    for status in ("read", "sent", "failed", "read"):
        raw = json.loads(inbound(clock))
        value = raw["entry"][0]["changes"][0]["value"]
        value.pop("messages")
        value["statuses"] = [
            {
                "id": "wamid.out1",
                "status": status,
                "timestamp": str(int(clock.now.timestamp())),
                "recipient_id": "14155550200",
            }
        ]
        payload = json.dumps(raw).encode()
        response = browser.post(
            connected["setup"]["callback_url"], content=payload, headers=signed(payload)
        )
        assert response.status_code == 200
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "whatsapp_business", "message_id": "wamid.out1"},
    )
    assert result["delivery_status"] == "read"
    assert len(result["events"]) == 3


@pytest.mark.parametrize("failure", ["token", "mode", "duplicate_token", "duplicate_challenge"])
def test_callback_verification_requires_exact_stored_token_and_single_query_values(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi], failure: str
) -> None:
    rpc, browser, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    params = [
        ("hub.mode", "subscribe"),
        ("hub.verify_token", connected["setup"]["verification_token"]),
        ("hub.challenge", "challenge42"),
    ]
    if failure == "token":
        params[1] = ("hub.verify_token", "wrong-token")
    elif failure == "mode":
        params[0] = ("hub.mode", "unsubscribe")
    else:
        params.append(params[1] if failure == "duplicate_token" else params[2])
    response = browser.get(
        urlsplit(str(connected["setup"]["callback_url"])).path, params=urlencode(params)
    )
    assert response.status_code in {400, 403}
    assert response.text != "challenge42"


def test_reconnected_or_disconnected_business_refuses_old_route_and_challenge(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi], clock: MovableClock
) -> None:
    rpc, browser, _ = whatsapp_engine
    first = connect_whatsapp(rpc)
    second = connect_whatsapp(rpc)
    assert first["setup"]["callback_url"] != second["setup"]["callback_url"]
    raw = inbound(clock)
    for old in (first, second):
        if old is second:
            rpc.call("connection.remove", {"connection_id": second["connection"]["id"]})
        url = old["setup"]["callback_url"]
        assert browser.post(url, content=raw, headers=signed(raw)).status_code in {403, 404}
        query: dict[str, Any] = {
            "hub.mode": "subscribe",
            "hub.verify_token": old["setup"]["verification_token"],
            "hub.challenge": "secret-challenge",
        }
        assert browser.get(url, params=query).status_code in {403, 404}


def test_callback_body_limit_is_enforced_before_decoding_or_storing(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    raw = b" " * (256 * 1024 + 1)
    response = browser.post(connected["setup"]["callback_url"], content=raw, headers=signed(raw))
    assert response.status_code == 413
    result, _ = run_tool(fake_openai, rpc, "ListMessagingEvents", {"provider": "whatsapp_business"})
    assert result["events"] == []
