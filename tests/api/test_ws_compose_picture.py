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
    """A picture of the front window, base64, saved as `kind` (a Pillow format name)."""
    saved = io.BytesIO()
    Image.new("RGB", size, (250, 250, 250)).save(saved, kind)
    return base64.b64encode(saved.getvalue()).decode()


# The window as the Mac's helper pictures it: a JPEG of at most 1400 px a side.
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
    # The follow-up starts with the first press's request as sent, so the cache serves it.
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
    # A new engine keeps no pictures: they were never stored.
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
