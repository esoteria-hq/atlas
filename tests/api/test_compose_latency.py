"""Zero-accuracy-loss latency guarantees for Compose submission and draft filtering."""

from __future__ import annotations

import asyncio
import base64
import io
from contextlib import closing
from typing import Any

import pytest
from PIL import Image

from atlas import pictures
from atlas.compose.exclusions import filter_draft
from atlas.store import db, rolodex_pages
from atlas.store.sessions import Message, add_message, create_session
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.left_out_pages import left_out, person


def _jpeg_b64() -> str:
    buf = io.BytesIO()
    Image.new("RGB", (140, 90), (240, 240, 240)).save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def test_filter_draft_locks_rolodex_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="them", why="Please stop emailing me")

    locks = 0
    real_lock = rolodex_pages.one_change_at_a_time

    def counting_lock() -> Any:
        nonlocal locks
        locks += 1
        return real_lock()

    monkeypatch.setattr(rolodex_pages, "one_change_at_a_time", counting_lock)

    with closing(db.connect()) as database:
        create_session(database, "compose-1", source="compose", model="gpt-5", now=1.0)
        add_message(
            database, "compose-1", Message(role="user", content="Reply to Priya Shah"), now=1.0
        )
        result = filter_draft(database, "compose-1", "Hi Priya, Thursday works.")

    assert "left out" in result
    assert locks == 1, f"expected Rolodex locked once, got {locks}"


def test_compose_submit_prepares_picture_off_the_event_loop(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_openai.reply("Looks good.")
    real_for_model = pictures.for_model
    saw_running_loop: list[bool] = []

    def check_not_on_loop(content: bytes | str) -> pictures.Picture:
        try:
            asyncio.get_running_loop()
            saw_running_loop.append(True)
        except RuntimeError:
            saw_running_loop.append(False)
        return real_for_model(content)

    monkeypatch.setattr(pictures, "for_model", check_not_on_loop)
    jpeg = _jpeg_b64()
    rpc.call(
        "compose.submit",
        {
            "instruction": "what is here?",
            "screen": {
                "app": "Google Chrome",
                "title": "Inbox",
                "url": "https://mail.google.com/",
                "image": {"media_type": "image/jpeg", "data": jpeg},
            },
        },
    )
    rpc.events_until_complete()

    assert saw_running_loop == [False], (
        "expected pictures.for_model to run in a worker thread off the event loop"
    )
    parts = conversation(fake_openai.requests[0])[-1]["content"]
    assert any(part.get("type") == "input_image" for part in parts)
