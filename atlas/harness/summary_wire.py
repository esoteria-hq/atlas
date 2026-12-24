"""Wire encoding for compacted conversation summaries and local model-server compaction caps."""

import hashlib
from typing import TYPE_CHECKING, cast

from openai.types.responses import ResponseInputItemParam, ResponseReasoningItemParam

from atlas.harness.own_model import LOCAL_MODEL_COMPACTION_CAP
from atlas.source_evidence import summary_evidence
from atlas.store.sessions import Message
from atlas.text_security import redact

if TYPE_CHECKING:
    from atlas.harness.own_model import OwnModel

COMPACT_TOOL_NAME = "compact_conversation"
COMPACT_ARGUMENTS = "{}"
_CALL_ID_HEX_CHARS = 16
_EARLIER_STEPS = "These steps were taken earlier in the conversation, before I took it over."


def placeholder_thought(call_id: str) -> ResponseReasoningItemParam:
    """One per message, so a history of several carries no repeated id."""
    return cast(
        ResponseReasoningItemParam,
        {
            "type": "reasoning",
            "id": f"rs_earlier_{call_id}",
            "summary": [],
            "content": [{"type": "reasoning_text", "text": _EARLIER_STEPS}],
        },
    )


def _summary_call_id(output: str) -> str:
    """Deterministic tool call id for a compacted summary payload to keep prefixes stable."""
    digest = hashlib.sha256(output.encode()).hexdigest()[:_CALL_ID_HEX_CHARS]
    return f"{COMPACT_TOOL_NAME}_{digest}"


def _summary_items(
    output: str, *, reasoning_with_calls: bool = False
) -> list[ResponseInputItemParam]:
    """Render a prepared summary payload as a virtual `compact_conversation` tool call/result
    pair, preceded by a placeholder thought on APIs that require reasoning before calls."""
    call_id = _summary_call_id(output)
    thought: list[ResponseInputItemParam] = (
        [placeholder_thought(call_id)] if reasoning_with_calls else []
    )
    return [
        *thought,
        {
            "type": "function_call",
            "call_id": call_id,
            "name": COMPACT_TOOL_NAME,
            "arguments": COMPACT_ARGUMENTS,
        },
        {
            "type": "function_call_output",
            "call_id": call_id,
            "output": output,
        },
    ]


def summary_message_items(
    message: Message, *, reasoning_with_calls: bool = False, as_tool: bool = True
) -> list[ResponseInputItemParam]:
    """Redact a stored `summary=True` row, attach engine source evidence, and emit its virtual
    `compact_conversation` call/result pair (or a plain user message when the request defines no
    tools, avoiding provider errors on tool blocks without a tool list)."""
    raw = message.content if message.api_content is None else message.api_content
    output = summary_evidence(redact(raw), message.source_refs)
    if not as_tool:
        return [{"type": "message", "role": "user", "content": output}]
    return _summary_items(output, reasoning_with_calls=reasoning_with_calls)


def summary_wire_overhead_bytes() -> int:
    """Extra serialized bytes for the virtual `compact_conversation` call item beside its output."""
    return len(COMPACT_TOOL_NAME.encode()) + len(COMPACT_ARGUMENTS.encode()) + 32


def compaction_cap_for(own_model: "OwnModel | None", *, has_server: bool) -> int | None:
    """Resolve the active local model-server compaction cap, delegating to `own_model` when set."""
    if own_model is not None:
        return own_model.local_compaction_cap()
    return LOCAL_MODEL_COMPACTION_CAP if has_server else None
