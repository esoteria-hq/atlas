"""The check of the user's own model server before it is kept (`harness.model_server.check`)."""

from collections.abc import Iterator

import pytest
from pydantic import SecretStr

from atlas.harness import own_model
from atlas.harness.model_server import (
    GOOD_WINDOW,
    LEAST_WINDOW,
    ServerUnfit,
    ServerUnreached,
    check,
)
from atlas.model_providers import PROVIDERS, SERVER_MODELS, ServerModel, server_address
from tests.fakes.fake_model_server import FakeModelServer, Served

pytestmark = pytest.mark.anyio

NO_KEY = SecretStr("")
QWEN = Served(window=131_072, trained=262_144, capabilities=("completion", "tools", "thinking"))


@pytest.fixture
def server() -> Iterator[FakeModelServer]:
    fake = FakeModelServer(
        {"qwen3:4b": QWEN, "smollm2:135m": Served(8_192, 8_192, ("completion",))}
    )
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


async def test_ollamas_root_address_is_kept_at_v1_where_it_serves_its_models(
    server: FakeModelServer,
) -> None:
    found = await check(server_address("http://127.0.0.1:11434"), "qwen3:4b", NO_KEY)

    assert found == ServerModel("http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False)


async def test_the_v1_address_typed_is_kept_as_it_is(server: FakeModelServer) -> None:
    found = await check(server_address("127.0.0.1:11434/v1/"), "qwen3:4b", NO_KEY)

    assert found.address == "http://127.0.0.1:11434/v1"


async def test_a_server_whose_api_is_at_its_root_is_kept_there_and_says_its_window(
    server: FakeModelServer,
) -> None:
    server.ollama, server.prefix, server.window_in_list = False, "", True

    found = await check(server_address("http://127.0.0.1:11434"), "qwen3:4b", NO_KEY)

    assert found == ServerModel("http://127.0.0.1:11434", window=131_072, acts=True, sees=True)


async def test_a_model_that_sees_says_so(server: FakeModelServer) -> None:
    server.models["gemma3:4b"] = Served(capabilities=("completion", "tools", "vision"))

    found = await check(server_address("http://127.0.0.1:11434"), "gemma3:4b", NO_KEY)

    assert found.sees is True


async def test_a_model_named_without_its_tag_is_found_as_ollamas_latest(
    server: FakeModelServer,
) -> None:
    server.models["llama3.2:latest"] = QWEN

    found = await check(server_address("http://127.0.0.1:11434"), "llama3.2", NO_KEY)

    assert found.acts is True


async def test_nothing_listening_at_the_address_is_said_plainly(server: FakeModelServer) -> None:
    server.unreachable = True

    with pytest.raises(
        ServerUnreached, match="Atlas couldn't reach a model server at http://127.0.0.1:11434"
    ):
        await check(server_address("127.0.0.1:11434"), "qwen3:4b", NO_KEY)


async def test_a_server_on_another_computer_out_of_reach_says_how_ollama_listens_there(
    server: FakeModelServer,
) -> None:
    with pytest.raises(ServerUnreached, match="OLLAMA_HOST=0.0.0.0"):
        await check(server_address("http://192.168.1.20:11434"), "qwen3:4b", NO_KEY)


async def test_a_model_the_server_doesnt_have_is_said_with_the_ones_it_has(
    server: FakeModelServer,
) -> None:
    with pytest.raises(
        ServerUnfit, match=r"has no model named qwen3:14b\. It has qwen3:4b and smollm2:135m\."
    ):
        await check(server_address("http://127.0.0.1:11434"), "qwen3:14b", NO_KEY)
    assert server.calls == []


async def test_a_server_that_asks_for_a_key_says_so_and_takes_the_right_one(
    server: FakeModelServer,
) -> None:
    server.key = "vllm-token-for-the-gpu-box"

    with pytest.raises(ServerUnfit, match="asks for a key"):
        await check(server_address("http://127.0.0.1:11434"), "qwen3:4b", NO_KEY)
    found = await check(
        server_address("http://127.0.0.1:11434"),
        "qwen3:4b",
        SecretStr("vllm-token-for-the-gpu-box"),
    )

    assert found.acts is True
    headers, _ = server.calls[-1]
    assert headers["authorization"] == "Bearer vllm-token-for-the-gpu-box"


async def test_a_model_that_cant_call_tools_is_kept_as_one_that_only_chats(
    server: FakeModelServer,
) -> None:
    server.models["llama-chat:1b"] = Served(capabilities=("completion",))

    found = await check(server_address("http://127.0.0.1:11434"), "llama-chat:1b", NO_KEY)

    assert found.acts is False
    _, last = server.calls[-1]
    assert "tools" not in last


async def test_ollama_running_the_model_in_too_small_a_window_says_how_to_raise_it(
    server: FakeModelServer,
) -> None:
    server.models["qwen3:4b"] = Served(window=4_096, trained=262_144)

    with pytest.raises(ServerUnfit) as refused:
        await check(server_address("http://127.0.0.1:11434"), "qwen3:4b", NO_KEY)

    said = str(refused.value)
    assert "room for 4,096 tokens" in said and f"at least {LEAST_WINDOW:,}" in said
    assert "OLLAMA_CONTEXT_LENGTH=131072" in said
    # Ollama's flash attention keeps the window's cache at 8 bits, about half the memory.
    assert "OLLAMA_FLASH_ATTENTION=1" in said and "OLLAMA_KV_CACHE_TYPE=q8_0" in said


async def test_a_model_whose_own_window_is_too_small_says_to_choose_another(
    server: FakeModelServer,
) -> None:
    server.models["smollm2:135m"] = Served(
        window=131_072, trained=8_192, capabilities=("completion", "tools")
    )

    with pytest.raises(
        ServerUnfit, match=r"smollm2:135m holds at most 8,192 tokens.*Choose a model"
    ):
        await check(server_address("http://127.0.0.1:11434"), "smollm2:135m", NO_KEY)


@pytest.mark.parametrize("model", PROVIDERS["model-server"].models)
async def test_every_model_settings_offers_passes_the_check_in_the_window_it_says_to_set(
    server: FakeModelServer, model: str
) -> None:
    server.models[model] = Served(window=GOOD_WINDOW, trained=SERVER_MODELS[model])

    found = await check(server_address("http://127.0.0.1:11434"), model, NO_KEY)

    assert found.acts and found.window is not None and found.window >= LEAST_WINDOW


async def test_a_server_without_the_responses_api_says_which_versions_have_it(
    server: FakeModelServer,
) -> None:
    server.responses = False

    with pytest.raises(ServerUnfit, match="Ollama 0.13.3 or later"):
        await check(server_address("http://127.0.0.1:11434"), "qwen3:4b", NO_KEY)


async def test_something_that_isnt_a_model_server_is_said_plainly(
    server: FakeModelServer,
) -> None:
    server.lists_models = False

    with pytest.raises(ServerUnfit, match="doesn't list models as a model server does"):
        await check(server_address("http://127.0.0.1:11434"), "qwen3:4b", NO_KEY)


async def test_auth_proxied_ollama_sends_bearer_header_to_capability_probes() -> None:
    import httpx2

    class _AuthProxiedOllama(FakeModelServer):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.headers.get("authorization") != "Bearer proxy-secret":
                return httpx2.Response(401, json={"error": {"message": "unauthorized"}})
            return await super().handle_async_request(request)

    proxied = _AuthProxiedOllama(
        models={
            "qwen3:4b": Served(capabilities=("completion", "tools")),
            "gemma3:4b": Served(capabilities=("completion", "tools", "vision")),
        },
        key="proxy-secret",
    )
    own_model.use_http(proxied)
    try:
        text_only = await check(
            server_address("http://127.0.0.1:11434"), "qwen3:4b", SecretStr("proxy-secret")
        )
        vision = await check(
            server_address("http://127.0.0.1:11434"), "gemma3:4b", SecretStr("proxy-secret")
        )
    finally:
        own_model.use_http(None)

    assert text_only.sees is False
    assert vision.sees is True
