"""A chat turn that makes one UpdateOpenItems call, and a chat made a document's ask box."""

import json
from contextlib import closing
from typing import Any
from uuid import uuid4

from atlas.store import page_asks
from atlas.store.db import connect
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Json, ToolCall, conversation, in_session


def perform(fake: FakeOpenAI, rpc: Rpc, session: str, args: dict[str, Any]) -> dict[str, Any]:
    call_id = f"call_{uuid4().hex}"
    prompt = f"Track this outcome through its remaining steps. Reference {call_id}."
    in_chat = in_session(session)

    def asked(body: Json) -> bool:
        if not in_chat(body):
            return False
        history = conversation(body)
        return bool(
            history
            and history[-1].get("role") == "user"
            and str(history[-1]["content"]).startswith(prompt)
        )

    def output(body: Json) -> str | None:
        sent: list[Json] | str = body["input"]
        if not in_chat(body) or not isinstance(sent, list):
            return None
        return next(
            (
                part["output"]
                for part in reversed(sent)
                if part.get("type") == "function_call_output" and part.get("call_id") == call_id
            ),
            None,
        )

    start = len(fake.requests)
    fake.reply(ToolCall("UpdateOpenItems", file_call(args), call_id=call_id), when=asked)
    fake.reply("Private outcome document updated.", when=lambda body: output(body) is not None)
    rpc.submit(session, prompt)
    result = next(
        (found for body in fake.requests[start:] if (found := output(body)) is not None), None
    )
    assert result is not None, f"No UpdateOpenItems result for {call_id} in {session}"
    return json.loads(result)


def into_an_ask_box(session: str) -> None:
    """The stored `session` made a document's ask box: the user's own words, with no chat of
    theirs to come back to, so a Next check on an item it opened starts a Wake-up (a chat's item
    comes back to its chat, `test_a_due_check_comes_back_in_its_chat`)."""
    with closing(connect()) as database:
        page_asks.bind(database, "document", f"document-{session}", session)
