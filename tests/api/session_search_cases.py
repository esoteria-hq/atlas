"""What the past chat tool tests share (tests/api/test_ws_session_search_tool_*.py): past chat
sessions run through the engine or written with the store (Compose, job and event sessions have no
way in through the API yet), the tool called, and the result the next request carried back to the
model."""

import json
from contextlib import closing
from typing import Any

from atlas.store.db import connect
from atlas.store.sessions import Message, Role, Source, add_message, create_session
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

NO_MATCH = (
    "No matching sessions found. FTS5 ANDs all terms by default — broaden with OR "
    "(`alpha OR beta`), exact-match with quoted phrases, exclude with NOT, or prefix-match with "
    "`deploy*`."
)
SCROLL_HINT = (
    "To read more around a compact result, scroll: "
    "ReadTranscript(session_id=..., around_message_id=match_message_id)."
)


def past_session(fake_openai: FakeOpenAI, rpc: Rpc, *exchanges: tuple[str, str]) -> str:
    """A chat session run through the engine: each exchange is the user's message and the reply."""
    session_id: str = rpc.call("session.create")["session_id"]
    for text, reply in exchanges:
        fake_openai.reply(reply)
        rpc.submit(session_id, text)
    return session_id


def stored_session(
    session_id: str, source: Source, *messages: tuple[Role, str], now: float
) -> list[int]:
    """A session of another source, written with the store; returns its messages' ids."""
    with closing(connect()) as db:
        create_session(db, session_id, source=source, model="gpt-6-luna", now=now)
        return [
            add_message(db, session_id, Message(role, text), now=now) for role, text in messages
        ]


def message_ids(rpc: Rpc, session_id: str) -> list[int]:
    """The ids of a session's messages as the user sees them (one row per entry without tools)."""
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    return [entry["id"] for entry in history]


def search(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    arguments: Json,
    *,
    session_id: str | None = None,
    tool: str = "SearchPastChats",
) -> Json:
    """One turn, in a new session unless one is named, in which the model calls `tool`
    (SearchPastChats) with `arguments` and then answers; returns the result the model got."""
    fake_openai.reply(ToolCall(tool, arguments))
    fake_openai.reply("Here is what I found.")
    asking: str = session_id or rpc.call("session.create")["session_id"]
    rpc.submit(asking, "Remind me what we said")
    sent = conversation(fake_openai.requests[-1])
    outputs = [item for item in sent if item["type"] == "function_call_output"]
    return json.loads(outputs[-1]["output"])


def read(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, *, session_id: str | None = None
) -> Json:
    """As `search`, with the model calling ReadTranscript."""
    return search(fake_openai, rpc, arguments, session_id=session_id, tool="ReadTranscript")
