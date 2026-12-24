"""Connecting OpenRouter for pictures by signing in, as the user does it: the approval page opens
with its limit filled in, the browser comes back to Atlas's one sign-in address, and the key goes
where a pasted one goes. What can go wrong on the way ends in plain words and keeps nothing."""

import json
import logging
import re
from collections.abc import Iterator
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import image_models, provider_keys
from atlas.integrations import image_providers
from atlas.store import trace_texts
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_image_providers import GOOD_KEY, FakeImageProviders
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

KEY = "OPENROUTER_API_KEY"
MODEL = "openrouter-gemini-nano-banana-2.1"


@pytest.fixture
def rpc(client: TestClient) -> Iterator[Rpc]:
    """The desktop on the computer Atlas runs on."""
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:8700"}) as socket:
        yield Rpc(socket)


@pytest.fixture
def openrouter(monkeypatch: pytest.MonkeyPatch) -> FakeImageProviders:
    """OpenRouter stood in for, with nobody set up to make pictures."""
    for model in image_models.CHOICES:
        monkeypatch.delenv(model.key, raising=False)
    fake = FakeImageProviders()
    monkeypatch.setattr(image_providers, "http_client", fake.client)
    monkeypatch.setattr(image_providers, "_short", {})
    return fake


def _asked(url: str) -> dict[str, str]:
    return {name: value for name, [value] in parse_qs(urlsplit(url).query).items()}


def _start(rpc: Rpc, **params: object) -> str:
    return rpc.call("image.sign_in", {"provider": "openrouter", **params})["url"]


def _come_back(browser: TestClient, url: str, **said: str) -> tuple[int, str]:
    back = browser.get("/oauth/callback", params={"state": _asked(url)["state"], **said})
    return back.status_code, back.text


def _provider(view: Json) -> Json:
    return next(m["provider"] for m in view["models"] if m["provider"]["id"] == "openrouter")


def test_the_approval_page_opens_with_its_limit_filled_in(
    rpc: Rpc, openrouter: FakeImageProviders
) -> None:
    url = _start(rpc)

    asked = _asked(url)
    assert url.startswith("https://openrouter.ai/auth?")
    assert asked["limit"] == "5"
    assert asked["key_label"] == "Atlas"
    assert asked["code_challenge_method"] == "S256"
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", asked["code_challenge"])
    assert asked["callback_url"] == "http://localhost:8700/oauth/callback"
    assert _provider(rpc.call("image.get", {}))["sign_in"]["waiting"] is True


def test_approving_it_saves_the_key_and_makes_the_pictures(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    url = _start(rpc)

    status, page = _come_back(browser, url, code=openrouter.approve(url))

    assert status == 200
    assert "OpenRouter is connected" in page
    assert provider_keys.value(KEY) == GOOD_KEY
    assert provider_keys.where(KEY) == "key_file"
    view = rpc.call("image.get", {})
    assert view["chosen"] == MODEL
    assert _provider(view)["sign_in"]["waiting"] is False
    assert view["credit"] is None


def test_whoever_the_user_picked_before_still_makes_the_pictures(
    rpc: Rpc,
    browser: TestClient,
    openrouter: FakeImageProviders,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "xai-the-users-own")
    rpc.call("image.choose", {"model": "xai-grok-imagine-image-2.0"})
    url = _start(rpc)

    _come_back(browser, url, code=openrouter.approve(url))

    assert provider_keys.value(KEY) == GOOD_KEY
    assert rpc.call("image.get", {})["chosen"] == "xai-grok-imagine-image-2.0"


def test_neither_the_key_nor_the_code_is_ever_said(
    rpc: Rpc,
    browser: TestClient,
    openrouter: FakeImageProviders,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    url = _start(rpc)
    code = openrouter.approve(url)

    _, page = _come_back(browser, url, code=code)
    told = json.dumps(rpc.call("image.get", {}))

    for said in (page, told, caplog.text):
        assert GOOD_KEY not in said
    assert code not in page + told
    ours = [line.getMessage() for line in caplog.records if line.name.startswith("atlas")]
    assert not any(code in line for line in ours)
    assert GOOD_KEY not in trace_texts.scrubbed(f"the model wrote {GOOD_KEY}")


def test_saying_no_on_openrouters_page_ends_the_wait_in_plain_words(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    # OpenRouter sends no state back with a no, so nothing the browser says can be matched to it.
    url = _start(rpc)

    back = browser.get("/oauth/callback", params={"error": "access_denied"})

    assert back.status_code == 200
    assert "you said no on OpenRouter" in back.text
    sign_in = _provider(rpc.call("image.get", {}))["sign_in"]
    assert sign_in["waiting"] is False
    assert "you said no on OpenRouter" in sign_in["problem"]
    assert provider_keys.value(KEY) is None

    # Anyone's page can send that, so the approval still counts.
    _come_back(browser, url, code=openrouter.approve(url))

    assert provider_keys.value(KEY) == GOOD_KEY
    assert _provider(rpc.call("image.get", {}))["sign_in"]["problem"] is None


def test_a_no_with_no_sign_in_waiting_says_the_link_is_old(
    browser: TestClient, openrouter: FakeImageProviders
) -> None:
    back = browser.get("/oauth/callback", params={"error": "access_denied"})

    assert (back.status_code, "Sign-in link expired" in back.text) == (400, True)


def test_a_page_closed_halfway_waits_until_the_user_stops_it(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    url = _start(rpc)

    view = rpc.call("image.cancel_sign_in", {"provider": "openrouter"})
    status, _ = _come_back(browser, url, code=openrouter.approve(url))

    assert _provider(view)["sign_in"]["waiting"] is False
    assert status == 400
    assert openrouter.keys_made == 0
    assert provider_keys.value(KEY) is None


def test_a_page_left_open_over_an_hour_connects_nothing(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders, clock: MovableClock
) -> None:
    url = _start(rpc)
    clock.now += timedelta(seconds=3601)

    assert _provider(rpc.call("image.get", {}))["sign_in"]["waiting"] is False
    status, _ = _come_back(browser, url, code=openrouter.approve(url))

    assert (status, openrouter.keys_made) == (400, 0)


@pytest.mark.parametrize("state", ["", "v1.default." + "0" * 64, "not-a-state"])
def test_a_return_with_a_state_atlas_never_made_reaches_nothing(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders, state: str
) -> None:
    url = _start(rpc)

    back = browser.get("/oauth/callback", params={"state": state, "code": openrouter.approve(url)})

    assert back.status_code == 400
    assert openrouter.asked == []
    assert _provider(rpc.call("image.get", {}))["sign_in"]["waiting"] is True


def test_a_return_used_twice_trades_its_code_once(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    url = _start(rpc)
    code = openrouter.approve(url)
    _come_back(browser, url, code=code)

    status, _ = _come_back(browser, url, code=code)

    assert (status, openrouter.keys_made) == (400, 1)
    assert provider_keys.value(KEY) == GOOD_KEY


def test_a_code_openrouter_no_longer_takes_says_to_start_again(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    openrouter.expired = True
    url = _start(rpc)

    status, page = _come_back(browser, url, code=openrouter.approve(url))

    assert status == 200
    assert "ran out before Atlas could use it" in page
    sign_in = _provider(rpc.call("image.get", {}))["sign_in"]
    assert (sign_in["waiting"], "ran out" in sign_in["problem"]) == (False, True)
    assert provider_keys.value(KEY) is None


def test_openrouter_not_answering_says_so(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    openrouter.unreachable = True
    url = _start(rpc)

    status, page = _come_back(browser, url, code=openrouter.approve(url))

    assert (status, "OpenRouter didn't answer" in page) == (502, True)
    assert "didn't answer" in _provider(rpc.call("image.get", {}))["sign_in"]["problem"]


def test_a_key_atlas_cant_keep_says_to_delete_it_at_openrouter(
    rpc: Rpc,
    browser: TestClient,
    openrouter: FakeImageProviders,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def full(_name: str, _key: str) -> None:
        raise OSError(28, "No space left on device")

    url = _start(rpc)
    monkeypatch.setattr(provider_keys, "save", full)

    status, page = _come_back(browser, url, code=openrouter.approve(url))

    assert (status, "couldn't save the key" in page) == (500, True)
    sign_in = _provider(rpc.call("image.get", {}))["sign_in"]
    assert "Delete it at openrouter.ai/settings/keys" in sign_in["problem"]
    assert GOOD_KEY not in page + caplog.text


def test_pressed_twice_either_page_connects_and_the_other_then_makes_no_key(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    first, second = _start(rpc), _start(rpc)

    _come_back(browser, first, code=openrouter.approve(first))
    status, _ = _come_back(browser, second, code=openrouter.approve(second))

    assert provider_keys.value(KEY) == GOOD_KEY
    assert (status, openrouter.keys_made) == (400, 1)


def test_a_key_already_here_is_never_replaced(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    url = _start(rpc)
    provider_keys.save(KEY, "sk-or-pasted-meanwhile")

    status, page = _come_back(browser, url, code=openrouter.approve(url))

    assert (status, "already has an OpenRouter key" in page) == (200, True)
    assert provider_keys.value(KEY) == "sk-or-pasted-meanwhile"
    assert openrouter.keys_made == 0
    assert rpc.call("image.get", {})["chosen"] == MODEL
    with pytest.raises(RpcError) as refused:
        _start(rpc)
    assert "already has an OpenRouter key" in refused.value.message


def test_an_account_that_never_bought_credit_is_told_before_the_first_picture(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders
) -> None:
    openrouter.credit = "never_bought"
    url = _start(rpc)

    _, page = _come_back(browser, url, code=openrouter.approve(url))

    assert "https://openrouter.ai/settings/credits" in page
    credit = rpc.call("image.get", {})["credit"]
    assert credit["at"] == "https://openrouter.ai/settings/credits"
    assert "Add credit" in credit["key"]

    openrouter.credit = "paid"

    assert rpc.call("image.get", {})["credit"] is None


def test_the_chat_that_waited_for_an_image_model_carries_on(
    rpc: Rpc, browser: TestClient, openrouter: FakeImageProviders, fake_openai: FakeOpenAI
) -> None:
    asked = {"description": "A red fox in snow.", "made_by": "image_model"}
    fake_openai.reply(ToolCall("GenerateImage", asked, call_id="img-1"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make me a picture of a fox.")
    url = _start(rpc)
    fake_openai.reply("Made your fox.")

    _come_back(browser, url, code=openrouter.approve(url))

    rpc.events_until_complete(session_id=session)
    [card] = rpc.call("model_setup_card.list", {"session_id": session})["cards"]
    assert card["state"] == "configured"
    assert "OpenRouter" in card["configured_label"]


def test_the_price_comes_from_the_models_own_row(rpc: Rpc, openrouter: FakeImageProviders) -> None:
    view = rpc.call("image.get", {})

    row = next(m for m in view["models"] if m["provider"]["id"] == "openrouter")
    assert row["price"] == "about 3¢ a picture"
    provider_keys.save(KEY, GOOD_KEY)
    rpc.call("image.save_key", {"provider": "openrouter", "model": "openai/gpt-image-1"})
    other = next(
        m for m in rpc.call("image.get", {})["models"] if m["provider"]["id"] == "openrouter"
    )
    assert (other["model"], other["price"]) == ("openai/gpt-image-1", "")
    assert "$5.80" in row["provider"]["sign_in"]["pays"]
    assert "about 150 pictures" in row["provider"]["sign_in"]["pays"]
    assert all(
        m["provider"]["sign_in"] is None
        for m in view["models"]
        if m["provider"]["id"] != "openrouter"
    )


@pytest.mark.parametrize(
    ("credit", "words", "at"),
    [
        ("spent", "out of credit", "https://openrouter.ai/settings/credits"),
        ("key_limit", "spent the limit you gave", "https://openrouter.ai/settings/keys"),
    ],
)
def test_with_no_credit_atlas_draws_and_says_where_to_add_it(
    rpc: Rpc,
    openrouter: FakeImageProviders,
    fake_openai: FakeOpenAI,
    credit: str,
    words: str,
    at: str,
) -> None:
    provider_keys.save(KEY, GOOD_KEY)
    rpc.call("image.choose", {"model": MODEL})
    openrouter.credit = credit  # pyright: ignore[reportAttributeAccessIssue] - one of Credit's

    drawn = run_tool(fake_openai, rpc, "GenerateImage", {"description": "A red fox in snow."})

    assert "call DrawPicture" in drawn.result["message"]
    assert words in drawn.result["message"]
    assert ", so Atlas drew this one itself. " in drawn.result["message"]
    assert at in drawn.result["message"]
    shown = rpc.call("image.get", {})["credit"]
    assert (words in shown["said"], shown["at"]) == (True, at)

    openrouter.credit = "paid"
    made = run_tool(fake_openai, rpc, "GenerateImage", {"description": "A red fox in snow."})

    assert made.result["file"]["kind"] == "image"
    assert rpc.call("image.get", {})["credit"] is None


def test_too_many_pictures_at_once_is_a_wait_not_a_lack_of_credit(
    rpc: Rpc, openrouter: FakeImageProviders, fake_openai: FakeOpenAI
) -> None:
    provider_keys.save(KEY, GOOD_KEY)
    rpc.call("image.choose", {"model": MODEL})
    openrouter.credit = "busy"

    refused = run_tool(fake_openai, rpc, "GenerateImage", {"description": "A red fox in snow."})

    assert "still settling" in refused.result["error"]
    assert rpc.call("image.get", {})["credit"] is None


def test_someone_who_asked_for_an_image_model_isnt_given_a_drawing(
    rpc: Rpc, openrouter: FakeImageProviders, fake_openai: FakeOpenAI
) -> None:
    provider_keys.save(KEY, GOOD_KEY)
    rpc.call("image.choose", {"model": MODEL})
    openrouter.credit = "spent"

    refused = run_tool(
        fake_openai,
        rpc,
        "GenerateImage",
        {"description": "A red fox in snow.", "made_by": "image_model"},
    )

    assert "out of credit" in refused.result["error"]
    assert "https://openrouter.ai/settings/credits" in refused.result["error"]


class TestAtlasOnAnotherComputer:
    """The desktop reaches the engine over plain http at another computer's address, where only
    the app's relay can take the browser's return."""

    ELSEWHERE = {"host": "100.64.0.9:8700"}

    def test_the_browser_comes_back_through_the_apps_relay(
        self, client: TestClient, openrouter: FakeImageProviders
    ) -> None:
        with client.websocket_connect("/ws", headers=self.ELSEWHERE) as socket:
            url = _start(Rpc(socket), relay_port=8701)

        assert _asked(url)["callback_url"] == "http://localhost:8701/oauth/callback"

    def test_with_no_relay_it_says_to_paste_a_key(
        self, client: TestClient, openrouter: FakeImageProviders
    ) -> None:
        with (
            client.websocket_connect("/ws", headers=self.ELSEWHERE) as socket,
            pytest.raises(RpcError) as refused,
        ):
            _start(Rpc(socket))

        assert "paste a key" in refused.value.message.lower()
