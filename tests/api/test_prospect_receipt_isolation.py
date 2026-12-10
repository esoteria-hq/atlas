"""A delayed approval receipt cannot take the next prospect chat's scripted model response."""

import asyncio
import json
import threading
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.test_ws_prospect_emails import LIST, found_list, propose
from tests.fakes.fake_apollo import FakeApollo
from tests.fakes.fake_openai import FakeOpenAI, Part, ToolCall
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


def test_a_delayed_receipt_cannot_take_the_next_prospect_chats_reply(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_apollo: FakeApollo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found_list(fake_openai, rpc, browser, fake_apollo, 25)
    _, events = propose(fake_openai, rpc, {"list": LIST, "count": 12})
    receipt_reached, release, consumed = threading.Event(), threading.Event(), threading.Event()
    handle, call, reply = fake_openai.handle_async_request, rpc.call, fake_openai.reply

    def is_receipt(body: Json) -> bool:
        return "[The user pressed Approve on your card to spend" in json.dumps(body)

    fake_openai.fallback_reply("Lookup complete.", when=is_receipt)

    async def delayed_receipt(request: httpx2.Request) -> httpx2.Response:
        if not is_receipt(json.loads(await request.aread())):
            return await handle(request)
        receipt_reached.set()
        assert await asyncio.to_thread(release.wait, HANG_GUARD), "receipt was never released"
        response = await handle(request)
        consumed.set()
        return response

    def release_on_settle(method: str, params: Json | None = None) -> Json:
        if method == "task.list":
            release.set()
        return call(method, params)

    def release_on_next_reply(*parts: Part, **options: Any) -> None:
        second_ask = any(
            isinstance(part, ToolCall)
            and part.name == "FindApolloEmails"
            and part.arguments == {"list": LIST}
            for part in parts
        )
        if second_ask:
            assert receipt_reached.wait(HANG_GUARD), "receipt never reached the model"
        reply(*parts, **options)
        if second_ask:
            release.set()
            assert consumed.wait(HANG_GUARD), "receipt never consumed its response"

    monkeypatch.setattr(fake_openai, "handle_async_request", delayed_receipt)
    monkeypatch.setattr(rpc, "call", release_on_settle)
    monkeypatch.setattr(fake_openai, "reply", release_on_next_reply)
    try:
        decide(rpc, card_of(events), "approve")
        updates_until_settled(rpc)

        session_id, events = propose(fake_openai, rpc, {"list": LIST})

        assert card_of(events)["body"]["spend"]["count"] == 13
        assert card_of(events)["body"]["spend"]["most"] == 13
        assert card_of(events)["session_id"] == session_id
        assert sum(len(batch["details"]) for batch in fake_apollo.bulk_matches) == 12
    finally:
        release.set()
