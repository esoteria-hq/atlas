"""Forget everything over /ws empties what a messaging app's texts said and keeps the
rest: each text's id, its addresses and its delivery status, so a webhook replayed after it is
still refused (.scratch/forget-everything/spec.md, Decisions for the user)."""

from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_twilio_callbacks import inbound, setup, signed
from tests.api.test_ws_twilio_messaging import (
    ACCOUNT,
    MESSAGE,
    NUMBER,
    TwilioApi,
    twilio_providers,
)
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture
def texts_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient]]:
    paths.config_file().write_text("messaging:\n  public_url: https://atlas.acme.test\n")
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=twilio_providers(TwilioApi()),
                run_briefs=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser


def test_forget_everything_empties_the_texts_and_still_refuses_a_replay(
    texts_engine: tuple[Rpc, TestClient], fake_openai: FakeOpenAI
) -> None:
    rpc, browser = texts_engine
    connection, callback = setup(rpc)
    delivered = urlencode(
        {
            "AccountSid": ACCOUNT,
            "MessageSid": MESSAGE,
            "MessageStatus": "delivered",
            "From": NUMBER,
            "To": "+14155550123",
        }
    ).encode()
    for raw in (inbound(), delivered):
        assert browser.post(callback, content=raw, headers=signed(callback, raw)).status_code == 200

    def held() -> dict[str, Any]:
        result, _ = run_tool(
            fake_openai,
            rpc,
            "ListMessagingEvents",
            {"provider": "twilio", "connection": connection, "message_id": MESSAGE},
        )
        return {
            "events": sorted(
                (e["direction"], e["status"], e["from"], e["to"], e["body"])
                for e in result["events"]
            ),
            "delivery": result["delivery_status"],
        }

    assert held()["events"][0][-1] == " Hello Priya "

    rpc.call("rep.forget")  # allow-word: rep
    after = held()

    assert after == {
        "events": [
            ("inbound", "received", "+14155550123", NUMBER, ""),
            ("status", "delivered", NUMBER, "+14155550123", ""),
        ],
        "delivery": "delivered",
    }
    raw = inbound()
    assert browser.post(callback, content=raw, headers=signed(callback, raw)).status_code == 200
    assert held() == after, "a replayed text is still refused, and its words don't come back"
