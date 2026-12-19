"""Behavioural parity and cache-reuse tests for catalogue loading, matching, and schema checks."""

from __future__ import annotations

import asyncio
import gzip
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from atlas import apps
from atlas.apps import app_named
from atlas.integrations import api_apps, api_catalogue, provider_catalogues, sales_catalogue
from atlas.integrations.api_catalogue import BadCall, Method
from atlas.integrations.app_actions import AppAction
from atlas.integrations.errors import ProviderError
from atlas.tools import app_action_matching, apps_api, discovery

type Json = dict[str, Any]


def _naive_with_references(schema: Json, components: Json) -> Json:
    definitions: Json = {}
    pending: list[Any] = [schema]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            mapping = cast(Json, value)
            reference = mapping.get("$ref")
            if isinstance(reference, str):
                parts = reference.split("/")
                if len(parts) != 4 or parts[:2] != ["#", "components"]:
                    raise ValueError(f"Unsupported schema reference: {reference}")
                group, name = parts[2:]
                if name not in definitions.setdefault(group, {}):
                    described = components[group][name]
                    definitions[group][name] = described
                    pending.append(described)
            pending.extend(mapping.values())
        elif isinstance(value, list):
            pending.extend(cast(list[Any], value))
    return cast(
        Json, _naive_nullable({**schema, **({"components": definitions} if definitions else {})})
    )


def _naive_nullable(value: Any) -> Any:
    if isinstance(value, dict):
        mapping = cast(Json, value)
        result: Json = {k: _naive_nullable(v) for k, v in mapping.items() if k != "nullable"}
        if mapping.get("nullable") and "type" in result and isinstance(result["type"], str):
            result["type"] = [result["type"], "null"]
        for bound in ("minimum", "maximum"):
            key = "exclusive" + bound.title()
            if isinstance(result.get(key), bool):
                exclusive = result.pop(key)
                if exclusive and bound in result:
                    result[key] = result.pop(bound)
        return result
    return (
        [_naive_nullable(v) for v in cast(list[Any], value)] if isinstance(value, list) else value
    )


@pytest.mark.no_database
def test_hubspot_operations_match_naive_normalization_byte_for_byte() -> None:
    sales_catalogue.operations.cache_clear()
    ops = sales_catalogue.operations("hubspot")
    assert len(ops) == 1495

    gz_path = Path(sales_catalogue.__file__).resolve().parent / "catalogues/sales/hubspot.json.gz"
    catalogue: Json = json.loads(gzip.decompress(gz_path.read_bytes()))
    seen_ids: set[str] = set()
    for document in catalogue["documents"]:
        components: Json = document["components"]
        for entry in document["operations"]:
            op_id = str(entry["id"])
            if op_id in seen_ids:
                op_id = op_id + "_v2"
            seen_ids.add(op_id)
            op = ops[op_id]
            raw_params = tuple(
                resolved
                for p in entry["parameters"]
                if (resolved := sales_catalogue._reference(p, components)).get("in")  # pyright: ignore[reportPrivateUsage] - parity test against naive expansion
                in {"path", "query", "header"}
                and resolved["name"].lower() not in sales_catalogue._RESERVED_HEADERS  # pyright: ignore[reportPrivateUsage] - parity test against naive expansion
            )
            props = {p["name"]: p.get("schema", {"type": "string"}) for p in raw_params}
            req = [p["name"] for p in raw_params if p.get("required") or p["in"] == "path"]
            schema: Json = {
                "type": "object",
                "properties": {
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": req,
                        "additionalProperties": False,
                    }
                },
                "additionalProperties": False,
            }
            if req:
                schema["required"] = ["parameters"]
            body = sales_catalogue._reference(entry["requestBody"], components)  # pyright: ignore[reportPrivateUsage] - parity test against naive expansion
            content = body.get("content", {})
            content_type = next(
                (
                    kind
                    for kind in (
                        "application/json",
                        "multipart/form-data",
                        "application/x-www-form-urlencoded",
                    )
                    if kind in content
                ),
                next(iter(content), "application/json"),
            )
            if content:
                schema["properties"]["body"] = content[content_type].get("schema", {})
                if body.get("required"):
                    schema.setdefault("required", []).append("body")
            expected = _naive_with_references(schema, components)
            assert json.dumps(op.schema) == json.dumps(expected), op_id


@pytest.mark.no_database
def test_sales_operation_arguments_reuses_validator_and_validates_identically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    op = next(
        o
        for o in sales_catalogue.operations("hubspot").values()
        if o.reads and not o.schema.get("required")
    )
    sales_catalogue._VALIDATORS.clear()  # pyright: ignore[reportPrivateUsage] - verifies validator cache reuse
    created = 0
    original = sales_catalogue.Draft202012Validator

    def counting(schema: Json) -> Any:
        nonlocal created
        created += 1
        return cast(Any, original)(schema)

    monkeypatch.setattr(sales_catalogue, "Draft202012Validator", counting)
    first = op.arguments({"parameters": {}})
    second = op.arguments({"parameters": {}})
    assert first == second
    assert created == 1
    with pytest.raises(BadCall):
        op.arguments({"unexpected_key": 1})
    assert created == 1


@pytest.mark.no_database
def test_api_apps_caches_collections_safely_and_reuses_validator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shopify = app_named("shopify")
    assert shopify is not None

    first_methods = api_apps.methods(shopify)
    first_methods["injected"] = next(iter(first_methods.values()))
    second_methods = api_apps.methods(shopify)
    assert "injected" not in second_methods
    assert set(second_methods) == set(first_methods) - {"injected"}

    first_actions = api_apps.actions(shopify)
    original_count = len(first_actions)
    first_actions.clear()
    second_actions = api_apps.actions(shopify)
    assert len(second_actions) == original_count

    for action in second_actions:
        assert api_apps.has_input_schema(shopify, action.id) is (
            second_methods[action.id].input_schema is not None
        )

    schema_action = next(a for a in second_actions if second_methods[a.id].input_schema is not None)
    api_apps._VALIDATORS.clear()  # pyright: ignore[reportPrivateUsage] - verifies validator cache reuse
    created = 0
    original_validator = api_apps.Draft202012Validator

    def counting_validator(schema: Json) -> Any:
        nonlocal created
        created += 1
        return cast(Any, original_validator)(schema)

    monkeypatch.setattr(api_apps, "Draft202012Validator", counting_validator)

    async def exercise() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={}))
        ) as http:
            with pytest.raises(ProviderError):
                await api_apps.send(shopify, http, "tok", schema_action.id, {"__bad__": 1})
            with pytest.raises(ProviderError):
                await api_apps.send(shopify, http, "tok", schema_action.id, {"__bad__": 2})

    asyncio.run(exercise())
    assert created == 1


@pytest.mark.no_database
def test_api_catalogue_search_matches_baseline_and_reuses_cached_terms() -> None:
    methods = list(provider_catalogues.methods("microsoft").values())
    api_catalogue._method_terms.cache_clear()  # pyright: ignore[reportPrivateUsage] - verifies term cache hits

    first = api_catalogue.search(methods, "send email message", limit=8)
    after_first = api_catalogue._method_terms.cache_info()  # pyright: ignore[reportPrivateUsage] - verifies term cache hits
    second = api_catalogue.search(methods, "send email message", limit=8)
    after_second = api_catalogue._method_terms.cache_info()  # pyright: ignore[reportPrivateUsage] - verifies term cache hits

    assert [m.id for m in first] == [m.id for m in second]
    assert after_first.misses > 0
    assert after_second.misses == after_first.misses
    assert after_second.hits > after_first.hits
    assert api_catalogue.search(methods, "", limit=8) == []


@pytest.mark.no_database
def test_app_action_matching_reuses_terms_and_respects_apps_table_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hubspot_actions = [o.action() for o in sales_catalogue.operations("hubspot").values()]
    app_action_matching._action_terms.cache_clear()  # pyright: ignore[reportPrivateUsage] - verifies term cache hits

    first = app_action_matching.matching(
        {"hubspot": hubspot_actions}, "create contact deal", compose=False
    )
    info_first = app_action_matching._action_terms.cache_info()  # pyright: ignore[reportPrivateUsage] - verifies term cache hits
    second = app_action_matching.matching(
        {"hubspot": hubspot_actions}, "create contact deal", compose=False
    )
    info_second = app_action_matching._action_terms.cache_info()  # pyright: ignore[reportPrivateUsage] - verifies term cache hits

    assert [(f.action.id, f.score, f.runs) for f in first] == [
        (f.action.id, f.score, f.runs) for f in second
    ]
    assert info_first.misses > 0
    assert info_second.misses == info_first.misses
    assert info_second.hits > info_first.hits

    shopify = app_named("shopify")
    assert shopify is not None
    monkeypatch.setattr(apps, "APPS", (replace(shopify, name="CustomShop"),))
    renamed = app_action_matching._without_app_names(["custom", "shop", "orders"])  # pyright: ignore[reportPrivateUsage] - verifies app index invalidation
    assert renamed == ["orders"]


@pytest.mark.no_database
def test_discovery_schema_problem_reuses_validator_and_checks_identically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    schema: Json = {
        "type": "object",
        "properties": {"count": {"type": "integer", "minimum": 1}},
        "required": ["count"],
        "additionalProperties": False,
    }
    discovery._VALIDATORS.clear()  # pyright: ignore[reportPrivateUsage] - verifies validator cache reuse
    created = 0
    original = discovery.Draft202012Validator

    def counting(target: Json) -> Any:
        nonlocal created
        created += 1
        return cast(Any, original)(target)

    monkeypatch.setattr(discovery, "Draft202012Validator", counting)
    assert discovery.schema_problem(schema, {"count": 3}) is None
    assert discovery.schema_problem(schema, {"count": 0}) is not None
    assert discovery.schema_problem(schema, {}) is not None
    assert created == 1


@pytest.mark.no_database
def test_apps_api_actions_deduplicates_across_connections_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_batch = [
        AppAction("a1", "first", {"type": "object"}),
        AppAction("a2", "second", {"type": "object"}),
    ]
    second_batch = [
        AppAction("a2", "duplicate", {"type": "object"}),
        AppAction("a3", "third", {"type": "object"}),
    ]
    batches = iter([first_batch, second_batch])

    async def fake_actions(_reach: Any) -> list[AppAction]:
        return next(batches)

    class _Conn:
        provider = "shopify"

    class _Reach:
        connection = _Conn()

    monkeypatch.setattr(apps_api.app_actions, "actions", fake_actions)
    found, problems = asyncio.run(
        apps_api._actions([cast(Any, _Reach()), cast(Any, _Reach())])  # pyright: ignore[reportPrivateUsage] - directly tests _actions dedup
    )
    assert problems == []
    assert [a.id for a in found["shopify"]] == ["a1", "a2", "a3"]
    assert [a.about for a in found["shopify"]] == ["first", "second", "third"]


@pytest.mark.no_database
def test_api_catalogue_request_still_fills_path_and_query_params() -> None:
    method = Method(
        id="items.get",
        http_method="GET",
        url="https://api.example.com/{+resource}/items/{id}",
        about="Get item",
        parameters={
            "resource": {"in": "path", "required": True},
            "id": {"in": "path", "required": True},
            "limit": {"in": "query"},
        },
        body=None,
        product="Example",
        hints="",
        reads=True,
        refused=None,
    )
    url, query = api_catalogue.request(method, {"resource": "a/b", "id": "42", "limit": 10})
    assert url == "https://api.example.com/a/b/items/42"
    assert query == {"limit": 10}
