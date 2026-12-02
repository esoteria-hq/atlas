"""What a tool call gave back to the model, where the model read it: the run's last request,
else the newest result Atlas stored for it. A chat card that spends ends its turn at the
card (`.scratch/chat-cards/issues/09-money-cards-end-the-turn.md`), so no request carries that
call's result until the next turn."""

import json
from contextlib import closing
from typing import Any

from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, conversation

type Json = dict[str, Any]


def result_item(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """The `function_call_output` item for `call_id`, as the model reads it (tests reuse a call id
    across runs: the last request, then the newest one stored, is this run's)."""
    for item in conversation(fake_openai.requests[-1]) if fake_openai.requests else []:
        if item.get("call_id") == call_id and item["type"] == "function_call_output":
            return item
    with closing(connect()) as database:
        row = database.execute(
            "SELECT content FROM messages WHERE role='tool' AND tool_call_id=? ORDER BY id DESC",
            (call_id,),
        ).fetchone()
    if row is None:
        raise StopIteration(f"no result for {call_id}")
    return {"type": "function_call_output", "call_id": call_id, "output": row[0]}


def tools_own(item: Json) -> Json:
    """What the tool itself gave back in a `function_call_output` item, less what the engine adds
    beside it for the model: a loop guardrail's note (`atlas_note`, tests/api/guard_runs.py) and
    the run's news (`atlas_news`, a silence or guide reminder among it,
    tests/api/test_ws_news_while_working.py)."""
    result: Json = json.loads(item["output"])
    return {key: value for key, value in result.items() if key not in ("atlas_note", "atlas_news")}
