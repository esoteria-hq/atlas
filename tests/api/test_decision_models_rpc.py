"""End-to-end tests for Models › Decision RPCs, config persistence, and provider dispatch."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from atlas import config, decision_models, provider_keys
from atlas.api import llm_decider
from atlas.integrations.decision_providers import ProviderDecider, ProviderDeciderConfig
from atlas.integrations.typesafe import Choice, Noul
from atlas.store import db
from tests.api.rpc import Rpc, RpcError

INVALID_PARAMS = -32602


def test_decision_rpc_supports_none_language_dedicated_providers_and_key_removal(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key_name in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "PERPLEXITY_API_KEY",
        "OPENROUTER_API_KEY",
        "GEMINI_API_KEY",
        "DEEPSEEK_API_KEY",
        "TYPESAFE_API_KEY",
    ):
        monkeypatch.delenv(key_name, raising=False)

    initial = rpc.call("decision.get")
    ids = [p["id"] for p in initial["providers"]]
    assert ids == [
        "openai",
        "anthropic",
        "perplexity",
        "openrouter",
        "gemini",
        "deepseek",
        "typesafe",
        "local",
    ]

    as_none = rpc.call("decision.choose", {"request_key": uuid.uuid4().hex, "provider": "off"})
    assert as_none["mode"] == "none"
    assert as_none["raw_provider"] == "off"
    assert config.decision_model().provider == "off"

    as_llm = rpc.call("decision.choose", {"request_key": uuid.uuid4().hex, "provider": "llm"})
    assert as_llm["mode"] == "same_as_language"
    assert config.decision_model().provider == "llm"

    with pytest.raises(RpcError) as missing_key:
        rpc.call(
            "decision.choose",
            {"request_key": uuid.uuid4().hex, "provider": "perplexity", "model": "sonar"},
        )
    assert missing_key.value.code == INVALID_PARAMS

    with_perplexity = rpc.call(
        "decision.choose",
        {
            "request_key": uuid.uuid4().hex,
            "provider": "perplexity",
            "model": "sonar-pro",
            "key": "pplx-test-secret-key-1234",
        },
    )
    assert with_perplexity["mode"] == "provider"
    assert with_perplexity["active_provider"] == "perplexity"
    assert with_perplexity["active_model"] == "sonar-pro"
    assert with_perplexity["active_label"] == "Perplexity · sonar-pro"
    assert config.decision_model().provider == "perplexity"
    assert config.decision_model().model == "sonar-pro"
    assert provider_keys.value("PERPLEXITY_API_KEY") == "pplx-test-secret-key-1234"

    bringing_page = rpc.call("bringing.read")
    assert bringing_page["decision"]["effective"] == "llm"

    after_remove = rpc.call(
        "decision.remove_key",
        {"request_key": uuid.uuid4().hex, "provider": "perplexity"},
    )
    assert after_remove["mode"] == "none"
    assert provider_keys.value("PERPLEXITY_API_KEY") is None

    with pytest.raises(RpcError) as bad_local:
        rpc.call(
            "decision.choose",
            {
                "request_key": uuid.uuid4().hex,
                "provider": "local",
                "model": "qwen3:4b",
                "base_url": "ftp://invalid",
            },
        )
    assert bad_local.value.code == INVALID_PARAMS

    with_local = rpc.call(
        "decision.choose",
        {
            "request_key": uuid.uuid4().hex,
            "provider": "local",
            "model": "llama3.2:3b",
            "base_url": "http://127.0.0.1:11434/v1",
        },
    )
    assert with_local["mode"] == "provider"
    assert with_local["active_provider"] == "local"
    assert with_local["active_model"] == "llama3.2:3b"
    assert with_local["base_url"] == "http://127.0.0.1:11434/v1"


def test_decider_from_config_dispatches_dedicated_providers_and_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    database = db.connect()
    try:

        def clock() -> datetime:
            return datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

        decision_models.save_choice("off")
        assert llm_decider.decider_from_config(database, clock, None) is None

        provider_keys.save("PERPLEXITY_API_KEY", "pplx-dispatch-key-9999")
        decision_models.save_choice("perplexity", model="sonar")
        chosen = llm_decider.decider_from_config(database, clock, None)
        assert isinstance(chosen, ProviderDecider)
        assert chosen.provider_id == "perplexity"
        assert chosen.model_id == "sonar"

        decision_models.save_choice("local", model="qwen3:4b", base_url="http://127.0.0.1:11434/v1")
        local_decider = llm_decider.decider_from_config(database, clock, None)
        assert isinstance(local_decider, ProviderDecider)
        assert local_decider.provider_id == "local"
        assert local_decider.model_id == "qwen3:4b"
    finally:
        database.close()


def test_provider_decider_wire_formats_for_openai_anthropic_and_gemini() -> None:
    asyncio.run(_run_provider_decider_wire_formats())


async def _run_provider_decider_wire_formats() -> None:
    questions = {
        "ask_or_promise": Noul("Someone asks the user for something."),
        "which_item": Choice("Which open item?", {"none": "None", "item-1": "Acme MSA"}),
    }
    expected_json = json.dumps(
        {
            "answers": {
                "ask_or_promise": {"noul": 0.85},
                "which_item": {"choice": "item-1"},
            }
        }
    )

    seen_requests: list[tuple[str, dict[str, str], dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append((str(request.url), dict(request.headers), body))
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(
                200,
                json={"model": "sonar", "choices": [{"message": {"content": expected_json}}]},
            )
        if request.url.path.endswith("/v1/messages"):
            return httpx.Response(
                200,
                json={
                    "model": "claude-haiku-4-5",
                    "content": [{"type": "text", "text": expected_json}],
                },
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": expected_json}]}}]},
        )

    transport = httpx.MockTransport(handler)

    pplx_spec = decision_models.spec_of("perplexity")
    assert pplx_spec is not None
    pplx_answers = await ProviderDecider(
        pplx_spec,
        ProviderDeciderConfig(model="sonar", api_key="pplx-test-1234"),
        transport=transport,
    ).decide("", "New message from Acme", questions, within=5.0)
    assert pplx_answers.yes["ask_or_promise"] == pytest.approx(0.85)
    assert pplx_answers.picked["which_item"] == "item-1"
    assert pplx_answers.model == "sonar"
    assert seen_requests[0][0] == "https://api.perplexity.ai/chat/completions"
    assert seen_requests[0][1]["authorization"] == "Bearer pplx-test-1234"
    assert "response_format" not in seen_requests[0][2]

    anth_spec = decision_models.spec_of("anthropic")
    assert anth_spec is not None
    anth_answers = await ProviderDecider(
        anth_spec,
        ProviderDeciderConfig(model="claude-haiku-4-5", api_key="sk-ant-test-1234"),
        transport=transport,
    ).decide("", "New message from Acme", questions, within=5.0)
    assert anth_answers.yes["ask_or_promise"] == pytest.approx(0.85)
    assert anth_answers.model == "claude-haiku-4-5"
    assert seen_requests[1][0] == "https://api.anthropic.com/v1/messages"
    assert seen_requests[1][1]["x-api-key"] == "sk-ant-test-1234"

    gem_spec = decision_models.spec_of("gemini")
    assert gem_spec is not None
    gem_answers = await ProviderDecider(
        gem_spec,
        ProviderDeciderConfig(model="gemini-2.5-flash-lite", api_key="AIza-test-1234"),
        transport=transport,
    ).decide("", "New message from Acme", questions, within=5.0)
    assert gem_answers.yes["ask_or_promise"] == pytest.approx(0.85)
    assert gem_answers.model == "gemini-2.5-flash-lite"
    assert seen_requests[2][0].endswith("/models/gemini-2.5-flash-lite:generateContent")
    assert seen_requests[2][1]["x-goog-api-key"] == "AIza-test-1234"
