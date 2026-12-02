"""The verify-atlas skill's scripts make the model's calls and record its steps the way the engine
does now: every tool they name is a registered tool by its name now, never an old name
(`atlas.tool_names`), and a question in a chat is one SendToUser widget, never `ask_user`'s list
of questions (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md)."""

import ast
from collections.abc import Iterator
from pathlib import Path

from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"


def _named_tools(tree: ast.AST) -> Iterator[tuple[int, str]]:
    """Each tool a script names, with its line: the fake model's `ToolCall(name, …)`, a stored
    call's `sessions.ToolCall(call_id, name, …)`, a step's `start_step(db, task, call_id, name,
    …)` and a tool message's `tool_name=`."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        called = (
            function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")
        )
        stored = isinstance(function, ast.Attribute) and called == "ToolCall"
        at = {"ToolCall": 1 if stored else 0, "start_step": 3}.get(called)
        if at is not None and len(node.args) > at:
            argument = node.args[at]
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                yield node.lineno, argument.value
        for keyword in node.keywords:
            if keyword.arg == "tool_name" and isinstance(keyword.value, ast.Constant):
                yield node.lineno, str(keyword.value.value)


def test_every_tool_the_skill_names_is_registered_by_its_name_now() -> None:
    registered = set(registered_names())
    named = [
        (script.name, line, name)
        for script in sorted(SKILL.glob("*.py"))
        for line, name in _named_tools(ast.parse(script.read_text()))
    ]

    assert named, "the scan found no tool calls"
    assert [
        f"{script}:{line} {name}" for script, line, name in named if name in OLD_TOOL_NAMES
    ] == []
    assert [
        f"{script}:{line} {name}" for script, line, name in named if name not in registered
    ] == []
