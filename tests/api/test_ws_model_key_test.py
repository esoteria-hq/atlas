"""Settings › Language's Test through the engine: a key typed, or the one saved, is asked about with
its provider in one free read and the answer said in a sentence, keeping nothing and never saying
the key back; the user's own model server is asked again at its address with its model."""

import base64
import json
from collections.abc import Iterator

import pytest

from atlas.harness import own_model
from tests.api.rpc import Rpc
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_model_server import FakeModelServer, Served
from tests.fakes.fake_openai import FakeOpenAI

CLAUDE_KEY = "sk-ant-api03-the-users-own-key"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def test_a_typed_key_the_provider_refuses_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, providers: FakeProviders
) -> None:
    tested = rpc.call("model_key.test", {"provider": "openai", "key": "sk-proj-a-revoked-key"})

    assert tested == {
        "works": False,
        "said": "OpenAI refused that key. Check you copied all of it, or make a new one at"
        " https://platform.openai.com/api-keys.",
    }
    assert providers.checks == ["api.openai.com/v1/models"]
    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_typed_key_the_provider_takes_is_said_to_work_and_still_kept_nowhere(
    rpc: Rpc, providers: FakeProviders
) -> None:
    tested = rpc.call("model_key.test", {"provider": "anthropic", "key": CLAUDE_KEY})

    assert tested == {"works": True, "said": "Anthropic took your key."}
    assert CLAUDE_KEY not in json.dumps(tested)
    assert rpc.call("model_key.get", {})["provider"] is None


def test_the_saved_key_is_asked_about_again_and_a_revoked_one_said_plainly(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )
    assert rpc.call("model_key.test", {"provider": "anthropic"})["works"] is True

    providers.keys.clear()

    assert rpc.call("model_key.test", {"provider": "anthropic"}) == {
        "works": False,
        "said": "Anthropic refused that key. Check you copied all of it, or make a new one at"
        " https://platform.claude.com/settings/keys.",
    }


def test_with_no_key_for_that_provider_test_says_to_paste_one(
    rpc: Rpc, providers: FakeProviders
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )

    assert rpc.call("model_key.test", {"provider": "deepseek"}) == {
        "works": False,
        "said": "Paste your DeepSeek key to test it.",
    }
    assert all("deepseek" not in check for check in providers.checks)


def test_a_provider_that_cant_be_asked_is_said_plainly(rpc: Rpc, providers: FakeProviders) -> None:
    providers.unreachable.add("generativelanguage.googleapis.com")

    assert rpc.call("model_key.test", {"provider": "gemini", "key": "AIzaSy-a-gemini-key"}) == {
        "works": False,
        "said": "Atlas couldn't reach Gemini to check the key. Try again in a moment.",
    }


@pytest.fixture
def server() -> Iterator[FakeModelServer]:
    fake = FakeModelServer({"qwen3:4b": Served(window=131_072)}, openai=FakeOpenAI())
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def test_the_saved_model_server_is_asked_again_at_its_address(
    rpc: Rpc, server: FakeModelServer
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "model-server", "model": "qwen3:4b", "address": "http://127.0.0.1:11434"},
    )
    assert rpc.call("model_key.test", {"provider": "model-server"}) == {
        "works": True,
        "said": "Your model server answered with qwen3:4b.",
    }

    server.unreachable = True

    tested = rpc.call("model_key.test", {"provider": "model-server"})
    assert tested["works"] is False
    assert tested["said"].startswith("Atlas couldn't reach a model server at")


def test_with_no_model_server_saved_test_says_to_set_one_up(rpc: Rpc) -> None:
    assert rpc.call("model_key.test", {"provider": "model-server"}) == {
        "works": False,
        "said": "Set up your model server first: its address and a model.",
    }
