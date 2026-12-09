"""Settings › Image through the engine: every provider listed with its model and whether its key is
there, a key kept only once the provider takes it and never sent back, a key tested typed or saved
without keeping anything, a choice that needs its key, and removing the key of the one in use
leaving pictures to whoever else is set up, else to nobody."""

import pytest

from atlas import config, provider_keys
from atlas.image_models import ImageProvider
from atlas.integrations import image_providers
from atlas.integrations.image_providers import KeyCheck
from tests.api.rpc import Json, Rpc, RpcError

KEY = "xai-the-users-own-key"


@pytest.fixture
def xai(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each provider as check_key answers: the user's key works, any other is refused."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    tried: list[str] = []

    async def check(provider: ImageProvider, key: str) -> KeyCheck:
        tried.append(key)
        if key == KEY:
            return KeyCheck(True, f"Your {provider.name} key works.")
        return KeyCheck(False, f"{provider.name} refused this key. Check you copied all of it.")

    monkeypatch.setattr(image_providers, "check_key", check)
    return tried


def _provider(view: Json, provider_id: str) -> Json:
    return next(m["provider"] for m in view["models"] if m["provider"]["id"] == provider_id)


def test_settings_lists_each_provider_with_its_model_and_nobody_set_up(
    rpc: Rpc, xai: list[str]
) -> None:
    view = rpc.call("image.get", {})

    assert view["chosen"] is None
    assert [(m["provider"]["name"], m["name"]) for m in view["models"]] == [
        ("OpenAI", "GPT Image 2"),
        ("Google Gemini", "Nano Banana 2.1"),
        ("xAI", "Grok Imagine 2.0"),
        ("Black Forest Labs", "FLUX 3.1"),
        ("OpenRouter", "Nano Banana 2.1"),
    ]
    assert all(m["provider"]["key_from"] is None for m in view["models"])
    assert _provider(view, "bfl")["keys_at"] == "https://dashboard.bfl.ai"


def test_a_key_is_kept_only_once_it_works_and_never_comes_back(rpc: Rpc, xai: list[str]) -> None:
    refused = rpc.call("image.save_key", {"provider": "xai", "key": "xai-a-typo-in-it"})

    assert refused["works"] is False
    assert refused["said"] == "xAI refused this key. Check you copied all of it."
    assert provider_keys.where("XAI_API_KEY") is None

    saved = rpc.call("image.save_key", {"provider": "xai", "key": f"  {KEY}\n"})

    assert (saved["works"], saved["said"]) == (True, "Your xAI key works.")
    assert xai == ["xai-a-typo-in-it", KEY]
    assert provider_keys.value("XAI_API_KEY") == KEY
    assert _provider(saved["image"], "xai")["key_from"] == "key_file"
    assert KEY not in str(saved)


def test_the_first_key_that_works_makes_the_pictures(rpc: Rpc, xai: list[str]) -> None:
    saved = rpc.call("image.save_key", {"provider": "xai", "key": KEY})

    assert saved["image"]["chosen"] == "xai-grok-imagine-image-2.0"
    assert config.setting("image_model") == "xai-grok-imagine-image-2.0"


def test_a_key_saved_beside_the_one_in_use_leaves_the_choice_alone(
    rpc: Rpc, xai: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-the-engines-own")

    saved = rpc.call("image.save_key", {"provider": "xai", "key": KEY})

    assert saved["image"]["chosen"] == "openai-gpt-image-2"


def test_a_choice_needs_its_providers_key(rpc: Rpc, xai: list[str]) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("image.choose", {"model": "bfl-flux-3.1-image"})

    assert (
        refused.value.message
        == "Add your Black Forest Labs key before Atlas makes pictures with it."
    )
    with pytest.raises(RpcError):
        rpc.call("image.choose", {"model": "no-such-model"})


def test_a_choice_with_its_key_makes_the_pictures_from_then_on(
    rpc: Rpc, xai: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-the-engines-own")
    monkeypatch.setenv("BFL_API_KEY", "bfl-the-engines-own")

    chosen = rpc.call("image.choose", {"model": "bfl-flux-3.1-image"})

    assert chosen["chosen"] == "bfl-flux-3.1-image"
    assert _provider(chosen, "bfl")["key_from"] == "environment"
    assert rpc.call("image.get", {})["chosen"] == "bfl-flux-3.1-image"


def test_a_key_typed_or_saved_is_tested_and_nothing_is_kept(rpc: Rpc, xai: list[str]) -> None:
    nothing = rpc.call("image.test_key", {"provider": "xai"})
    typed = rpc.call("image.test_key", {"provider": "xai", "key": KEY})

    assert nothing == {"works": False, "said": "Paste your xAI key to test it."}
    assert typed == {"works": True, "said": "Your xAI key works."}
    assert provider_keys.where("XAI_API_KEY") is None

    rpc.call("image.save_key", {"provider": "xai", "key": KEY})
    saved = rpc.call("image.test_key", {"provider": "xai"})

    assert saved == {"works": True, "said": "Your xAI key works."}
    assert xai == [KEY, KEY, KEY]


def test_removing_the_key_in_use_leaves_pictures_to_whoever_else_is_set_up(
    rpc: Rpc, xai: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    rpc.call("image.save_key", {"provider": "xai", "key": KEY})

    alone = rpc.call("image.remove_key", {"provider": "xai"})

    assert alone["chosen"] is None
    assert provider_keys.where("XAI_API_KEY") is None

    rpc.call("image.save_key", {"provider": "xai", "key": KEY})
    monkeypatch.setenv("OPENAI_API_KEY", "sk-the-engines-own")

    beside = rpc.call("image.remove_key", {"provider": "xai"})

    assert beside["chosen"] == "openai-gpt-image-2"


def test_image_provider_accepts_custom_model_and_model_switch_with_saved_key(
    rpc: Rpc, xai: list[str]
) -> None:
    saved = rpc.call("image.save_key", {"provider": "xai", "key": KEY, "model": "grok-2-image"})
    assert saved["works"] is True
    assert saved["image"]["chosen"] == "xai:grok-2-image"
    xai_view = next(m for m in saved["image"]["models"] if m["provider"]["id"] == "xai")
    assert xai_view["model"] == "grok-2-image"
    assert "grok-imagine-image-2.0" in xai_view["models"]

    switched = rpc.call("image.save_key", {"provider": "xai", "model": "grok-3-image"})
    assert switched["works"] is True
    assert switched["image"]["chosen"] == "xai:grok-3-image"
