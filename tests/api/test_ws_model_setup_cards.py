"""Model setup cards in chat: missing image, video or audio models put up an inline setup card,
surface reusable keys for one-click activation, settle when configured from the card or Settings,
and automatically carry the chat on."""

from contextlib import closing

import pytest

from atlas import image_models, provider_keys
from atlas.integrations import image_providers
from atlas.integrations.image_providers import KeyCheck
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

ICON = "Minimal geometric editorial illustration."


def _clear_media_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "XAI_API_KEY",
        "BFL_API_KEY",
        "OPENROUTER_API_KEY",
        "MISTRAL_API_KEY",
        "ANTHROPIC_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


def test_generate_image_without_model_puts_up_card_and_resumes_on_save_key(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_media_keys(monkeypatch)

    async def ok_check(_provider: object, _key: str) -> KeyCheck:
        return KeyCheck(works=True, said="Key works.")

    monkeypatch.setattr(image_providers, "check_key", ok_check)

    fake_openai.reply(
        ToolCall("GenerateImage", {"description": ICON, "made_by": "image_model"}, call_id="img-1")
    )
    fake_openai.reply("I need an image model to make that picture.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Make me an editorial illustration.")

    card_events = [e for e in events if e["type"] == "model_setup.card"]
    assert len(card_events) == 1
    card = card_events[0]["payload"]["card"]
    assert card["capability"] == "image"
    assert card["state"] == "waiting"
    assert card["reusable_provider"] is None
    assert [p["id"] for p in card["providers"]] == [m.provider.id for m in image_models.CHOICES]

    listed = rpc.call("model_setup_card.list", {"session_id": session})["cards"]
    assert [c["id"] for c in listed] == [card["id"]]

    fake_openai.reply("Generated your picture now that OpenAI image is ready.")
    saved = rpc.call(
        "model_setup_card.save_key",
        {"card_id": card["id"], "provider": "openai", "key": "sk-test-image-key-123456"},
    )
    assert saved["refused"] is None
    assert saved["card"]["state"] == "configured"
    assert "OpenAI" in saved["card"]["configured_label"]
    assert image_models.in_use() is not None
    assert provider_keys.value("OPENAI_API_KEY") == "sk-test-image-key-123456"

    resumed_events = rpc.events_until_complete(session_id=session)
    assert any(
        e["type"] == "message.complete" and "Generated your picture" in e["payload"].get("text", "")
        for e in resumed_events
    )


def test_one_click_reuse_activates_existing_provider_key_without_pasting(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_media_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-reusable-test-key")
    # Default image model is unset in config and OPENAI_API_KEY is unset; Gemini key exists.
    monkeypatch.setattr(image_models, "in_use", lambda: None)

    fake_openai.reply(
        ToolCall(
            "GenerateImage", {"description": ICON, "made_by": "image_model"}, call_id="img-reuse"
        )
    )
    fake_openai.reply("Connect an image model to generate pictures.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make a picture")

    [card] = rpc.call("model_setup_card.list", {"session_id": session})["cards"]
    assert card["reusable_provider"] is not None
    assert card["reusable_provider"]["id"] == "gemini"
    assert card["reusable_provider"]["key_from"] == "environment"

    monkeypatch.undo()
    _clear_media_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-reusable-test-key")

    fake_openai.reply("Continuing with Google Gemini images.")
    saved = rpc.call(
        "model_setup_card.save_key",
        {"card_id": card["id"], "provider": "gemini", "key": None},
    )
    assert saved["refused"] is None
    assert saved["card"]["state"] == "configured"
    assert "Google" in saved["card"]["configured_label"]


def test_configuring_image_in_settings_settles_waiting_chat_card(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_media_keys(monkeypatch)

    async def ok_check(_provider: object, _key: str) -> KeyCheck:
        return KeyCheck(works=True, said="Key works.")

    monkeypatch.setattr(image_providers, "check_key", ok_check)

    fake_openai.reply(
        ToolCall(
            "GenerateImage", {"description": ICON, "made_by": "image_model"}, call_id="img-settings"
        )
    )
    fake_openai.reply("Set up an image model in Settings.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Draw a mountain")

    [waiting] = rpc.call("model_setup_card.list", {"session_id": session})["cards"]
    assert waiting["state"] == "waiting"

    fake_openai.reply("Now generating the mountain.")
    res = rpc.call("image.save_key", {"provider": "openai", "key": "sk-settings-key-123456"})
    assert res["works"] is True

    [settled] = rpc.call("model_setup_card.list", {"session_id": session})["cards"]
    assert settled["state"] == "configured"


def test_not_now_settles_model_setup_card_and_resumes_without_model(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_media_keys(monkeypatch)

    fake_openai.reply(
        ToolCall(
            "GenerateImage", {"description": ICON, "made_by": "image_model"}, call_id="img-later"
        )
    )
    fake_openai.reply("You can add an image model below.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make a poster")

    [card] = rpc.call("model_setup_card.list", {"session_id": session})["cards"]
    fake_openai.reply("Understood, skipping the image.")
    settled = rpc.call("model_setup_card.not_now", {"card_id": card["id"]})["card"]
    assert settled["state"] == "not_now"


def test_ask_to_connect_model_video_and_listen_audio_put_up_cards(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_media_keys(monkeypatch)

    video = run_tool(
        fake_openai,
        rpc,
        "AskToConnect",
        {"model": "video", "why": "to watch your walkthrough video"},
    )
    assert video.result.get("model_setup_card")
    [video_card] = rpc.call("model_setup_card.list", {"session_id": video.session_id})["cards"]
    assert video_card["capability"] == "video"
    assert video_card["why"] == "to watch your walkthrough video"

    audio = run_tool(
        fake_openai,
        rpc,
        "ListenToAudio",
        {
            "source": {"path": "/data/home/clip.mp3"},
            "mode": "listen",
            "question": "How is the tone?",
        },
    )
    assert audio.result.get("model_setup_card")
    [audio_card] = rpc.call("model_setup_card.list", {"session_id": audio.session_id})["cards"]
    assert audio_card["capability"] == "audio"


def test_bringing_read_reports_llm_decision_checks(rpc: Rpc) -> None:
    before = rpc.call("bringing.read")["decision"]
    assert before["llm_checks"] == 0

    with closing(connect()) as db:
        for i, model in enumerate(("deepseek-flash", "claude-sonnet", "watched", "jev-latest"), 1):
            obs_id = f"obs-{i}"
            db.execute(
                "INSERT INTO proactive_observations("
                "id, source, connection_id, resource, version, "
                "occurred_at, received_at, context_json"
                ") VALUES (?, 'mail.changed', 'conn-1', ?, 'v1', 100.0, 100.0, '{}')",
                (obs_id, f"res-{i}"),
            )
            db.execute(
                "INSERT INTO ambient_decisions("
                "observation_id, decided_at, woke, scores_json, model"
                ") VALUES (?, ?, 0, '{}', ?)",
                (obs_id, 100.0 + i, model),
            )
        db.commit()

    after = rpc.call("bringing.read")["decision"]
    assert after["llm_checks"] == 2
