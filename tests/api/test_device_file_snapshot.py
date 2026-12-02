"""A watched Mac file is read into words off the event loop: a parser may run for up to 30 s, and
every chat would wait on it meanwhile."""

import asyncio
import base64
import hashlib
from typing import Any

import pytest

from atlas.api.device_current import file_snapshot
from atlas.integrations import file_text

CONTENT = b"Acme renews in March."


async def _ask(_method: str, _params: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": "/Users/rep/notes.txt",
        "data": base64.b64encode(CONTENT).decode(),
        "fingerprint": hashlib.sha256(CONTENT).hexdigest(),
        "end": True,
        "size": len(CONTENT),
    }


def test_a_watched_file_is_parsed_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    on_loop: list[bool] = []
    real_text_of = file_text.text_of

    def text_of(content: bytes, kind: str) -> str:
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real_text_of(content, kind)

    monkeypatch.setattr(file_text, "text_of", text_of)

    shown, complete = asyncio.run(
        file_snapshot(_ask, "/Users/rep/notes.txt", "/Users/rep/notes.txt")
    )

    assert complete and shown["text"] == CONTENT.decode()
    assert on_loop == [False]
