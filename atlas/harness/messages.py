"""Shape rules checked before every send. The message type is atlas.store.sessions.Message.

Hermes's positional tool-call pairing (`agent/agent_runtime_helpers.py`
`_pair_tool_calls_positionally`, commit 517b5e1): every call is answered exactly once, by the
results right after it.
"""

import json
from collections.abc import Sequence

from atlas.store.sessions import Message, ToolCall

# What the model reads for a call whose result never got saved (the run stopped mid-tool).
UNANSWERED_RESULT = json.dumps(
    {"error": "No result: the run stopped before this tool call finished."}
)


def well_formed(history: Sequence[Message]) -> list[Message]:
    """The history as it may be sent: each call answered by exactly one result right after it.

    A result that doesn't follow its call, or answers it twice, is dropped; a call without one
    gets UNANSWERED_RESULT. The stored history is left as it is, so the same history always
    sends the same bytes.
    """
    sent: list[Message] = []
    pending: dict[str, ToolCall] = {}

    def answer_pending() -> None:
        for call in pending.values():
            sent.append(
                Message("tool", UNANSWERED_RESULT, tool_call_id=call.call_id, tool_name=call.name)
            )
        pending.clear()

    for message in history:
        match message.role:
            case "tool":
                if pending.pop(message.tool_call_id or "", None) is None:
                    continue
            case "assistant":
                answer_pending()
                pending.update((call.call_id, call) for call in message.tool_calls)
            case "user":
                answer_pending()
        sent.append(message)
    answer_pending()
    return sent
