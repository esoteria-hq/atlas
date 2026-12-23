"""Compose's picture over /ws: the model sees the front window with that press, and again with it on
the session's later presses while the engine runs (`sent_pictures`); never stored."""

import base64
import io
import json
from collections import OrderedDict
from contextlib import closing
from typing import Any

import pytest
from PIL import Image

from atlas.compose.blocklist import is_blocked
from atlas.harness import sent_pictures
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, conversation


def _window(kind: str, size: tuple[int, int] = (140, 90)) -> str:
    saved = io.BytesIO()
    Image.new("RGB", size, (250, 250, 250)).save(saved, kind)
    return base64.b64encode(saved.getvalue()).decode()


JPEG = _window("JPEG")
PICTURE = {"media_type": "image/jpeg", "data": JPEG}
GMAIL = {
    "app": "Google Chrome",
    "title": "Re: Pricing for Q4 - Gmail",
    "url": "https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ",
}


@pytest.mark.parametrize(
    "host", ["accounts.google.com.", "child.accounts.google.com.", "vault.bitwarden.com."]
)
def test_never_look_hosts_keep_their_boundary_with_a_terminal_dns_dot(host: str) -> None:
    assert is_blocked("Safari", f"https://{host}/signin")
    assert not is_blocked("Safari", "https://notaccounts.google.com./signin")


def _press(rpc: Rpc, instruction: str, screen: Json) -> None:
    rpc.call("compose.submit", {"instruction": instruction, "screen": screen})
    rpc.events_until_complete()


def _sent_pictures(request: Json) -> list[str]:
    return [
        part["image_url"]
        for item in conversation(request)
        if isinstance(item.get("content"), list)
        for part in item["content"]
        if part["type"] == "input_image"
    ]


def _last_words(request: Json) -> str:
    content = conversation(request)[-1]["content"]
    return content if isinstance(content, str) else content[0]["text"]


@pytest.mark.parametrize("unseen", ["private", "never_look"])
def test_a_refused_window_drops_every_context_field_before_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, unseen: str
) -> None:
    fake_openai.reply("Atlas didn't look at this window.")
    _press(
        rpc,
        "what's here?",
        {
            "app": "Safari",
            "unseen": unseen,
            "title": "V12_SECRET_TITLE",
            "url": "https://example.com/V12_SECRET_PATH",
            "selection": "V12_SECRET_SELECTION",
            "image": {"media_type": "image/jpeg", "data": "V12_SECRET_INVALID_BASE64"},
        },
    )
    assert "V12_SECRET" not in json.dumps(fake_openai.requests)
    with closing(connect()) as database:
        assert "V12_SECRET" not in "\n".join(database.iterdump())
    assert _sent_pictures(fake_openai.requests[0]) == []
    assert ("private browser window" if unseen == "private" else "sign-in pages") in _last_words(
        fake_openai.requests[0]
    )


def test_a_browser_refusal_does_not_establish_that_private_mode_is_enabled(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Atlas didn't look at this window.")

    _press(
        rpc,
        "Can you see the contents of this current window?",
        {"app": "Firefox", "unseen": "private"},
    )

    words = _last_words(fake_openai.requests[0])
    assert "does not establish whether private mode is enabled" in words
    assert "do not claim this window is private" in words
    assert "say Atlas didn't look at this window" in words
    assert _sent_pictures(fake_openai.requests[0]) == []


@pytest.mark.parametrize(
    "app,url",
    [
        ("Passwords", "https://example.com/V12_SECRET_PATH"),
        ("Authy", "https://example.com/V12_SECRET_PATH"),
        ("Safari", "https://accounts.google.com/V12_SECRET_PATH"),
        ("Safari", "https://accounts%2egoogle.com/V12_SECRET_PATH"),
        ("Safari", "https://accounts。google.com/V12_SECRET_PATH"),
        ("Safari", "https://accounts.google.com\\@example.com/V12_SECRET_PATH"),
        ("Safari", "https://_login.accounts。google.com/V12_SECRET_PATH"),
    ],
)
def test_the_engine_independently_removes_sign_in_context(
    fake_openai: FakeOpenAI, rpc: Rpc, app: str, url: str
) -> None:
    fake_openai.reply("Atlas doesn't look at sign-in pages.")
    _press(
        rpc,
        "what's here?",
        {
            "app": app,
            "url": url,
            "title": "V12_SECRET_TITLE",
            "selection": "V12_SECRET_SELECTION",
            "image": PICTURE,
        },
    )
    assert "V12_SECRET" not in json.dumps(fake_openai.requests)
    with closing(connect()) as database:
        assert "V12_SECRET" not in "\n".join(database.iterdump())
    assert _sent_pictures(fake_openai.requests[0]) == []


def test_the_press_sends_its_picture_after_its_words_and_says_it_is_attached(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Priya asks to move the call to Thursday.")

    _press(rpc, "what is she asking for?", {**GMAIL, "image": PICTURE})

    words, picture = conversation(fake_openai.requests[0])[-1]["content"]
    assert picture == {
        "type": "input_image",
        "image_url": f"data:image/jpeg;base64,{JPEG}",
        "detail": "auto",
    }
    assert words["type"] == "input_text"
    assert "(when the user pressed Compose; a picture of it is attached)" in words["text"]


def test_a_follow_up_resends_the_first_press_as_it_was_sent_with_its_picture(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Thursday works for me.")
    fake_openai.reply("Thursday works for me, thanks!")
    later = _window("PNG")
    _press(rpc, "reply saying Thursday works", {**GMAIL, "image": PICTURE})

    _press(rpc, "make it warmer", {**GMAIL, "image": {"media_type": "image/png", "data": later}})

    first, follow_up = fake_openai.requests
    assert follow_up["input"][: len(first["input"])] == first["input"]
    assert _sent_pictures(follow_up) == [
        f"data:image/jpeg;base64,{JPEG}",
        f"data:image/png;base64,{later}",
    ]


@pytest.mark.parametrize(
    "screen",
    [
        {"app": "1Password 8", "title": "Vault"},
        {"app": "Keychain Access"},
        {"app": "Google Chrome", "url": "https://my.1password.com/vaults"},
        {"app": "Safari", "url": "https://vault.bitwarden.com/#/vault"},
        {"title": "A window of no known app"},
    ],
)
def test_no_picture_reaches_the_model_from_a_password_manager_or_an_unknown_app(
    fake_openai: FakeOpenAI, rpc: Rpc, screen: Json
) -> None:
    fake_openai.reply("I can't see that window.")

    _press(rpc, "what's on screen?", {**screen, "image": PICTURE})

    assert _sent_pictures(fake_openai.requests[0]) == []
    expected = "no picture was taken" if screen.get("app") else "no picture of it could be taken"
    assert expected in _last_words(fake_openai.requests[0])


@pytest.mark.parametrize(
    "url",
    [
        "https://not1password.com/review",
        "https://notaccounts%2egoogle.com/review",
        "https://accounts.google.com.example.com/review",
        "https://lastpaß.com/review",
        "https://example.com/?next=https://accounts.google.com",
    ],
)
def test_a_lookalike_host_keeps_its_picture(fake_openai: FakeOpenAI, rpc: Rpc, url: str) -> None:
    fake_openai.reply("It's a blog post about password managers.")

    _press(
        rpc,
        "what's this?",
        {"app": "Safari", "url": url, "image": PICTURE},
    )

    assert len(_sent_pictures(fake_openai.requests[0])) == 1


@pytest.mark.parametrize(
    "data",
    [
        "not base64 at all!",
        "A" * (6 * 1024 * 1024),
        base64.b64encode(b"\xff\xd8\xff\xe0 not a picture inside").decode(),
    ],
)
def test_a_picture_too_large_or_unreadable_is_dropped_and_the_run_goes_on(
    fake_openai: FakeOpenAI, rpc: Rpc, data: str
) -> None:
    fake_openai.reply("Thursday works for me.")

    _press(rpc, "reply yes", {**GMAIL, "image": {"media_type": "image/jpeg", "data": data}})

    assert _sent_pictures(fake_openai.requests[0]) == []
    assert "The user said: reply yes" in _last_words(fake_openai.requests[0])


def test_highlighted_text_from_a_password_manager_never_reaches_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("I can't help with that window.")

    _press(rpc, "what is this?", {"app": "1Password 8", "selection": "hunter2-correct-horse"})

    assert "hunter2-correct-horse" not in _last_words(fake_openai.requests[0])


def test_the_next_press_resends_the_picture_message_with_its_picture_and_nothing_else_changes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Thursday works for me.")
    fake_openai.reply("Thursday works for me, thanks!")
    _press(rpc, "reply saying Thursday works", {**GMAIL, "image": PICTURE})

    _press(rpc, "make it warmer", GMAIL)

    before, after = (conversation(request) for request in fake_openai.requests[:2])
    words, _picture = before[-1]["content"]
    assert after[: len(before)] == before
    assert "a picture of it is attached" in words["text"]


def test_a_restarted_engine_resends_the_picture_message_as_its_words_alone(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_openai.reply("Thursday works for me.")
    fake_openai.reply("Thursday works for me, thanks!")
    _press(rpc, "reply saying Thursday works", {**GMAIL, "image": PICTURE})
    monkeypatch.setattr(sent_pictures, "_kept", OrderedDict[str, Any]())

    _press(rpc, "make it warmer", GMAIL)

    before, after = (conversation(request) for request in fake_openai.requests[:2])
    words, _picture = before[-1]["content"]
    assert after[: len(before) - 1] == before[:-1]
    assert after[len(before) - 1] == {"type": "message", "role": "user", "content": words["text"]}


def test_a_picture_larger_than_the_model_takes_reaches_it_shrunk(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Priya asks to move the call to Thursday.")
    retina = {"media_type": "image/png", "data": _window("PNG", (2880, 1800))}

    _press(rpc, "what is she asking for?", {**GMAIL, "image": retina})

    (sent,) = _sent_pictures(fake_openai.requests[0])
    header, data = sent.split(",", 1)
    shown = Image.open(io.BytesIO(base64.b64decode(data)))
    assert (header, shown.size) == ("data:image/jpeg;base64", (2048, 1280))


@pytest.mark.parametrize(
    "provider,model,key",
    [
        ("anthropic", "claude-sonnet-5-5", "sk-ant-good-key"),
        ("openrouter", "anthropic/claude-sonnet-5.5", "sk-or-good-key"),
    ],
)
def test_compose_point_screenshot_reaches_messages_providers_and_is_scrubbed_from_traces(
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    model: str,
    key: str,
) -> None:
    from pydantic import SecretStr

    from atlas import trace_view
    from atlas.harness import own_model
    from atlas.store import model_keys, runs, traces
    from tests.fakes.fake_model_providers import FakeProviders

    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    fake = FakeProviders(keys={key})
    fake.reply("Total is $420.")
    own_model.use_http(fake)
    try:
        with closing(connect()) as database:
            model_keys.save(database, provider, model, SecretStr(key), now=1_800_000_000.0)
        _press(
            rpc,
            "what is the total?",
            {"app": "Orca", "title": "Orca · 420 × 260", "image": PICTURE},
        )
    finally:
        own_model.use_http(None)

    assert len(fake.requests) == 1
    _, body = fake.requests[0]
    blocks: list[Json] = body["messages"][-1]["content"]
    image_blocks = [b for b in blocks if b.get("type") == "image"]
    assert image_blocks == [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": JPEG}}
    ]
    with closing(connect()) as database:
        dump = "\n".join(database.iterdump())
        assert JPEG not in dump
        [run] = runs.recent(database, limit=5)
        [call] = traces.calls(database, run.id)
        rendered = trace_view.shown(database, run)
    assert "[picture image/jpeg," in rendered
    assert call.id


def test_compose_point_screenshot_reaches_gemini_api_and_is_scrubbed_from_traces(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import SecretStr

    from atlas import trace_view
    from atlas.harness import own_model
    from atlas.store import model_keys, runs
    from tests.fakes.fake_model_providers import FakeProviders

    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    key = "AIzaSy-test-gemini-key"
    fake = FakeProviders(keys={key})
    fake.reply("Total is $420.")
    own_model.use_http(fake)
    try:
        with closing(connect()) as database:
            model_keys.save(database, "gemini", "gemini-2.0-flash", SecretStr(key), now=1_800_000.0)
        _press(
            rpc,
            "what is the total?",
            {"app": "Orca", "title": "Orca · 420 × 260", "image": PICTURE},
        )
    finally:
        own_model.use_http(None)

    assert len(fake.requests) == 1
    _, body = fake.requests[0]
    parts: list[Json] = body["contents"][-1]["parts"]
    inline_parts = [p for p in parts if "inlineData" in p]
    assert inline_parts == [{"inlineData": {"mimeType": "image/jpeg", "data": JPEG}}]
    with closing(connect()) as database:
        dump = "\n".join(database.iterdump())
        assert JPEG not in dump
        [run] = runs.recent(database, limit=5)
        rendered = trace_view.shown(database, run)
    assert "[image/jpeg," in rendered


def test_compose_point_screenshot_works_on_local_model_server_vision_and_text_only_fallback(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import AsyncGenerator

    from pydantic import SecretStr

    from atlas.harness import image_fallback, own_model
    from atlas.harness.openai_transport import ModelReply, ModelRequest, StreamPart, TextDelta
    from atlas.model_providers import ServerModel
    from atlas.store import model_keys
    from tests.fakes.fake_model_server import FakeModelServer

    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    image_fallback.clear_cache()

    local_openai = FakeOpenAI()
    local_openai.reply("Vision server saw $420.")
    local_openai.reply("Fallback saw $420.")
    server = FakeModelServer(openai=local_openai)
    own_model.use_http(server)

    class _Helper:
        model = "qwen2.5vl:7b"

        async def stream(
            self, request: ModelRequest, *, heard: object = None
        ) -> AsyncGenerator[StreamPart]:
            del request, heard
            note = "Cropped invoice showing total $420."
            yield TextDelta(note)
            yield ModelReply(self.model, note)

    try:
        with closing(connect()) as database:
            model_keys.save(
                database,
                "model-server",
                "gemma3:4b",
                SecretStr(""),
                now=1_800_000_000.0,
                server=ServerModel(
                    "http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=True
                ),
            )
        _press(
            rpc,
            "what is the total?",
            {"app": "Orca", "title": "Orca · 420 × 260", "image": PICTURE},
        )
        assert _sent_pictures(server.calls[0][1]) == [f"data:image/jpeg;base64,{JPEG}"]

        image_fallback.use_vision_helper(lambda _p, _db, _clk: _Helper())
        with closing(connect()) as database:
            model_keys.save(
                database,
                "model-server",
                "qwen3:4b",
                SecretStr(""),
                now=1_800_000_001.0,
                server=ServerModel(
                    "http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=False
                ),
            )
        _press(
            rpc,
            "confirm the total",
            {"app": "Orca", "title": "Orca · 420 × 260", "image": PICTURE},
        )
        _, fallback_body = server.calls[-1]
        assert _sent_pictures(fallback_body) == []
        assert "Cropped invoice showing total $420." in json.dumps(fallback_body["input"])
    finally:
        image_fallback.use_vision_helper(None)
        image_fallback.clear_cache()
        own_model.use_http(None)


@pytest.mark.parametrize(
    ("utterance", "direct"),
    [
        ("What is the heading on this screen?", True),
        ("What’s on my screen?", True),
        ("What is the count in this window? Answer with only the four digits.", True),
        ("Read the window title. Return only the text.", True),
        ("What is shown here?", True),
        ("Which item is selected?", False),
        ("What is in this window? Return only the value and click Save.", False),
        ("What is in this window? Send it by email.", False),
        ("What do you see on my screen?", True),
        ("What does the button say in this window?", True),
        ("Can you read the title on this screen?", True),
        ("Which of these options is best for me on this page?", False),
        ("Read me the email thread in this window", False),
        ("Read the order number from the current window.", True),
        ("How many tabs are in the active window?", True),
        ("Click the red button in this window", False),
        ("What is the heading and click Save in this window?", False),
        ("What is the password on this screen?", False),
        ("What is the total in this window? Then send it.", False),
        ("What is my total?", False),
    ],
)
def test_window_question_requires_a_simple_observation(utterance: str, direct: bool) -> None:
    from atlas.harness.compose_instructions import window_question

    assert window_question(utterance) is direct


def test_local_window_reads_only_the_latest_frame_and_keeps_actions(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import SecretStr

    from atlas.harness import own_model
    from atlas.model_providers import ServerModel
    from atlas.store import model_keys
    from tests.fakes.fake_model_server import FakeModelServer

    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    fake = FakeOpenAI()
    fake.reply("First.")
    fake.reply("[to type]\nSecond.")
    fake.reply("Asked.")
    from tests.fakes.fake_openai import ToolCall

    fake.reply(ToolCall("WebSearch", {"query": "unexpected"}, call_id="blocked"))
    server = FakeModelServer(openai=fake)
    own_model.use_http(server)
    try:
        with closing(connect()) as database:
            model_keys.save(
                database,
                "model-server",
                "gemma3:4b",
                SecretStr(""),
                now=1_800_000_000.0,
                server=ServerModel(
                    "http://127.0.0.1:11434/v1", window=131_072, acts=True, sees=True
                ),
            )
        for size in ((140, 90), (220, 170)):
            jpeg = _window("JPEG", size)
            rpc.call(
                "compose.submit",
                {
                    "instruction": "What is the heading in this window?",
                    "screen": {"app": "Orca", "title": "Orca", "image": {**PICTURE, "data": jpeg}},
                },
            )
            done = rpc.events_until_complete()[-1]["payload"]
            assert done["to_type"] is False
            assert done["text"] in ("First.", "Second.")
            payload = server.calls[-1][1]
            assert _sent_pictures(payload) == [f"data:image/jpeg;base64,{jpeg}"]
            assert "Read only the current window image" in payload["instructions"]
            assert not payload.get("tools")
        _press(rpc, "Click the search button in this window", {"app": "Orca", "image": PICTURE})
        assert server.calls[-1][1].get("tools")
        assert len(_sent_pictures(server.calls[-1][1])) == 3
        rpc.call(
            "compose.submit",
            {
                "instruction": "Read the title on this screen",
                "screen": {"app": "Orca", "image": PICTURE},
            },
        )
        last = rpc.events_until_complete()[-1]["payload"]
        assert last["to_type"] is False
        assert "couldn't verify" in last["text"]
        assert len(server.calls) == 4
        # The stored history is now large enough to normally trigger a summary. Each
        # self-contained press must make exactly one provider call and send one frame.
        for width in range(220, 226):
            jpeg = _window("JPEG", (width, 160))
            fake.reply("[to read]\nVisible")
            before = len(server.calls)
            _press(
                rpc,
                "What is the title in this window?",
                {"app": "Orca", "title": "Orca", "image": {**PICTURE, "data": jpeg}},
            )
            assert len(server.calls) == before + 1
            assert _sent_pictures(server.calls[-1][1]) == [f"data:image/jpeg;base64,{jpeg}"]
    finally:
        own_model.use_http(None)


def test_sensitive_window_read_is_local_and_not_retained_for_followup(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic import SecretStr

    from atlas.harness import own_model, window_field
    from atlas.model_providers import ServerModel
    from atlas.store import model_keys
    from atlas.store.sessions import Message
    from tests.fakes.fake_model_server import FakeModelServer

    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    monkeypatch.setattr(sent_pictures, "_kept", OrderedDict[str, Any]())
    fake = FakeOpenAI()
    fake.reply("First.")
    fake.reply("Finished.")
    fake.reply("Unwanted.")
    server = FakeModelServer(openai=fake)
    own_model.use_http(server)
    protected = _window("JPEG", (280, 210))

    async def detect(message: Message) -> tuple[Message | None, bytes | None]:
        assert len(message.pictures) == 1
        if message.pictures[0].data == protected:
            return None, None
        return message, None

    monkeypatch.setattr(window_field, "detail", detect)
    try:
        with closing(connect()) as database:
            model_keys.save(
                database,
                "model-server",
                "gemma3:4b",
                SecretStr(""),
                now=1_800_000_000.0,
                server=ServerModel(
                    "http://127.0.0.1:11434/v1", window=131072, acts=True, sees=True
                ),
            )
        words = "What is the heading in this window?"
        _press(rpc, words, {"app": "Paper", "image": PICTURE})
        rpc.call(
            "compose.submit",
            {
                "instruction": words,
                "screen": {"app": "Paper", "image": {**PICTURE, "data": protected}},
            },
        )
        done = rpc.events_until_complete()[-1]["payload"]
        assert len(server.calls) == 1
        assert "a password or a code" in done["text"] and not done["to_type"] and not done["acted"]
        _press(rpc, "Explain the previous answer.", {"app": "Paper"})
        assert len(server.calls) == 2
        assert _sent_pictures(server.calls[-1][1]) == [f"data:image/jpeg;base64,{JPEG}"]
    finally:
        own_model.use_http(None)
