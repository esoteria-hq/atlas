"""Request estimates at four characters a token, encrypted reasoning left out, and the configured
route's input operating budget."""

import json
from typing import TYPE_CHECKING

from atlas import audio_models, video_models
from atlas.config import model_input_budget
from atlas.harness.summary_wire import summary_wire_overhead_bytes
from atlas.source_evidence import ContextNote, summary_evidence, tool_result
from atlas.store.sessions import JsonObject
from atlas.tools.registry import from_others

if TYPE_CHECKING:
    from atlas.harness.openai_transport import ModelRequest

IMAGE_TOKENS = 16_384


def input_tokens(request: "ModelRequest") -> int:
    size = len(request.instructions.encode()) + len(json.dumps(request.tools).encode())
    note = request.note
    size += (
        len(note.trusted.encode()) + len(note.evidence_text().encode())
        if isinstance(note, ContextNote)
        else len(note.encode())
    )
    if request.output:
        size += len(json.dumps(request.output.schema).encode())
    images = int(request.picture is not None)
    for message in request.history:
        content = message.api_content if message.api_content is not None else message.content
        if message.summary:
            content = summary_evidence(content, message.source_refs)
            size += summary_wire_overhead_bytes()
        if message.role == "tool":
            content = tool_result(
                content,
                tool=message.tool_name,
                from_others=from_others(message.tool_name),
                call_id=message.tool_call_id,
                references=message.source_refs,
                news=tuple(note.news for note in message.notes if note.news),
            )
        size += sum(
            len(note.evidence.encode()) + len(note.trusted.encode()) for note in message.notes
        )
        size += len(content.encode())
        size += sum(
            len(call.name.encode()) + len(call.arguments.encode()) for call in message.tool_calls
        )
        # Encrypted reasoning is ciphertext OpenAI prices by its own count, never by its length.
        reasoning = [_without_ciphertext(item) for item in message.reasoning_items]
        size += len(json.dumps(reasoning).encode())
        size += 32
        images += len(message.pictures)
    return (size + 3) // 4 + images * IMAGE_TOKENS


def _without_ciphertext(item: JsonObject) -> JsonObject:
    return {key: value for key, value in item.items() if key != "encrypted_content"}


_OVERRIDE_FALLBACK_BUDGET = 200_000


def override_budget(model: str, *, allow_fallback: bool) -> int | None:
    """Fallback input budget for an unlisted per-chat `model_override`; None when configured."""
    if not allow_fallback:
        return None
    try:
        _ = (
            video_models.input_budget(model)
            or audio_models.input_budget(model)
            or model_input_budget(model)
        )
    except ValueError:
        return _OVERRIDE_FALLBACK_BUDGET
    return None


def usable_tokens(
    model: str, answer_tokens: int, reasoning_tokens: int, *, budget: int | None = None
) -> int:
    """The input a call may carry: `budget`, else the model's configured one, less its answer."""
    total = (
        budget
        if budget is not None
        else (
            video_models.input_budget(model)
            or audio_models.input_budget(model)
            or model_input_budget(model)
        )
    )
    return total - answer_tokens - reasoning_tokens
