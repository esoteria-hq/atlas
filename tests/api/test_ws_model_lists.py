"""Settings › Model's model choice through the engine: for each provider a key is brought to, the
models its own list serves to the key that are chat models calling tools, newest first, with
Atlas's recommended one marked, read with the key typed or the one saved and never kept; Atlas's
suggestions when there is no key or the list can't be read. Save tries the model with one small
call that offers it a tool, and a model the provider doesn't have, or one that takes no tools, is
refused plainly and kept nowhere. Each provider's answers are scripted in the shapes its API
reference documents (`tests/fakes/provider_model_lists.py`)."""

import base64
import json
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest

from atlas import config_profile
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness import own_model
from tests.api.rpc import Rpc, RpcError
from tests.fakes import provider_model_lists as lists
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_model_server import FakeModelServer, Served

KEYS = {
    "openai": "sk-proj-the-users-own-key",
    "anthropic": "sk-ant-api03-the-users-own-key",
    "openrouter": "sk-or-v1-the-users-own-key",
    "deepseek": "sk-the-users-deepseek-key",
    "kimi": "sk-the-users-kimi-key",
    "gemini": "AIzaSy-the-users-own-gemini-key",
}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys=set(KEYS.values()))
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _listed(rpc: Rpc, provider: str, key: str | None = None, **more: Any) -> dict[str, Any]:
    return rpc.call("model_key.models", {"provider": provider, "key": key, **more})


def _names(answer: dict[str, Any]) -> list[str]:
    return [each["name"] for each in answer["models"]]


def _recommended(answer: dict[str, Any]) -> list[str]:
    return [each["name"] for each in answer["models"] if each["recommended"]]


@pytest.mark.parametrize(
    ("provider", "expected", "recommended"),
    [
        ("openai", lists.OPENAI_CHOICES, "gpt-6-luna"),
        ("kimi", lists.KIMI_CHOICES, "kimi-k3.1-pro"),
    ],
)
def test_a_key_lists_its_providers_chat_models_that_call_tools_newest_first(
    rpc: Rpc, providers: FakeProviders, provider: str, expected: list[str], recommended: str
) -> None:
    answer = _listed(rpc, provider, KEYS[provider])

    assert answer["listed"] is True
    assert _names(answer) == expected
    assert _recommended(answer) == [recommended]


@pytest.mark.parametrize(
    ("provider", "expected", "recommended"),
    [
        ("anthropic", lists.ANTHROPIC_CHOICES, "claude-sonnet-5-5"),
        ("openrouter", lists.OPENROUTER_CHOICES, "anthropic/claude-sonnet-5.5"),
        ("deepseek", lists.DEEPSEEK_CHOICES, "deepseek-flash"),
        ("gemini", lists.GEMINI_CHOICES, "gemini-3.5-flash-lite"),
    ],
)
def test_a_providers_own_names_for_its_models_come_with_them(
    rpc: Rpc,
    providers: FakeProviders,
    provider: str,
    expected: list[tuple[str, str]],
    recommended: str,
) -> None:
    answer = _listed(rpc, provider, KEYS[provider])

    assert answer["listed"] is True
    assert [(each["name"], each["shown"]) for each in answer["models"]] == expected
    assert _recommended(answer) == [recommended]


def test_the_key_goes_only_to_its_provider_and_never_comes_back(
    rpc: Rpc, providers: FakeProviders
) -> None:
    answer = _listed(rpc, "gemini", KEYS["gemini"])

    assert providers.checks == ["generativelanguage.googleapis.com/v1beta/models"]
    assert KEYS["gemini"] not in json.dumps(providers.addresses)
    assert KEYS["gemini"] not in json.dumps(answer)
    assert rpc.call("model_key.get", {})["provider"] is None, "a list keeps nothing"


def test_with_no_key_typed_the_saved_key_for_that_provider_lists_them(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call("model_key.save", {"provider": "kimi", "model": "kimi-k3", "key": KEYS["kimi"]})

    assert _names(_listed(rpc, "kimi")) == lists.KIMI_CHOICES
    assert _listed(rpc, "openai")["listed"] is False, "another provider's key isn't sent"


@pytest.mark.parametrize("provider", ["openai", "anthropic", "openrouter", "gemini"])
def test_with_no_key_atlass_suggestions_are_offered(
    rpc: Rpc, providers: FakeProviders, provider: str
) -> None:
    offered = {each["name"]: each for each in rpc.call("model_key.get", {})["providers"]}

    answer = _listed(rpc, provider)

    assert answer["listed"] is False
    assert _names(answer) == offered[provider]["models"]
    assert _recommended(answer) == offered[provider]["models"][:1]
    assert providers.checks == []


def test_a_list_that_cant_be_read_falls_back_to_atlass_suggestions(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.unreachable.add("api.openai.com")
    unreached = _listed(rpc, "openai", KEYS["openai"])
    refused = _listed(rpc, "anthropic", "sk-ant-api03-a-revoked-key")

    assert (unreached["listed"], _names(unreached)) == (False, ["gpt-6-luna", "gpt-5.6-luna"])
    assert refused["listed"] is False


def test_the_users_own_server_lists_its_models_that_call_tools(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeModelServer(
        {
            "qwen3:4b": Served(),
            "nomic-embed-text": Served(capabilities=("embedding",)),
            "gemma3:1b": Served(capabilities=("completion",)),
            "llama3.1:8b": Served(),
        }
    )
    own_model.use_http(server)
    try:
        answer = _listed(rpc, "model-server", address="http://127.0.0.1:11434")
        typing = _listed(rpc, "model-server", address="http://127.0.0.1:")
    finally:
        own_model.use_http(None)

    assert answer["listed"] is True
    assert sorted(_names(answer)) == ["llama3.1:8b", "qwen3:4b"]
    assert _recommended(answer) == ["qwen3:4b"]
    assert typing["listed"] is False, "an address still being typed gets the suggestions"


def test_on_esoterias_server_no_model_server_is_listed(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_profile, "_served_as", "dana")

    with pytest.raises(RpcError) as refused:
        _listed(rpc, "model-server", address="http://10.0.0.5:11434")

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


@pytest.mark.parametrize("provider", list(KEYS))
def test_save_tries_the_model_and_keeps_one_that_takes_a_tool(
    rpc: Rpc, providers: FakeProviders, provider: str
) -> None:
    model = {
        "openai": "gpt-6.2-astra",
        "anthropic": "claude-opus-5-5",
        "openrouter": "qwen/qwen3.5-max",
        "deepseek": "deepseek-v4-pro",
        "kimi": "kimi-k3",
        "gemini": "gemini-4-hydrogen",
    }[provider]

    saved = rpc.call(
        "model_key.save", {"provider": provider, "model": model, "key": KEYS[provider]}
    )

    assert (saved["use"], saved["provider"], saved["model"]) == ("own-key", provider, model)
    assert [tried.split(" ")[1] for tried in providers.tries] == [model]


@pytest.mark.parametrize("provider", list(KEYS))
def test_a_model_the_provider_doesnt_have_is_refused_plainly_and_kept_nowhere(
    rpc: Rpc, providers: FakeProviders, provider: str
) -> None:
    providers.missing.add("a-model-with-a-typo")

    with pytest.raises(RpcError, match="has no model named a-model-with-a-typo") as refused:
        rpc.call(
            "model_key.save",
            {"provider": provider, "model": "a-model-with-a-typo", "key": KEYS[provider]},
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert rpc.call("model_key.get", {})["provider"] is None


@pytest.mark.parametrize("provider", list(KEYS))
def test_a_model_that_takes_no_tools_is_refused_plainly_and_kept_nowhere(
    rpc: Rpc, providers: FakeProviders, provider: str
) -> None:
    providers.toolless.add("a-model-without-tools")

    with pytest.raises(RpcError, match="a-model-without-tools can't call tools") as refused:
        rpc.call(
            "model_key.save",
            {"provider": provider, "model": "a-model-without-tools", "key": KEYS[provider]},
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_changed_model_on_the_saved_key_is_tried_before_it_is_kept(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call("model_key.save", {"provider": "openai", "model": "gpt-6-luna", "key": KEYS["openai"]})
    providers.missing.add("gpt-6-lunar")

    with pytest.raises(RpcError, match="OpenAI has no model named gpt-6-lunar"):
        rpc.call("model_key.save", {"provider": "openai", "model": "gpt-6-lunar", "key": None})

    assert rpc.call("model_key.get", {})["model"] == "gpt-6-luna"


def test_a_model_the_provider_wont_run_for_another_reason_is_refused_in_its_words(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.refusals["gpt-4o-search-preview"] = httpx2.Response(
        400,
        json={
            "error": {
                "message": "The requested model 'gpt-4o-search-preview' is not supported with the"
                " Responses API.",
                "type": "invalid_request_error",
                "param": "model",
                "code": None,
            }
        },
    )

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "model_key.save",
            {"provider": "openai", "model": "gpt-4o-search-preview", "key": KEYS["openai"]},
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert str(refused.value.message).startswith(
        "OpenAI won't run gpt-4o-search-preview for Atlas. It said: The requested model"
    )
    assert rpc.call("model_key.get", {})["provider"] is None
