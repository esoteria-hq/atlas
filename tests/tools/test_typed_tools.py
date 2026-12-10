"""Pydantic-derived tool schemas and boundary validation (`atlas.tools.typed_tools`)."""

from __future__ import annotations

import json
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field

import atlas.tools.source_status as source_status_tool
from atlas.tools.declarations import schema_of
from atlas.tools.tool_context import ToolContext
from atlas.tools.typed_tools import schema_from_model, typed_handler

assert source_status_tool is not None


class SampleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, description="Search words.")
    mode: Literal["fast", "deep"] = "fast"
    limit: int | None = Field(default=None, ge=1, le=50, description="Optional row cap.")


def test_schema_from_model_emits_flat_openai_schema() -> None:
    schema = schema_from_model("Run a sample query.", SampleParams)
    assert schema["description"] == "Run a sample query."
    params = schema["parameters"]
    assert "$defs" not in params
    assert "title" not in params
    assert params["type"] == "object"
    assert params["additionalProperties"] is False
    assert params["required"] == ["query"]
    assert params["properties"]["query"] == {
        "type": "string",
        "minLength": 1,
        "description": "Search words.",
    }
    assert params["properties"]["mode"] == {
        "type": "string",
        "enum": ["fast", "deep"],
        "default": "fast",
    }
    assert params["properties"]["limit"] == {
        "type": "integer",
        "minimum": 1,
        "maximum": 50,
        "description": "Optional row cap.",
    }


def test_typed_handler_validates_once_and_rejects_bad_args() -> None:
    seen: list[SampleParams] = []

    def handle(params: SampleParams, _context: ToolContext) -> str:
        seen.append(params)
        return json.dumps({"ok": True, "query": params.query, "mode": params.mode})

    wrapped = typed_handler(SampleParams, handle)
    dummy_ctx = cast("ToolContext", object())

    ok = json.loads(str(wrapped({"query": "acme", "limit": 5}, dummy_ctx)))
    assert ok == {"ok": True, "query": "acme", "mode": "fast"}
    assert seen == [SampleParams(query="acme", mode="fast", limit=5)]

    bad = json.loads(str(wrapped({"query": "", "extra_field": 1}, dummy_ctx)))
    assert bad["error"] == "Invalid tool arguments"
    assert "query" in bad["message"]
    assert "extra_field" in bad["message"]


def test_get_connector_status_derived_schema_matches_contract() -> None:
    schema = schema_of("GetConnectorStatus")
    assert schema is not None
    params = schema["parameters"]
    assert params["type"] == "object"
    assert params["additionalProperties"] is False
    assert set(params["properties"]) == {"server_id"}
    assert params["properties"]["server_id"]["type"] == "string"
