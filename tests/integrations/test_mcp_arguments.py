"""Unit tests for MCP argument parsing, context defaults, repair, and bounded schema errors."""

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from atlas.integrations.mcp_arguments import (
    RepairResult,
    bounded_schema_error,
    extract_context_defaults,
    parse_arguments,
    repair_arguments,
)


def test_parse_arguments_returns_shallow_copy_for_dict() -> None:
    original = {"query": "atlas", "limit": 5}
    parsed = parse_arguments(original)

    assert parsed == {"query": "atlas", "limit": 5}
    assert parsed is not original


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"query": "atlas", "limit": 5}', {"query": "atlas", "limit": 5}),
        ('```json\n{"query": "atlas"}\n```', {"query": "atlas"}),
        ('```\n{"query": "atlas",}\n```', {"query": "atlas"}),
        (
            '{"tags": ["a", "b",], "meta": {"ok": true,},}',
            {"tags": ["a", "b"], "meta": {"ok": True}},
        ),
        (
            '{"note": "keep comma, } inside string", "ok": true,}',
            {"note": "keep comma, } inside string", "ok": True},
        ),
    ],
)
def test_parse_arguments_leniently_parses_json_strings(
    raw: str, expected: dict[str, object]
) -> None:
    assert parse_arguments(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [None, 42, ["a"], "", "   ", "[1, 2]", '"just a string"', "{not json"],
)
def test_parse_arguments_rejects_non_object_values(raw: object) -> None:
    with pytest.raises(ValueError, match="Tool arguments must be an object."):
        parse_arguments(raw)


def test_extract_context_defaults_reads_known_query_params_and_metadata() -> None:
    defaults = extract_context_defaults(
        "stripe",
        "https://mcp.stripe.com/mcp?livemode=false&stripe_context=acct_123&ignored=nope",
        metadata={"cloudId": "cloud-99", "token": "must-not-extract"},
    )

    assert defaults == {
        "livemode": False,
        "stripe_context": "acct_123",
        "cloudId": "cloud-99",
    }


def test_extract_context_defaults_prefers_metadata_over_url_and_handles_empty_url() -> None:
    defaults = extract_context_defaults(
        "atlassian",
        "https://mcp.atlassian.com/v1/mcp?cloudId=from-url&livemode=true",
        metadata={"cloudId": "from-metadata"},
    )
    assert defaults == {"cloudId": "from-metadata", "livemode": True}

    assert extract_context_defaults(None, "", None) == {}


def test_repair_arguments_fills_host_context_defaults_without_overwriting() -> None:
    schema = {
        "type": "object",
        "properties": {
            "cloud_id": {"type": "string"},
            "stripe_context": {"type": "string"},
            "livemode": {"type": "boolean"},
            "query": {"type": "string"},
        },
        "required": ["cloud_id", "livemode"],
    }

    result = repair_arguments(
        {"cloud_id": "", "query": "invoices"},
        schema,
        context_defaults={
            "cloudId": "cloud-123",
            "stripe_context": "acct_1",
            "livemode": False,
            "unused_context": "skip-me",
        },
    )

    assert isinstance(result, RepairResult)
    assert result.arguments == {
        "cloud_id": "cloud-123",
        "stripe_context": "acct_1",
        "livemode": False,
        "query": "invoices",
    }
    assert "unused_context" not in result.arguments
    assert len(result.repaired) == 3

    preserved = repair_arguments(
        {"cloud_id": "explicit-cloud", "livemode": True},
        schema,
        context_defaults={"cloudId": "cloud-123", "livemode": False},
    )
    assert preserved.arguments["cloud_id"] == "explicit-cloud"
    assert preserved.arguments["livemode"] is True


def test_repair_arguments_normalizes_unambiguous_keys_only() -> None:
    schema = {
        "type": "object",
        "properties": {
            "userId": {"type": "string"},
            "maxResults": {"type": "integer"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "queries": {"type": "array", "items": {"type": "string"}},
            "item": {"type": "string"},
        },
    }

    result = repair_arguments(
        {
            "USERID": "u-1",
            "max-results": "10",
            "tag": "vip",
            "query": "hello",
            "items": "single-item",
        },
        schema,
    )

    assert result.arguments == {
        "userId": "u-1",
        "maxResults": 10,
        "tags": ["vip"],
        "queries": ["hello"],
        "item": "single-item",
    }
    assert result.repaired


def test_repair_arguments_skips_ambiguous_or_conflicting_key_renames() -> None:
    ambiguous_schema = {
        "type": "object",
        "properties": {
            "user_id": {"type": "string"},
            "userId": {"type": "string"},
        },
    }
    res_ambiguous = repair_arguments({"user-id": "42"}, ambiguous_schema)
    assert res_ambiguous.arguments == {"user-id": "42"}
    assert res_ambiguous.repaired == ()

    already_supplied = repair_arguments(
        {"userId": "exact", "user_id": "extra"},
        {"type": "object", "properties": {"userId": {"type": "string"}}},
    )
    assert already_supplied.arguments == {"userId": "exact", "user_id": "extra"}

    competing = repair_arguments(
        {"user_id": "a", "user-id": "b"},
        {"type": "object", "properties": {"userId": {"type": "string"}}},
    )
    assert competing.arguments == {"user_id": "a", "user-id": "b"}


def test_repair_arguments_fixes_unambiguous_enum_case() -> None:
    schema = {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["OPEN", "IN_PROGRESS", "CLOSED"]},
            "ambiguous": {"type": "string", "enum": ["open", "OPEN"]},
        },
    }

    result = repair_arguments({"status": "in_progress", "ambiguous": "Open"}, schema)

    assert result.arguments == {"status": "IN_PROGRESS", "ambiguous": "Open"}
    assert len(result.repaired) == 1


def test_repair_arguments_coerces_scalars_to_arrays_when_compatible() -> None:
    schema = {
        "type": "object",
        "properties": {
            "tags": {"type": "array", "items": {"type": "string"}},
            "ids": {"type": "array", "items": {"type": "integer"}},
            "nullable_tags": {
                "anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]
            },
            "str_or_arr": {
                "anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]
            },
            "statuses": {
                "type": "array",
                "items": {"type": "string", "enum": ["ACTIVE", "PAUSED"]},
            },
        },
    }

    result = repair_arguments(
        {
            "tags": "urgent",
            "ids": "7",
            "nullable_tags": "finance",
            "str_or_arr": "keep-scalar",
            "statuses": "active",
        },
        schema,
    )

    assert result.arguments == {
        "tags": ["urgent"],
        "ids": [7],
        "nullable_tags": ["finance"],
        "str_or_arr": "keep-scalar",
        "statuses": ["ACTIVE"],
    }

    bad_scalar = repair_arguments(
        {"ids": True, "tags": None},
        schema,
    )
    assert bad_scalar.arguments == {"ids": True, "tags": None}


def test_repair_arguments_coerces_stringified_primitives_safely() -> None:
    schema = {
        "type": "object",
        "properties": {
            "count": {"type": "integer"},
            "offset": {"type": "integer"},
            "score": {"type": "number"},
            "active": {"type": "boolean"},
            "archived": {"type": "boolean"},
            "string_or_int": {"type": ["string", "integer"]},
            "nullable_int": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        },
    }

    result = repair_arguments(
        {
            "count": "42",
            "offset": "-3",
            "score": "3.25",
            "active": "TRUE",
            "archived": "false",
            "string_or_int": "99",
            "nullable_int": "12",
        },
        schema,
    )

    assert result.arguments == {
        "count": 42,
        "offset": -3,
        "score": 3.25,
        "active": True,
        "archived": False,
        "string_or_int": "99",
        "nullable_int": 12,
    }
    assert type(result.arguments["count"]) is int
    assert type(result.arguments["score"]) is float
    assert type(result.arguments["active"]) is bool

    # Never coerce bool into int, and never coerce non-finite floats.
    unsafe = repair_arguments({"count": True, "score": "NaN"}, schema)
    assert unsafe.arguments["count"] is True
    assert unsafe.arguments["score"] == "NaN"


def test_repair_arguments_fills_explicit_required_boolean_defaults() -> None:
    schema = {
        "type": "object",
        "properties": {
            "dry_run": {"type": "boolean", "default": False},
            "confirm": {"type": "boolean", "default": True},
            "optional_flag": {"type": "boolean", "default": False},
        },
        "required": ["dry_run", "confirm"],
    }

    result = repair_arguments({}, schema)

    assert result.arguments == {"dry_run": False, "confirm": True}
    Draft202012Validator(schema).validate(result.arguments)  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate untyped


def test_repair_arguments_recurses_through_local_refs_and_protects_against_cycles() -> None:
    tree_schema = {
        "type": "object",
        "$defs": {
            "Node": {
                "type": "object",
                "properties": {
                    "nodeId": {"type": "integer"},
                    "status": {"type": "string", "enum": ["OPEN", "CLOSED"]},
                    "children": {"type": "array", "items": {"$ref": "#/$defs/Node"}},
                },
            }
        },
        "properties": {"root": {"$ref": "#/$defs/Node"}},
    }
    original = {
        "root": {
            "node_id": "1",
            "status": "open",
            "children": [{"node_id": "2", "status": "closed"}],
        }
    }

    result = repair_arguments(original, tree_schema)
    assert result.arguments == {
        "root": {
            "nodeId": 1,
            "status": "OPEN",
            "children": [{"nodeId": 2, "status": "CLOSED"}],
        }
    }
    # Pure: original dict was not mutated, and running repair a second time is idempotent.
    assert "node_id" in original["root"]
    second = repair_arguments(result.arguments, tree_schema)
    assert second.arguments == result.arguments
    assert second.repaired == ()

    cyclic_schema = {
        "type": "object",
        "$defs": {
            "A": {"$ref": "#/$defs/B"},
            "B": {"$ref": "#/$defs/A"},
        },
        "properties": {"loop": {"$ref": "#/$defs/A"}},
    }
    cyclic = repair_arguments({"loop": "still-safe"}, cyclic_schema)
    assert cyclic.arguments == {"loop": "still-safe"}

    draft7_schema = {
        "type": "object",
        "definitions": {
            "Filter": {
                "type": "object",
                "properties": {"pageSize": {"type": "integer"}},
            }
        },
        "properties": {"filter": {"$ref": "#/definitions/Filter"}},
    }
    draft7 = repair_arguments({"filter": {"page_size": "25"}}, draft7_schema)
    assert draft7.arguments == {"filter": {"pageSize": 25}}


def test_bounded_schema_error_formats_concise_message_and_respects_max_chars() -> None:
    large_schema = {
        "type": "object",
        "properties": {
            f"field_{i}": {"type": "string", "description": "x" * 200} for i in range(40)
        },
        "required": ["field_0"],
    }
    with pytest.raises(ValidationError) as raised:
        Draft202012Validator(large_schema).validate({})  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate untyped

    message = bounded_schema_error(raised.value, large_schema, max_chars=4000)
    assert len(message) <= 4000
    assert "field_0" in message
    assert "truncated" in message

    tiny = bounded_schema_error(raised.value, large_schema, max_chars=120)
    assert len(tiny) <= 120
    assert "field_0" in tiny

    small_schema = {
        "type": "object",
        "properties": {"count": {"type": "integer"}},
        "required": ["count"],
    }
    with pytest.raises(ValidationError) as nested_err:
        Draft202012Validator(small_schema).validate({"count": "not-an-int"})  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate untyped
    small_msg = bounded_schema_error(nested_err.value, small_schema)
    assert "count" in small_msg
    assert '"integer"' in small_msg
    assert "truncated" not in small_msg
