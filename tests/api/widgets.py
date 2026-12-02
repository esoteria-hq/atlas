"""A chat's question as the model asks it: a SendToUser widget, one question with its options
(docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md)."""

from typing import Any

from tests.fakes.fake_openai import ToolCall


def widget_arguments(
    prompt: str, options: list[str], *, danger: str | None = None
) -> dict[str, Any]:
    """SendToUser's arguments asking `prompt` with `options`, `danger` styled as destructive."""
    return {
        "type": "widget",
        "widget": {
            "prompt": prompt,
            "options": [
                {"label": option, **({"style": "danger"} if option == danger else {})}
                for option in options
            ],
        },
    }


def ask(
    prompt: str, options: list[str], *, danger: str | None = None, call_id: str | None = None
) -> ToolCall:
    """The SendToUser call that asks `prompt` with `options` in a chat."""
    arguments = widget_arguments(prompt, options, danger=danger)
    return ToolCall("SendToUser", arguments, **({"call_id": call_id} if call_id else {}))
