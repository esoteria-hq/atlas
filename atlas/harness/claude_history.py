"""What a run's turn on the user's Claude subscription tells Claude first: the conversation so far
as Atlas's record holds it, the input the Responses API's call would send
(`OpenAITransport.responses_body`) written out as text. Each turn starts a fresh Claude session, so
Atlas keeps the only history; a call beside a run (a title, a summary, a review) is told its
request's messages the same way (`one_shot`)
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import json
from collections.abc import Sequence
from typing import cast

from atlas.store.sessions import JsonObject

# Atlas's tools as Claude is offered them: `SendToUser` is `mcp__atlas__SendToUser`.
ATLAS_TOOLS = "mcp__atlas__"

_OPENING = (
    "The chat so far, from Atlas's record. The instructions above call your tools by their"
    f" names; you have them as {ATLAS_TOOLS}<name> (SendToUser is {ATLAS_TOOLS}SendToUser)."
    " Call one tool at a time."
)
_CLOSING = "Carry on from the last message above."
_PICTURE = "(a picture)"


def first_message(items: Sequence[JsonObject], opening: str = _OPENING) -> str:
    """The chat so far after `opening`, each of the Responses API input `items` one tagged block in
    order: the user's words, Atlas's notes (the session context and Task notes), the words and
    calls of Atlas's earlier steps and each call's result; reasoning is left out, as it went only
    to the model that wrote it. Codex's turns open it with their own words (`codex_turns`)."""
    return "\n\n".join([opening, *_blocks(items), _CLOSING])


def one_shot(items: Sequence[JsonObject]) -> str:
    """A call beside a run as Claude is asked it: one user message's words as they are, else each
    of the input `items` one tagged block, as a run's first message has them."""
    match items:
        case [{"type": "message", "role": "user", "content": content}]:
            return _text(content)
        case _:
            return "\n\n".join(_blocks(items))


def _blocks(items: Sequence[JsonObject]) -> list[str]:
    named: dict[str, str] = {}
    blocks: list[str] = []
    for item in items:
        match item:
            case {"type": "message", "role": str() as role, "content": content}:
                text = _text(content)
                if text:
                    blocks.append(_block(_ROLES.get(role, "user"), text))
            case {"type": "function_call", "call_id": str() as call_id, "name": str() as name}:
                named[call_id] = name
                arguments = str(item.get("arguments") or "{}")
                blocks.append(_block("atlas_called", arguments, tool=name))
            case {"type": "function_call_output", "call_id": str() as call_id}:
                output = _text(item.get("output"))
                blocks.append(_block("result", output, tool=named.get(call_id, "")))
            case _:
                pass
    return blocks


_ROLES = {"user": "user", "developer": "atlas_note", "assistant": "atlas"}


def _text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for part in cast(list[object], content):
        match part:
            case {"type": "input_text" | "output_text", "text": str() as text}:
                parts.append(text)
            case {"type": "input_image"}:
                parts.append(_PICTURE)
            case _:
                pass
    return "\n".join(parts)


def _block(tag: str, text: str, *, tool: str | None = None) -> str:
    named = f" tool={json.dumps(tool)}" if tool is not None else ""
    return f"<{tag}{named}>\n{text}\n</{tag}>"
