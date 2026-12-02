"""Atlas gives a new Open item its id. A new item's block whose heading carries an id the model made
up ("new", "wonka-renewal", one shaped like the list's) is added with Atlas's own id; a write
meant for an item that exists carries the version its read gave, so a made-up id there is still
refused and nothing is written."""

import json
from contextlib import closing
from typing import Any

from atlas.store import open_items
from atlas.store.db import connect
from tests.api.open_item_writes import block
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

WONKA = {
    "text": "Wonka renewal, 2 February",
    "done_when": "Wonka has renewed.",
    "waiting_on": "user",
    "check_at": 4102444800,
}


def written(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> Json:
    """What UpdateOpenItems answered the model's one call in a chat."""
    fake_openai.reply(ToolCall("UpdateOpenItems", arguments, call_id="write"))
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "Track the Wonka renewal for me.")
    [output] = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output" and item["call_id"] == "write"
    ]
    return json.loads(output)


def with_heading_id(identifier: str, text: str = "Wonka renewal, 2 February") -> str:
    heading, rest = block({**WONKA, "text": text}).split("\n", 1)
    return f"{heading} (id: {identifier})\n{rest}"


def test_a_new_items_made_up_id_is_dropped_and_atlas_gives_it_its_own(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live runs 2026-11-25-14-37-17-97613 and 2026-11-25-15-36-12-59643: "(id: new)",
    # "(id: wonka-renewal)", "(id: none)" and a 32-character id each refused, then written again.
    for made_up in ("new", "wonka-renewal", "096f228be2754d81a7ede130ba092fc9"):
        text = f"Wonka renewal, written with {made_up}"
        answer = written(
            fake_openai,
            rpc,
            {"action": "write", "block": with_heading_id(made_up, text), "evidence": "asked"},
        )

        assert "error" not in answer, answer
        with closing(connect()) as database:
            added = [item for item in open_items.open_now(database) if item.text == text]
        assert [item.id != made_up for item in added] == [True], "added once, by Atlas's id"


def test_a_made_up_id_on_a_write_with_a_version_is_refused_and_writes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    answer = written(
        fake_openai,
        rpc,
        {"action": "write", "block": with_heading_id("wonka"), "version": 3, "evidence": "e"},
    )

    assert answer["error"].startswith("Nothing was written: no item has the id wonka.")
    with closing(connect()) as database:
        assert open_items.open_now(database) == []
