"""Live model discovery for Codex (ChatGPT subscription), Claude Code (Claude subscription), and
OpenRouter public/keyed catalogs, plus caching, refresh, and real Codex catalog entry cloning."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from atlas.harness import (
    claude_subscription,
    codex_app_server,
    codex_program,
    codex_subscription,
    model_lists,
    own_model,
)
from tests.api.rpc import Rpc
from tests.api.test_ws_model_lists import KEYS
from tests.fakes import provider_model_lists as lists
from tests.fakes.fake_codex import FakeCodex
from tests.fakes.fake_model_providers import FakeProviders

ON_MAX: dict[str, object] = {
    "loggedIn": True,
    "authMethod": "claude.ai",
    "apiProvider": "firstParty",
    "email": "dana@example.com",
    "subscriptionType": "max",
    "planTier": "max_20x",
}


def _claude_says(folder: Path, status: dict[str, object]) -> None:
    program = folder / "claude"
    program.write_text(
        f"#!/bin/sh\n[ \"$*\" = 'auth status --json' ] || exit 2\necho '{json.dumps(status)}'\n",
        encoding="utf-8",
    )
    program.chmod(0o755)


def _codex_installed(folder: Path) -> None:
    program = folder / "codex"
    program.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    program.chmod(0o755)


CODEX_LIVE_MODELS: list[dict[str, Any]] = [
    {
        "id": "gpt-6.2-sol",
        "model": "gpt-6.2-sol",
        "displayName": "GPT-6.2-Sol",
        "hidden": False,
        "isDefault": True,
        "supportedReasoningEfforts": [
            {"reasoningEffort": "low"},
            {"reasoningEffort": "medium"},
            {"reasoningEffort": "high"},
            {"reasoningEffort": "xhigh"},
        ],
    },
    {
        "id": "gpt-6.2-astra",
        "model": "gpt-6.2-astra",
        "displayName": "GPT-6.2-Astra",
        "hidden": False,
        "isDefault": False,
        "supportedReasoningEfforts": [
            {"reasoningEffort": "low"},
            {"reasoningEffort": "medium"},
            {"reasoningEffort": "high"},
            {"reasoningEffort": "max"},
        ],
    },
    {
        "id": "gpt-reserve",
        "model": "gpt-reserve",
        "displayName": "GPT-Reserve",
        "hidden": True,
        "isDefault": False,
    },
]

CLAUDE_LIVE_MODELS: list[dict[str, Any]] = [
    {
        "value": "default",
        "resolvedModel": "claude-opus-5-5",
        "displayName": "Default (recommended)",
        "supportedEffortLevels": ["low", "medium", "high", "max"],
    },
    {
        "value": "opus",
        "resolvedModel": "claude-opus-5-5",
        "displayName": "Opus 5.5",
        "supportedEffortLevels": ["low", "medium", "high", "max"],
    },
    {
        "value": "fable",
        "resolvedModel": "claude-fable-5-2",
        "displayName": "Fable 5.2",
        "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"],
    },
    {
        "value": "claude-haiku-4-5-20251001",
        "resolvedModel": "claude-haiku-4-5-20251001",
        "displayName": "Haiku 4.5",
    },
]


@pytest.fixture(autouse=True)
def _reset_caches() -> Iterator[None]:
    model_lists.clear_cache()
    codex_subscription.clear_models_cache()
    claude_subscription.clear_models_cache()
    yield
    model_lists.clear_cache()
    codex_subscription.clear_models_cache()
    claude_subscription.clear_models_cache()


@pytest.fixture
def bin_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for module in (claude_subscription, codex_subscription):
        places = tuple(place for place in module.INSTALL_PLACES if place.startswith("~"))
        monkeypatch.setattr(module, "INSTALL_PLACES", places)
    return folder


@pytest.fixture
def fake_codex() -> Iterator[FakeCodex]:
    fake = FakeCodex()
    codex_app_server.use_server(fake.start)
    yield fake
    codex_app_server.use_server(None)


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys=set(KEYS.values()))
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def test_codex_live_models_come_from_codex_model_list_and_refresh_picks_up_new_releases(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex
) -> None:
    _codex_installed(bin_folder)
    fake_codex.models_list = list(CODEX_LIVE_MODELS)

    first = rpc.call("model_key.programs", {})["chatgpt"]
    assert first["models_listed"] is True
    assert first["models"] == ["gpt-6.2-sol", "gpt-6.2-astra"]
    assert [(c["name"], c["shown"], c["recommended"]) for c in first["model_choices"]] == [
        ("gpt-6.2-sol", "GPT-6.2-Sol", True),
        ("gpt-6.2-astra", "GPT-6.2-Astra", False),
    ]
    assert first["model_choices"][0]["efforts"] == ["low", "medium", "high", "xhigh"]
    assert first["model_choices"][1]["efforts"] == ["low", "medium", "high", "max"]

    fake_codex.models_list = [
        {
            "id": "gpt-6.3-astra",
            "model": "gpt-6.3-astra",
            "displayName": "GPT-6.3-Astra",
            "hidden": False,
            "isDefault": False,
            "supportedReasoningEfforts": [
                {"reasoningEffort": "low"},
                {"reasoningEffort": "medium"},
                {"reasoningEffort": "high"},
                {"reasoningEffort": "xhigh"},
                {"reasoningEffort": "max"},
                {"reasoningEffort": "ultra"},
            ],
        },
        *CODEX_LIVE_MODELS,
    ]
    refreshed = rpc.call("model_key.programs", {"refresh": True})["chatgpt"]
    assert "gpt-6.3-astra" in refreshed["models"]
    assert refreshed["model_choices"][0]["efforts"] == [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultra",
    ]


def test_codex_write_models_clones_real_catalog_entry_from_models_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    codex_home = home / ".codex"
    codex_home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    (codex_home / "models_cache.json").write_text(
        json.dumps(
            {
                "models": [
                    {
                        "slug": "gpt-6.2-astra",
                        "display_name": "GPT-6.2-Astra",
                        "description": "Most capable model",
                        "visibility": "list",
                        "priority": 2,
                        "context_window": 272000,
                        "shell_type": "shell_command",
                        "tool_mode": "code_mode_only",
                        "model_messages": {"instructions_template": "You are Codex"},
                        "apply_patch_tool_type": "freeform",
                        "experimental_supported_tools": ["clock", "multi_agent_v2_in_code_mode"],
                        "include_skills_usage_instructions": True,
                        "supports_search_tool": True,
                        "use_responses_lite": True,
                        "node_repl_disabled": False,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    written = codex_program.write_models(tmp_path, "gpt-6.2-astra", "high", sign_in="program")
    [entry] = json.loads(written.read_text(encoding="utf-8"))["models"]
    assert entry["slug"] == "gpt-6.2-astra"
    assert entry["display_name"] == "GPT-6.2-Astra"
    assert entry["context_window"] == 272000
    assert entry["shell_type"] == "disabled"
    assert "tool_mode" not in entry
    assert "model_messages" not in entry
    assert entry["apply_patch_tool_type"] is None
    assert entry["experimental_supported_tools"] == []
    assert entry["include_skills_usage_instructions"] is False
    assert entry["supports_search_tool"] is False
    assert entry["use_responses_lite"] is False
    assert entry["supports_parallel_tool_calls"] is True
    assert entry["node_repl_disabled"] is True
    assert entry["default_reasoning_level"] == "high"


def test_claude_live_models_resolve_aliases_and_surface_through_programs(
    rpc: Rpc, bin_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _claude_says(bin_folder, ON_MAX)
    parsed = claude_subscription.parse_sdk_models(CLAUDE_LIVE_MODELS)
    assert [(c.name, c.shown, c.recommended, c.efforts) for c in parsed] == [
        ("claude-opus-5-5", "Opus 5.5", True, ("low", "medium", "high", "max")),
        ("claude-fable-5-2", "Fable 5.2", False, ("low", "medium", "high", "xhigh", "max")),
        ("claude-haiku-4-5-20251001", "Haiku 4.5", False, None),
    ]

    async def _fake_live(
        _sign_in: claude_subscription.ClaudeSignIn, *, refresh: bool = False
    ) -> tuple[model_lists.ModelChoice, ...]:
        return parsed

    monkeypatch.setattr(claude_subscription, "models", _fake_live)
    claude = rpc.call("model_key.programs", {})["claude"]
    assert claude["models_listed"] is True
    assert claude["models"] == [
        "claude-opus-5-5",
        "claude-fable-5-2",
        "claude-haiku-4-5-20251001",
    ]
    assert claude["model_choices"][1]["shown"] == "Fable 5.2"


def test_openrouter_fetches_public_models_without_key_and_refreshes_on_demand(
    rpc: Rpc, providers: FakeProviders
) -> None:
    public = rpc.call("model_key.models", {"provider": "openrouter", "key": None})
    assert public["listed"] is True
    assert [(m["name"], m["shown"]) for m in public["models"]] == lists.OPENROUTER_CHOICES
    assert providers.checks == ["openrouter.ai/api/v1/models"]

    cached = rpc.call("model_key.models", {"provider": "openrouter", "key": None})
    assert cached == public
    assert providers.checks == ["openrouter.ai/api/v1/models"]

    updated_list = dict(lists.OPENROUTER_LIST)
    updated_list["data"] = [
        {
            "id": "openai/gpt-6.3-astra",
            "name": "OpenAI: GPT-6.3 Astra",
            "created": 1_900_000_000,
            "supported_parameters": ["tools", "temperature"],
            "architecture": {"output_modalities": ["text"]},
        },
        *lists.OPENROUTER_LIST["data"],
    ]
    providers.lists["openrouter.ai/api/v1/models"] = updated_list

    refreshed = rpc.call(
        "model_key.models", {"provider": "openrouter", "key": None, "refresh": True}
    )
    assert refreshed["models"][0]["name"] == "openai/gpt-6.3-astra"
    assert providers.checks == ["openrouter.ai/api/v1/models", "openrouter.ai/api/v1/models"]

    keyed = rpc.call("model_key.models", {"provider": "openrouter", "key": KEYS["openrouter"]})
    assert keyed["listed"] is True
    assert providers.checks[-1] == "openrouter.ai/api/v1/models/user"


def test_programs_reports_cli_updates_for_codex_and_claude_when_newer_release_exists(
    rpc: Rpc, bin_folder: Path, fake_codex: FakeCodex, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx2

    from atlas.harness import plan_updates

    # Fake Claude binary answering both `auth status --json` and `--version`.
    claude_bin = bin_folder / "claude"
    claude_bin.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then echo "2.1.332 (Claude Code)"; exit 0; fi\n'
        f"echo '{json.dumps(ON_MAX)}'\n",
        encoding="utf-8",
    )
    claude_bin.chmod(0o755)
    # Fake Codex installed via npm layout so update_command picks npm.
    npm_pkg = bin_folder / "node_modules" / "@openai" / "codex" / "bin"
    npm_pkg.mkdir(parents=True)
    real_codex = npm_pkg / "codex"
    real_codex.write_text("#!/bin/sh\necho 'codex-cli 0.174.0'\n", encoding="utf-8")
    real_codex.chmod(0o755)
    (bin_folder / "codex").symlink_to(real_codex)

    fake_codex.version = "0.174.0"
    fake_codex.models_list = list(CODEX_LIVE_MODELS)

    async def _no_live_claude(
        _sign_in: claude_subscription.ClaudeSignIn, *, refresh: bool = False
    ) -> tuple[model_lists.ModelChoice, ...]:
        return ()

    monkeypatch.setattr(claude_subscription, "models", _no_live_claude)

    latest = {"codex": "0.177.4", "claude": "2.1.341"}

    class _FakeReleases(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if "registry.npmjs.org" in str(request.url):
                return httpx2.Response(
                    200,
                    json={"version": latest["codex"]},
                    request=request,
                )
            if "downloads.claude.ai" in str(request.url):
                return httpx2.Response(200, text=f"{latest['claude']}\n", request=request)
            return httpx2.Response(404, request=request)

    plan_updates.use_http(_FakeReleases())

    programs = rpc.call("model_key.programs", {"refresh": True})
    assert programs["chatgpt"]["version"] == "0.174.0"
    assert programs["chatgpt"]["latest_version"] == "0.177.4"
    assert programs["chatgpt"]["update"] == "npm install -g @openai/codex@latest"

    assert programs["claude"]["version"] == "2.1.332"
    assert programs["claude"]["latest_version"] == "2.1.341"
    assert programs["claude"]["update"] == "claude update"

    # Once up to date, latest_version and update clear on refresh.
    fake_codex.version = "0.177.4"
    claude_bin.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then echo "2.1.341 (Claude Code)"; exit 0; fi\n'
        f"echo '{json.dumps(ON_MAX)}'\n",
        encoding="utf-8",
    )
    claude_bin.chmod(0o755)

    refreshed = rpc.call("model_key.programs", {"refresh": True})
    assert refreshed["chatgpt"]["version"] == "0.177.4"
    assert refreshed["chatgpt"]["latest_version"] is None
    assert refreshed["chatgpt"]["update"] is None
    assert refreshed["claude"]["version"] == "2.1.341"
    assert refreshed["claude"]["latest_version"] is None
    assert refreshed["claude"]["update"] is None
