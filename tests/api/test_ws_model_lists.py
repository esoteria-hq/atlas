"""Settings › Language's model choice through the engine: for each provider a key is brought to, the
models its own list serves to the key that are chat models calling tools, newest first, with
Atlas's recommended one marked, read with the key typed or the one saved and never kept; Atlas's
suggestions when there is no key or the list can't be read. Save tries the model with one small
call that offers it a tool, and a model the provider doesn't have, or one that takes no tools, is
refused plainly and kept nowhere. Each provider's answers are scripted in the shapes its API
reference documents (`tests/fakes/provider_model_lists.py`)."""

import base64
import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest

from atlas import config_profile
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness import own_model
from tests.api.rpc import Rpc, RpcError
from tests.fakes import provider_model_lists as lists
from tests.fakes.fake_model_providers import FakeProviders, Quota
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


@pytest.mark.parametrize("provider", list(KEYS))
def test_a_model_that_refuses_reasoning_effort_falls_back_and_saves(
    rpc: Rpc, providers: FakeProviders, provider: str
) -> None:
    providers.unthinking.add("a-model-that-thinks-not")

    saved = rpc.call(
        "model_key.save",
        {"provider": provider, "model": "a-model-that-thinks-not", "key": KEYS[provider]},
    )

    assert (saved["use"], saved["provider"], saved["model"]) == (
        "own-key",
        provider,
        "a-model-that-thinks-not",
    )


def test_save_uses_chosen_effort_and_steps_down_max_when_capped_at_high(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call("model_key.set_effort", {"effort": "max"})
    seen: list[str | None] = []

    class _CapAtHigh(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "POST" and request.url.path.endswith("/responses"):
                body: dict[str, Any] = json.loads(request.content)
                reasoning: dict[str, Any] = body.get("reasoning") or {}
                raw: object = reasoning.get("effort")
                effort: str | None = raw if isinstance(raw, str) else None
                seen.append(effort)
                if effort == "xhigh":
                    return httpx2.Response(
                        400,
                        json={
                            "error": {
                                "message": (
                                    "Invalid value: 'xhigh'. 'reasoning.effort' must be"
                                    " low, medium, or high."
                                ),
                                "type": "invalid_request_error",
                            }
                        },
                    )
            return await providers.handle_async_request(request)

    own_model.use_http(_CapAtHigh())
    saved = rpc.call(
        "model_key.save",
        {"provider": "openai", "model": "gpt-6-luna", "key": KEYS["openai"]},
    )

    assert saved["model"] == "gpt-6-luna"
    assert seen == ["xhigh", "high"]


def test_openrouter_keeps_multimodal_text_audio_models_and_skips_image_generators(
    rpc: Rpc, providers: FakeProviders
) -> None:
    openrouter_list = dict(lists.OPENROUTER_LIST)
    openrouter_list["data"] = [
        *lists.OPENROUTER_LIST["data"],
        {
            "id": "openai/gpt-audio-chat",
            "canonical_slug": "openai/gpt-audio-chat",
            "name": "OpenAI: GPT Audio Chat",
            "created": 1_795_000_000,
            "context_length": 128_000,
            "architecture": {
                "modality": "text->text+audio",
                "input_modalities": ["text"],
                "output_modalities": ["text", "audio"],
                "tokenizer": "Other",
            },
            "supported_parameters": ["tools", "tool_choice"],
        },
    ]
    providers.lists["openrouter.ai/api/v1/models/user"] = openrouter_list

    names = _names(_listed(rpc, "openrouter", KEYS["openrouter"]))

    assert "openai/gpt-audio-chat" in names
    assert "google/gemini-3.1-flash-image" not in names


@pytest.mark.parametrize(
    ("provider", "busy"),
    [
        ("gemini", Quota("day").answer()),
        ("gemini", Quota("minute").answer()),
        ("openai", httpx2.Response(429, json={"error": {"message": "Rate limit reached"}})),
        ("anthropic", httpx2.Response(408, json={"error": {"message": "Request timed out"}})),
    ],
)
def test_a_provider_too_busy_to_try_the_model_says_try_again_in_a_moment(
    rpc: Rpc, providers: FakeProviders, provider: str, busy: httpx2.Response
) -> None:
    providers.refusals["a-busy-model"] = busy

    with pytest.raises(RpcError, match="Try again in a moment") as refused:
        rpc.call(
            "model_key.save", {"provider": provider, "model": "a-busy-model", "key": KEYS[provider]}
        )

    assert refused.value.code == RpcErrorCode.UNAVAILABLE
    assert "won't run" not in str(refused.value.message)


def test_a_gemini_model_its_free_tier_leaves_out_is_refused_plainly(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.refusals["gemini-4-carbon"] = Quota("none").answer()

    with pytest.raises(RpcError, match="Gemini's free tier doesn't include gemini-4-carbon") as no:
        rpc.call(
            "model_key.save",
            {"provider": "gemini", "model": "gemini-4-carbon", "key": KEYS["gemini"]},
        )

    assert no.value.code == RpcErrorCode.INVALID_PARAMS


@pytest.mark.parametrize("status", [401, 403])
def test_a_refusal_of_the_key_at_the_try_logs_none_of_the_providers_words(
    rpc: Rpc, providers: FakeProviders, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    said = "Incorrect API key provided: sk-proj-****-key. You can find your API key at platform."
    providers.refusals["gpt-6-luna"] = httpx2.Response(status, json={"error": {"message": said}})
    caplog.set_level(logging.DEBUG)

    with pytest.raises(RpcError, match="refused that key"):
        rpc.call(
            "model_key.save", {"provider": "openai", "model": "gpt-6-luna", "key": KEYS["openai"]}
        )

    assert "sk-proj-" not in caplog.text
    assert "Incorrect API key" not in caplog.text


def _save(rpc: Rpc, provider: str, model: str) -> None:
    rpc.call("model_key.save", {"provider": provider, "model": model, "key": KEYS[provider]})


@pytest.mark.parametrize(
    ("provider", "model"),
    [("openai", "gpt-6.2-astra"), ("gemini", "gemini-4-hydrogen"), ("kimi", "kimi-k3")],
)
def test_a_listed_model_save_found_takes_no_tools_is_left_out_of_the_list_after(
    rpc: Rpc, providers: FakeProviders, provider: str, model: str
) -> None:
    providers.toolless.add(model)
    before = _names(_listed(rpc, provider, KEYS[provider]))

    with pytest.raises(RpcError, match="can't call tools"):
        _save(rpc, provider, model)
    after = _names(_listed(rpc, provider, KEYS[provider]))

    assert model in before
    assert after == [each for each in before if each != model]
    assert len(providers.tries) == 1, "reading the list tries no model"


def test_a_listed_model_openais_responses_api_doesnt_serve_is_left_out_after_save(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.refusals["gpt-5.6-luna"] = httpx2.Response(
        400,
        json={
            "error": {
                "message": "The requested model 'gpt-5.6-luna' is not supported with the"
                " Responses API.",
                "type": "invalid_request_error",
                "param": "model",
                "code": None,
            }
        },
    )

    with pytest.raises(RpcError, match="won't run gpt-5.6-luna"):
        _save(rpc, "openai", "gpt-5.6-luna")

    assert _names(_listed(rpc, "openai", KEYS["openai"])) == ["gpt-6.2-astra", "gpt-6-luna"]


# How OpenAI refused a tool's schema live on 2026-12-05: Atlas's fault, not the model's.
_SCHEMA_REFUSED = (
    "Invalid schema for function 'Ready': In context=(), 'additionalProperties' is required to be"
    " supplied and to be false."
)


@pytest.mark.parametrize(
    ("provider", "model", "refusal"),
    [
        ("openai", "gpt-6-luna", httpx2.Response(429, json={"error": {"message": "Rate limit"}})),
        (
            "openai",
            "gpt-6-luna",
            httpx2.Response(
                400,
                json={
                    "error": {
                        "message": _SCHEMA_REFUSED,
                        "type": "invalid_request_error",
                        "param": "tools[0].parameters",
                        "code": "invalid_function_parameters",
                    }
                },
            ),
        ),
        (
            "deepseek",
            "deepseek-flash",
            httpx2.Response(
                400,
                json={
                    "error": {
                        "message": "Invalid schema for function 'Ready': at '/type': \"objekt\" is"
                        " not valid under any of the schemas listed in the 'anyOf' keyword",
                        "type": "invalid_request_error",
                        "param": None,
                        "code": "invalid_request_error",
                    }
                },
            ),
        ),
        ("gemini", "gemini-3.8-flash", Quota("none").answer()),
        (
            "openai",
            "gpt-6-luna",
            httpx2.Response(
                404,
                json={
                    "error": {
                        "message": "Your organization must be verified to use the model"
                        " `gpt-6-luna`.",
                        "type": "invalid_request_error",
                    }
                },
            ),
        ),
    ],
)
def test_a_refusal_of_the_key_the_moment_or_atlass_own_tool_leaves_the_list_as_it_was(
    rpc: Rpc, providers: FakeProviders, provider: str, model: str, refusal: httpx2.Response
) -> None:
    providers.refusals[model] = refusal
    before = _names(_listed(rpc, provider, KEYS[provider]))

    with pytest.raises(RpcError) as refused:
        _save(rpc, provider, model)

    assert "can't call tools" not in str(refused.value.message)
    assert _names(_listed(rpc, provider, KEYS[provider])) == before


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("openai", "gpt-6.2-astra"),
        ("anthropic", "claude-haiku-5-5"),
        ("openrouter", "qwen/qwen3.5-max"),
        ("gemini", "gemini-4-hydrogen"),
        ("kimi", "kimi-k3"),
    ],
)
def test_a_listed_model_that_refuses_a_chats_settings_is_left_out_of_the_list_after(
    rpc: Rpc, providers: FakeProviders, provider: str, model: str
) -> None:
    providers.refusals[model] = httpx2.Response(
        400,
        json={"error": {"message": "This model does not support structured outputs."}},
    )
    before = _names(_listed(rpc, provider, KEYS[provider]))

    with pytest.raises(RpcError, match=f"won't run {model} for Atlas"):
        _save(rpc, provider, model)

    assert model in before
    assert _names(_listed(rpc, provider, KEYS[provider])) == [
        each for each in before if each != model
    ]


def test_a_model_the_name_rules_leave_out_that_save_kept_is_listed_after(
    rpc: Rpc, providers: FakeProviders
) -> None:
    _save(rpc, "openai", "gpt-4o-search-preview")

    assert _names(_listed(rpc, "openai", KEYS["openai"])) == [
        *lists.OPENAI_CHOICES,
        "gpt-4o-search-preview",
    ]


def test_the_latest_try_of_a_model_decides_whether_it_is_listed(
    rpc: Rpc, providers: FakeProviders
) -> None:
    providers.toolless.add("gpt-6.2-astra")
    with pytest.raises(RpcError, match="can't call tools"):
        _save(rpc, "openai", "gpt-6.2-astra")
    providers.toolless.clear()

    _save(rpc, "openai", "gpt-6.2-astra")

    assert _names(_listed(rpc, "openai", KEYS["openai"])) == lists.OPENAI_CHOICES
