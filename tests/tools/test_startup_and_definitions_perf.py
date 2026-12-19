"""Performance and caching invariants for startup clients, lazy imports, and tool definitions."""

import asyncio
import importlib
import json
import ssl
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, Field

from atlas import files_computer
from atlas.integrations import providers
from atlas.tools import (
    coding_agent,
    mac_documents,
    mac_file_changes,
    mac_files,
    registry,
    subagents,
    typed_tools,
)
from atlas.tools.declarations import register, unregister
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.subagent_types import OFFERED_TYPES


def test_import_atlas_api_app_skips_eager_anthropic_and_docx() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    probe = (
        "import json, sys; "
        "import atlas.api.app; "
        "print(json.dumps({'anthropic': 'anthropic' in sys.modules, "
        "'docx': 'docx' in sys.modules}))"
    )
    completed = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = json.loads(completed.stdout.strip().splitlines()[-1])
    assert loaded["anthropic"] is False, "importing atlas.api.app eagerly loaded anthropic"
    assert loaded["docx"] is False, "importing atlas.api.app eagerly loaded docx"


def test_providers_from_config_shares_single_ssl_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    providers._ssl_context.cache_clear()  # pyright: ignore[reportPrivateUsage] - resets process SSL context cache for test isolation

    calls = 0
    real_create = ssl.create_default_context

    def counted(*args: Any, **kwargs: Any) -> ssl.SSLContext:
        nonlocal calls
        calls += 1
        return real_create(*args, **kwargs)

    monkeypatch.setattr(ssl, "create_default_context", counted)

    built = providers.providers_from_config()
    try:
        set_up = list(built._set_up.values())  # pyright: ignore[reportPrivateUsage] - inspects registered provider clients
        assert len(set_up) > 10
        assert calls == 1, f"expected 1 SSLContext build for {len(set_up)} providers, got {calls}"
        assert len({id(provider.http) for provider in set_up}) == len(set_up)
        assert isinstance(built.public_http, httpx.AsyncClient)
        assert calls == 1, "public_http should reuse the cached default SSLContext"
    finally:
        asyncio.run(built.aclose())
        providers._ssl_context.cache_clear()  # pyright: ignore[reportPrivateUsage] - restores clean cache after test


def test_registry_definitions_deduplicates_shared_check_fn_per_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checks = 0
    enabled = True

    def shared_check() -> bool:
        nonlocal checks
        checks += 1
        return enabled

    def noop(_args: JsonObject, _context: ToolContext) -> str:
        return "{}"

    names = ("_PerfCheckOne", "_PerfCheckTwo", "_PerfCheckThree")
    schema: JsonObject = {
        "description": "Test tool",
        "parameters": {"type": "object", "properties": {}},
    }
    for name in names:
        register(
            name,
            schema,
            noop,
            check_fn=shared_check,
            namespace="atlas",
            step=("check", "perf"),
        )
    try:

        def test_tools(_toolset: str) -> tuple[str, ...]:
            return names

        monkeypatch.setattr(registry, "tools_in", test_tools)

        first = registry.definitions("chat")
        assert [tool["name"] for tool in first] == list(names)
        assert checks == 1, f"shared check_fn should run once per definitions() call, ran {checks}x"

        enabled = False
        second = registry.definitions("chat")
        assert second == []
        assert checks == 2, "definitions() must re-evaluate check_fn on subsequent calls"
    finally:
        for name in names:
            unregister(name)


def test_registry_definitions_chat_is_identical_cold_and_warm() -> None:
    importlib.import_module("atlas.api.app")

    subagents._cached_start_schema.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build
    coding_agent._cached_schema.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build
    mac_files._cached_search.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build
    mac_files._cached_list.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build
    mac_file_changes._cached_open_schema.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build
    mac_file_changes._cached_change_schema.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build
    mac_documents._cached_schema.cache_clear()  # pyright: ignore[reportPrivateUsage] - exercises cold schema build

    cold = registry.definitions("chat", users_own=True)
    warm = registry.definitions("chat", users_own=True)
    assert json.dumps(cold, sort_keys=True) == json.dumps(warm, sort_keys=True)
    assert len(cold) > 50


def test_parameters_from_model_caches_and_isolates_mutations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SampleParams(BaseModel):
        query: str = Field(description="Original description")
        tags: list[str] | None = Field(default=None)

    schema_builds = 0
    original = SampleParams.model_json_schema

    def counted_schema(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal schema_builds
        schema_builds += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(SampleParams, "model_json_schema", counted_schema)

    first = typed_tools.parameters_from_model(SampleParams)
    first["properties"]["query"]["description"] = "mutated"
    second = typed_tools.parameters_from_model(SampleParams)

    assert schema_builds == 1
    assert second["properties"]["query"]["description"] == "Original description"


def test_dynamic_schemas_memoize_and_reflect_state_changes() -> None:
    subagents._cached_start_schema.cache_clear()  # pyright: ignore[reportPrivateUsage] - verifies memoization hits
    first_task = subagents._start_schema(OFFERED_TYPES, listed=False)  # pyright: ignore[reportPrivateUsage] - tests cached schema builder directly
    second_task = subagents._start_schema(OFFERED_TYPES, listed=False)  # pyright: ignore[reportPrivateUsage] - tests cached schema builder directly
    assert first_task is second_task
    assert subagents._cached_start_schema.cache_info().hits == 1  # pyright: ignore[reportPrivateUsage] - confirms cache hit

    original = files_computer._computers  # pyright: ignore[reportPrivateUsage] - captures global computer state to restore
    try:
        files_computer.set_computers(files_computer.FilesComputers(mac=True, commands=True))
        mac_search = mac_files._search()  # pyright: ignore[reportPrivateUsage] - tests memoized dynamic schema
        assert mac_search is mac_files._search()  # pyright: ignore[reportPrivateUsage] - verifies cache reuse
        assert "Mac" in str(mac_search["description"])

        files_computer.set_computers(
            files_computer.FilesComputers(engine="linux", mac=False, commands=False)
        )
        linux_search = mac_files._search()  # pyright: ignore[reportPrivateUsage] - tests cache invalidation on state change
        assert linux_search is not mac_search
        assert "user's computer" in str(linux_search["description"])
    finally:
        files_computer.set_computers(original)
