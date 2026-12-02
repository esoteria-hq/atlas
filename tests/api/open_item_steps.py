"""A chat turn that makes one UpdateOpenItems call, and a chat made a document's ask box."""

import json
from contextlib import closing
from typing import Any

from atlas.store import page_asks
from atlas.store.db import connect
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def perform(fake: FakeOpenAI, rpc: Rpc, session: str, args: dict[str, Any]) -> dict[str, Any]:
    fake.reply(ToolCall("UpdateOpenItems", file_call(args)))
    fake.reply("Private outcome document updated.")
    rpc.submit(session, "Track this outcome through its remaining steps.")
    return next(
        json.loads(part["output"])
        for part in reversed(fake.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )


def into_an_ask_box(session: str) -> None:
    """The stored `session` made a document's ask box: the user's own words, with no chat of
    theirs to come back to, so a Next check on an item it opened starts a Wake-up (a chat's item
    comes back to its chat, `test_a_due_check_comes_back_in_its_chat`)."""
    with closing(connect()) as database:
        page_asks.bind(database, "document", f"document-{session}", session)
