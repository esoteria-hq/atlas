"""Unit tests for subscription turn text joining and Claude assistant-block collection."""

from __future__ import annotations

from claude_agent_sdk import (
    AssistantMessage,
    ServerToolResultBlock,
    ServerToolUseBlock,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
)

from atlas.harness.claude_turn_helpers import collect_assistant_blocks
from atlas.harness.subscription_turn_common import TurnText, join_turn_text

_MODEL = "claude-opus-5-5"


def test_join_turn_text_normalizes_boundaries_and_preserves_markdown_indentation() -> None:
    assert join_turn_text("", "Acme grew 40%.") == "Acme grew 40%."
    assert join_turn_text("   \n\t", "Acme grew 40%.") == "Acme grew 40%."
    assert join_turn_text("Let me look that up.", "") == "Let me look that up."
    assert join_turn_text("Let me look that up.", "  \n\t ") == "Let me look that up."
    assert (
        join_turn_text("Let me look that up.", "Acme grew 40%.")
        == "Let me look that up.\n\nAcme grew 40%."
    )
    assert (
        join_turn_text("Let me look that up. \t\r\n\n", "\r\n\n  - Q4: +40%")
        == "Let me look that up.\n\n  - Q4: +40%"
    )
    assert join_turn_text("Intro:", "\n    code_block()") == "Intro:\n\n    code_block()"


def test_turn_text_tracks_paragraph_breaks_and_resets_atomically() -> None:
    words = TurnText()
    words.break_paragraph()
    words.append("Checking ")
    words.append("Acme.")
    assert words.text == "Checking Acme."

    words.break_paragraph()
    words.break_paragraph()
    words.append("")
    words.append(" \n\t ")
    words.append("Revenue rose 40%.")
    assert words.text == "Checking Acme.\n\nRevenue rose 40%."

    words.append("  \n ", separate=True)
    words.append("  - Margin up 3 pts", separate=True)
    assert words.text == "Checking Acme.\n\nRevenue rose 40%.\n\n  - Margin up 3 pts"

    words.break_paragraph()
    taken = words.take()
    assert taken == "Checking Acme.\n\nRevenue rose 40%.\n\n  - Margin up 3 pts"
    assert words.text == ""

    words.append("Fresh segment.")
    assert words.text == "Fresh segment."

    words.break_paragraph()
    words.clear()
    words.append("After clear.")
    assert words.text == "After clear."


def test_collect_assistant_blocks_keeps_adjacent_and_same_id_text_joined() -> None:
    words = TurnText()
    seen: set[str] = set()

    assert not collect_assistant_blocks(
        AssistantMessage([TextBlock("Acme "), TextBlock("grew 40%")], _MODEL, message_id="m1"),
        words,
        seen,
        None,
    )
    assert not collect_assistant_blocks(
        AssistantMessage([TextBlock(" in Q4.")], _MODEL, message_id="m1"),
        words,
        seen,
        "m1",
    )
    assert words.text == "Acme grew 40% in Q4."
    assert seen == set()


def test_collect_assistant_blocks_separates_across_split_tool_use_and_message_ids() -> None:
    words = TurnText()
    seen: set[str] = set()

    assert not collect_assistant_blocks(
        AssistantMessage([TextBlock("Let me look that up.")], _MODEL, message_id="m1"),
        words,
        seen,
        None,
    )
    assert collect_assistant_blocks(
        AssistantMessage(
            [ToolUseBlock("toolu_ws", "WebSearch", {"query": "acme q4"})],
            _MODEL,
            message_id="m1",
        ),
        words,
        seen,
        "m1",
    )
    assert not collect_assistant_blocks(
        AssistantMessage([TextBlock("Acme grew 40% in Q4.")], _MODEL, message_id="m2"),
        words,
        seen,
        "m1",
    )
    assert not collect_assistant_blocks(
        AssistantMessage([TextBlock("Sources confirmed it.")], _MODEL, message_id="m3"),
        words,
        seen,
        "m2",
    )
    assert words.text == "Let me look that up.\n\nAcme grew 40% in Q4.\n\nSources confirmed it."
    assert seen == {"toolu_ws"}


def test_collect_assistant_blocks_breaks_on_server_tool_and_result_blocks() -> None:
    words = TurnText()
    seen: set[str] = set()

    assert not collect_assistant_blocks(
        AssistantMessage(
            [
                ServerToolUseBlock("srv_0", "web_search", {"query": "leading"}),
                ServerToolResultBlock("srv_0", {"results": []}),
                TextBlock("First part."),
                ServerToolUseBlock("srv_1", "web_search", {"query": "acme"}),
                ServerToolResultBlock("srv_1", {"results": []}),
                TextBlock("Second part."),
                ToolResultBlock("toolu_1", "result"),
                TextBlock("Third part."),
            ],
            _MODEL,
            message_id="m1",
        ),
        words,
        seen,
        None,
    )
    assert words.text == "First part.\n\nSecond part.\n\nThird part."
    assert seen == set()
