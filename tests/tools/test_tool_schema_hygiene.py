"""Guardrails on tool schema size (4,000-char warning budget + eager chat ceiling) and actionable
tool error messages."""

from __future__ import annotations

import json
import warnings

from atlas.tools.registry import assemble_tools

SCHEMA_WARNING_CHARS = 4_000
EAGER_CHAT_MAX_CHARS = 78_000
EAGER_TOOL_CAPS: dict[str, int] = {
    "UpdateRoutine": 9_200,
    "DraftExternalMessage": 8_800,
    "UpdateOpenItems": 6_800,
    "UpdateRolodex": 6_400,
    "SendToUser": 5_400,
    "Task": 4_600,
    "Shell": 4_500,
    "UpdateMemory": 3_000,
}


def test_eager_chat_tool_schemas_stay_within_trimmed_budget() -> None:
    eager, _catalog = assemble_tools("chat")
    sizes = {tool["name"]: len(json.dumps(tool)) for tool in eager}
    total = sum(sizes.values())

    assert total <= EAGER_CHAT_MAX_CHARS, (
        f"Chat eager tool schemas grew to {total:,} chars (cap {EAGER_CHAT_MAX_CHARS:,}): "
        + ", ".join(
            f"{name}={size:,}" for name, size in sorted(sizes.items(), key=lambda kv: -kv[1])[:10]
        )
    )
    for name, cap in EAGER_TOOL_CAPS.items():
        if name in sizes:
            assert sizes[name] <= cap, f"{name} schema grew to {sizes[name]:,} chars (cap {cap:,})"


def test_oversized_schemas_over_4000_chars_emit_warning() -> None:
    eager, _catalog = assemble_tools("chat")
    oversized = sorted(
        (len(json.dumps(tool)), str(tool["name"]))
        for tool in eager
        if len(json.dumps(tool)) > SCHEMA_WARNING_CHARS
    )
    for size, name in oversized:
        warnings.warn(
            f"Tool schema {name} is {size:,} chars (target <= {SCHEMA_WARNING_CHARS:,})",
            UserWarning,
            stacklevel=1,
        )
    # Keep new eager chat tools below 4,000 chars unless explicitly budgeted above.
    unexpected = [name for _size, name in oversized if name not in EAGER_TOOL_CAPS]
    assert unexpected == [], (
        f"Unexpected eager chat tool schema(s) over {SCHEMA_WARNING_CHARS:,} chars: {unexpected}"
    )
