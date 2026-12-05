"""Settings › Model's own model server through the engine: the address is checked as typed, the
server is checked before anything is kept (the model listed, a tool call answered, a window big
enough), what fails is said plainly and kept nowhere, what Atlas can't do on the model is said
beside it, and the chat then answers on it. Only an Atlas the user runs themselves offers it, takes
it or calls it: on Esoteria's server an address would reach Esoteria's own network."""

import base64
import json
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas import config_profile
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness import own_model
from atlas.model_providers import ServerModel
from atlas.store import model_keys
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.fake_model_server import FakeModelServer, Served
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def server() -> Iterator[FakeModelServer]:
    fake = FakeModelServer({"qwen3:4b": Served(window=131_072)}, openai=FakeOpenAI())
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _save(rpc: Rpc, address: str = "http://127.0.0.1:11434", model: str = "qwen3:4b") -> Json:
    return rpc.call(
        "model_key.save", {"provider": "model-server", "model": model, "address": address}
    )


def test_settings_offers_the_users_own_model_server_with_no_key_needed(rpc: Rpc) -> None:
    offered = {each["name"]: each for each in rpc.call("model_key.get", {})["providers"]}

    assert offered["model-server"]["shown"] == "Your model server"
    assert offered["model-server"]["keys_page"] is None
    assert "qwen3:4b" in offered["model-server"]["models"]


def test_a_server_that_works_is_kept_with_its_address_and_no_key(
    rpc: Rpc, server: FakeModelServer
) -> None:
    saved = _save(rpc)

    assert saved["use"] == "own-key" and saved["provider"] == "model-server"
    assert saved["model"] == "qwen3:4b"
    assert saved["address"] == "http://127.0.0.1:11434/v1"
    assert saved["notes"] == [
        "qwen3:4b can't take pictures, so Atlas can't look at web pages or pictures you send it."
    ]


def test_a_server_on_another_computer_over_plain_http_is_kept_with_a_warning(
    rpc: Rpc, server: FakeModelServer
) -> None:
    server.host = "192.168.1.20:11434"

    saved = _save(rpc, "192.168.1.20:11434")

    assert saved["address"] == "http://192.168.1.20:11434/v1"
    assert any("unencrypted" in str(note) and "trust" in str(note) for note in saved["notes"])


def test_a_model_that_cant_call_tools_is_kept_with_what_atlas_cant_do_on_it(
    rpc: Rpc, server: FakeModelServer
) -> None:
    server.models["gemma3:1b"] = Served(capabilities=("completion", "vision"))

    saved = _save(rpc, model="gemma3:1b")

    assert saved["notes"] == [
        "gemma3:1b can't call tools, so Atlas can chat with it but not act: it can't search,"
        " read your email or browse. Choose a model that calls tools to let Atlas work."
    ]


def test_changing_only_the_model_keeps_the_servers_key_at_the_same_address(
    rpc: Rpc, server: FakeModelServer
) -> None:
    server.key = "vllm-token"
    server.models["qwen3:8b"] = Served(window=131_072)
    rpc.call(
        "model_key.save",
        {
            "provider": "model-server",
            "model": "qwen3:4b",
            "address": "http://127.0.0.1:11434",
            "key": "vllm-token",
        },
    )

    saved = rpc.call(
        "model_key.save",
        {
            "provider": "model-server",
            "model": "qwen3:8b",
            "address": "http://127.0.0.1:11434",
            "key": None,
        },
    )

    assert (saved["use"], saved["model"]) == ("own-key", "qwen3:8b")


def test_a_servers_key_never_goes_to_another_address_unasked(
    rpc: Rpc, server: FakeModelServer
) -> None:
    server.key = "vllm-token"
    rpc.call(
        "model_key.save",
        {
            "provider": "model-server",
            "model": "qwen3:4b",
            "address": "http://127.0.0.1:11434",
            "key": "vllm-token",
        },
    )
    server.host = "192.168.1.20:11434"

    with pytest.raises(RpcError, match="Type the key again for this address"):
        rpc.call(
            "model_key.save",
            {
                "provider": "model-server",
                "model": "qwen3:4b",
                "address": "192.168.1.20:11434",
                "key": None,
            },
        )

    assert rpc.call("model_key.get", {})["address"] == "http://127.0.0.1:11434/v1"


def test_nothing_listening_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, server: FakeModelServer
) -> None:
    server.unreachable = True

    with pytest.raises(RpcError, match="Atlas couldn't reach a model server at"):
        _save(rpc)

    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_model_the_server_doesnt_have_is_said_plainly_and_kept_nowhere(
    rpc: Rpc, server: FakeModelServer
) -> None:
    with pytest.raises(RpcError, match="has no model named qwen3:14b. It has qwen3:4b"):
        _save(rpc, model="qwen3:14b")

    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_window_too_small_for_atlas_is_refused_with_how_to_raise_it(
    rpc: Rpc, server: FakeModelServer
) -> None:
    server.models["qwen3:4b"] = Served(window=4_096)

    with pytest.raises(RpcError, match="OLLAMA_CONTEXT_LENGTH=131072"):
        _save(rpc)

    assert rpc.call("model_key.get", {})["provider"] is None
    assert server.calls, "the model was asked once, which loaded it at the window it runs"


def test_an_address_holding_a_query_is_refused_before_anything_is_asked(
    rpc: Rpc, server: FakeModelServer
) -> None:
    with pytest.raises(RpcError, match="Leave anything after"):
        _save(rpc, "http://127.0.0.1:11434/v1?token=secret")

    assert server.asked == []


def test_a_provider_takes_no_address(rpc: Rpc) -> None:
    with pytest.raises(RpcError, match="takes no address"):
        rpc.call(
            "model_key.save",
            {
                "provider": "anthropic",
                "model": "claude-sonnet-5-5",
                "key": "sk-ant-api03-the-users-own-key",
                "address": "http://127.0.0.1:11434",
            },
        )


def test_the_chat_answers_on_the_users_own_model_server(
    rpc: Rpc, fake_openai: FakeOpenAI, server: FakeModelServer
) -> None:
    _save(rpc)
    assert server.openai is not None
    server.openai.reply("Acme renews first, from your own model.")

    events = rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    assert "Acme renews first, from your own model." in json.dumps(events)
    assert any(body.get("stream") and body["model"] == "qwen3:4b" for _, body in server.calls)
    assert fake_openai.requests == []


def test_the_chat_on_a_model_server_sends_neither_the_skill_list_nor_the_tools_it_leaves_out(
    rpc: Rpc, server: FakeModelServer
) -> None:
    _save(rpc)
    assert server.openai is not None
    server.openai.reply("Acme renews first.")

    rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    sent = next(body for _, body in server.calls if body.get("stream"))
    words = json.dumps(sent)
    assert "Skills changed since this chat began" not in words
    assert "about-atlas" not in words
    assert {tool["name"] for tool in sent["tools"]} >= {"SendToUser", "GetDynamicTools"}
    assert "UpdateRoutine" not in {tool["name"] for tool in sent["tools"]}
    assert len(words) < 40_000, f"the chat's first request is {len(words):,} characters"


SKILLS_CHANGED = "Skills changed since this chat began"
_OPEN_TO_DO = {
    "merge": False,
    "todos": [{"id": "acme", "content": "Check Acme", "status": "pending"}],
}


def _turn_with_a_switch(
    first: FakeOpenAI, then: FakeOpenAI, switch: Callable[[], None], *, slim: bool
) -> None:
    """A chat turn on `first` during which `switch` runs, as the user saving or removing a model
    server in Settings while the chat works; its later calls go out on `first` or `then`. It
    answers with its to-do list open, so the To-do reminder writes the Task note again."""

    def to_do(_: Json) -> Json:
        switch()
        if slim:
            return {"namespace": "atlas", "toolName": "TodoWrite", "arguments": _OPEN_TO_DO}
        return _OPEN_TO_DO

    first.reply(ToolCall("CallDynamicTool" if slim else "TodoWrite", to_do))
    for fake in (first, then):
        fake.reply("Acme renews first.")
        fake.reply(ToolCall("SendToUser", {"content": "Acme renews first.", "end_turn": True}))


def _calls(fake: FakeOpenAI) -> list[str]:
    return [json.dumps(body) for body in fake.requests if body.get("stream")]


def test_a_slim_chat_isnt_sent_the_skill_list_after_the_model_server_is_removed_mid_turn(
    rpc: Rpc, fake_openai: FakeOpenAI, server: FakeModelServer
) -> None:
    _save(rpc)
    assert server.openai is not None

    def remove() -> None:
        with closing(connect()) as database:
            model_keys.remove(database)

    _turn_with_a_switch(server.openai, fake_openai, remove, slim=True)
    rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    calls = _calls(server.openai) + _calls(fake_openai)
    assert any("Your to-do list still has open items" in words for words in calls[1:])
    assert all(SKILLS_CHANGED not in words and "about-atlas" not in words for words in calls)


def test_a_full_chat_is_told_of_a_new_skill_after_a_model_server_is_saved_mid_turn(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI, server: FakeModelServer
) -> None:
    assert server.openai is not None

    def add_a_skill_and_save() -> None:
        root = isolated_home / "skills" / "renewal-brief"
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text(
            "---\nname: renewal-brief\ndescription: Brief a renewal call\n---\nBrief it."
        )
        with closing(connect()) as database:
            model_keys.save(
                database,
                "model-server",
                "qwen3:4b",
                SecretStr(""),
                now=0,
                server=ServerModel("http://127.0.0.1:11434/v1", 131_072, acts=True, sees=False),
            )

    _turn_with_a_switch(fake_openai, server.openai, add_a_skill_and_save, slim=False)
    rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    calls = _calls(fake_openai) + _calls(server.openai)
    assert any(SKILLS_CHANGED in words and "renewal-brief" in words for words in calls)


@pytest.fixture
def hosted(monkeypatch: pytest.MonkeyPatch) -> None:
    """A profile the gateway serves on Esoteria's server, as `atlas serve --profile` names it."""
    monkeypatch.setattr(config_profile, "_served_as", "dana")


@pytest.mark.usefixtures("hosted")
def test_a_hosted_atlas_neither_offers_nor_takes_a_model_server(
    rpc: Rpc, server: FakeModelServer
) -> None:
    offered = [each["name"] for each in rpc.call("model_key.get", {})["providers"]]

    with pytest.raises(RpcError, match="Your own model works on Atlas you run yourself") as refused:
        _save(rpc, "http://169.254.169.254")

    assert "model-server" not in offered and "openai" in offered
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert server.asked == [] and server.calls == []
    assert rpc.call("model_key.get", {})["provider"] is None


def test_a_model_server_saved_before_is_never_called_once_atlas_is_hosted(
    rpc: Rpc, fake_openai: FakeOpenAI, server: FakeModelServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    _save(rpc)
    asked = len(server.calls)
    monkeypatch.setattr(config_profile, "_served_as", "dana")
    fake_openai.reply("Acme renews first.")

    rpc.submit(rpc.call("session.create")["session_id"], "Who renews first?")

    assert len(server.calls) == asked
    assert rpc.call("model_key.get", {})["provider"] is None
