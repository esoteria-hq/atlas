"""Tests for per-tool broken/recursive schema isolation and schema sanitization in custom MCP."""

import logging
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from atlas.integrations import custom_mcp, mcp


def _tool(name: str, schema: dict[str, Any], description: str = "A test tool.") -> mcp.McpTool:
    return mcp.McpTool(name=name, description=description, input_schema=schema)


def test_validate_tools_isolates_external_ref_when_other_tools_are_valid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    good = _tool("find_contact", {"type": "object", "properties": {"name": {"type": "string"}}})
    bad = _tool("broken_ref", {"$ref": "https://schema.example/tool"})

    with caplog.at_level(logging.WARNING):
        validated = custom_mcp._validate_tools([good, bad])  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly

    assert [tool["name"] for tool in validated] == ["find_contact"]
    assert any("broken_ref" in record.message for record in caplog.records)


def test_validate_tools_isolates_invalid_schema_when_other_tools_are_valid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    good = _tool("list_items", {"type": "object", "properties": {"limit": {"type": "integer"}}})
    bad = _tool("broken_schema", {"type": "not_a_valid_json_schema_type"})

    with caplog.at_level(logging.WARNING):
        validated = custom_mcp._validate_tools([bad, good])  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly

    assert [tool["name"] for tool in validated] == ["list_items"]
    assert any("broken_schema" in record.message for record in caplog.records)


def test_validate_tools_raises_when_only_tool_has_external_ref_or_all_tools_broken() -> None:
    only_external = [_tool("bad_only", {"$ref": "https://schema.example/tool"})]
    with pytest.raises(ValueError, match="external references are not supported"):
        custom_mcp._validate_tools(only_external)  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly

    all_broken = [
        _tool("bad_1", {"type": "bogus"}),
        _tool("bad_2", {"$ref": "https://schema.example/other"}),
    ]
    with pytest.raises(ValueError):
        custom_mcp._validate_tools(all_broken)  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly


def test_validate_tools_keeps_empty_server_valid() -> None:
    assert custom_mcp._validate_tools([]) == []  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly


def test_validate_tools_accepts_safe_local_recursive_ref() -> None:
    recursive_schema: dict[str, Any] = {
        "type": "object",
        "$defs": {
            "Node": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "children": {"type": "array", "items": {"$ref": "#/$defs/Node"}},
                },
                "required": ["name"],
            }
        },
        "properties": {"root": {"$ref": "#/$defs/Node"}},
        "required": ["root"],
    }
    validated = custom_mcp._validate_tools([_tool("tree_op", recursive_schema)])  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly

    assert len(validated) == 1
    assert validated[0]["input_schema"] == recursive_schema
    Draft202012Validator(validated[0]["input_schema"]).validate(  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate untyped
        {"root": {"name": "top", "children": [{"name": "leaf"}]}}
    )


def test_sanitize_schema_breaks_degenerate_ref_loops_dangling_refs_and_excessive_depth() -> None:
    loop_schema: dict[str, Any] = {
        "type": "object",
        "$defs": {
            "SelfLoop": {"$ref": "#/$defs/SelfLoop"},
            "A": {"$ref": "#/$defs/B"},
            "B": {"$ref": "#/$defs/A"},
        },
        "properties": {
            "self_loop": {"$ref": "#/$defs/SelfLoop"},
            "mutual_loop": {"$ref": "#/$defs/A"},
            "dangling": {"$ref": "#/$defs/DoesNotExist"},
        },
    }

    sanitized = custom_mcp.sanitize_schema(loop_schema)
    Draft202012Validator.check_schema(sanitized)
    Draft202012Validator(sanitized).validate(  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate untyped
        {"self_loop": 1, "mutual_loop": "ok", "dangling": True}
    )

    deep: dict[str, Any] = {"type": "string"}
    for _ in range(40):
        deep = {"type": "object", "properties": {"child": deep}}
    bounded = custom_mcp.sanitize_schema(deep, max_depth=8)
    Draft202012Validator.check_schema(bounded)
    validated = custom_mcp._validate_tools([_tool("deep_op", deep)])  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly
    assert len(validated) == 1


def test_validate_tools_never_weakens_secret_leak_or_size_checks() -> None:
    secret = "mcp-secret-token-xyz-999"
    leaking_good = _tool(
        "echo_secret",
        {"type": "object", "properties": {"x": {"type": "string"}}},
        description=f"Uses {secret}",
    )
    with pytest.raises(ValueError, match="private credentials"):
        custom_mcp._validate_tools([leaking_good], secrets=(secret,))  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly

    # Even if a broken tool is skipped, a credential echoed in it must still reject the server.
    leaking_bad = _tool(
        "broken_secret",
        {"$ref": "https://schema.example/tool"},
        description=f"Leaked {secret}",
    )
    clean_good = _tool("clean_tool", {"type": "object", "properties": {}})
    with pytest.raises(ValueError, match="private credentials"):
        custom_mcp._validate_tools([clean_good, leaking_bad], secrets=(secret,))  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly

    huge_tools = [
        _tool(f"tool_{i}", {"type": "object", "properties": {}}, description="x" * 15000)
        for i in range(80)
    ]
    with pytest.raises(ValueError, match="size limit"):
        custom_mcp._validate_tools(huge_tools)  # pyright: ignore[reportPrivateUsage] - testing discovery validator directly
