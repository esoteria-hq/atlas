"""DrawPicture draws a page Atlas wrote on a connected desktop app, has it looked at three times at
most, and keeps the picture with its page hidden beside it."""

import base64
import json
import time
from collections.abc import Callable
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from atlas.integrations import image_providers
from atlas.model_providers import ServerModel
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.tools.draw_picture import NO_DESKTOP, OLD_DESKTOP
from atlas.tools.images import DRAW_IT
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.message_uploads import PIXEL
from tests.api.rpc import Json, Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_openai_images import FakeImages

PAGE = "<body><h1>Spring dinner</h1></body>"
DRAWN: Json = {
    "media_type": "image/png",
    "data": base64.b64encode(PIXEL).decode(),
    "errors": [],
    "cut_off": [],
    "unfinished": False,
}
type Draw = Callable[..., Json]


def _is_look(body: Json) -> bool:
    return '"type": "input_image"' in json.dumps(body.get("input", []))


@pytest.fixture
def draw(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI) -> Draw:
    """Calls DrawPicture once in one chat: `mac` answers with `drawn` (None expects no ask), and
    the call's result comes back with the ask it made under `asked`."""
    session_id = rpc.call("session.create")["session_id"]
    calls = iter(range(100))

    def once(mac: FakeMac | None, args: Json, drawn: Json | None = None, look: str = "") -> Json:
        call_id = f"draw-{next(calls)}"
        fake_openai.reply(ToolCall("DrawPicture", args, call_id=call_id))
        if look:
            fake_openai.reply(look, when=_is_look)
        fake_openai.reply("Done.")
        rpc.call("prompt.submit", {"session_id": session_id, "text": "a poster for our dinner"})
        asked: Json = {}
        if mac is not None and drawn is not None:
            asked = mac.next_ask()
            mac.answer(asked, drawn)
        rpc.events_until_complete()
        out: Json = json.loads(result_item(fake_openai, call_id)["output"])
        return {**out, "asked": asked}

    return once


def test_a_drawing_is_looked_at_changed_and_kept_with_its_page(
    client: TestClient, rpc: Rpc, draw: Draw
) -> None:
    with mac_on_the_line(client) as mac:
        first = draw(
            mac,
            {"html": PAGE, "aspect_ratio": "3:4", "filename": "dinner.png"},
            DRAWN,
            look="READS AS: a poster.",
        )
        assert first["asked"]["method"] == "picture.render"
        assert first["asked"]["params"] == {"html": PAGE, "width": 900, "height": 1200}
        assert first["seen"] == "READS AS: a poster."
        assert first["looks_left"] == 2

        edits = [{"old_string": "Spring dinner", "new_string": "Founders dinner"}]
        kept = draw(
            mac,
            {"drawing": first["drawing"], "edits": edits, "finish": True},
            DRAWN,
        )
        assert "Founders dinner" in kept["asked"]["params"]["html"]
        assert kept["file"]["name"] == "dinner.png"

        files = rpc.call("artifact.list")["files"]
        assert [file["name"] for file in files] == ["dinner.png"]

        # Any later chat changes the same picture: its id answers the page it was drawn from.
        again = draw(None, {"drawing": kept["file"]["id"]})
        assert "Founders dinner" in again["html"]
        assert again["aspect_ratio"] == "3:4"

        # A change keeps the picture's name, so Make shows it as the next version.
        edits = [{"old_string": "Founders", "new_string": "Autumn"}]
        changed = draw(
            mac,
            {"drawing": again["drawing"], "edits": edits, "finish": True, "filename": "new.png"},
            DRAWN,
        )
        assert changed["file"]["name"] == "dinner.png"


def test_an_edit_that_does_not_match_once_changes_nothing(client: TestClient, draw: Draw) -> None:
    with mac_on_the_line(client) as mac:
        first = draw(mac, {"html": PAGE}, DRAWN, look="Fine.")
        missed = draw(
            None,
            {
                "drawing": first["drawing"],
                "edits": [
                    {"old_string": "Spring", "new_string": "Autumn"},
                    {"old_string": "supper", "new_string": "lunch"},
                ],
            },
        )
        assert "0 times" in missed["error"]
        assert "Spring dinner" in draw(None, {"drawing": first["drawing"]})["html"]


@pytest.mark.parametrize("finish", [False, True])
def test_a_page_whose_script_stopped_is_neither_looked_at_nor_kept(
    client: TestClient, rpc: Rpc, draw: Draw, *, finish: bool
) -> None:
    stopped = {**DRAWN, "errors": ["Uncaught SyntaxError: Identifier 'top' has already been …"]}
    with mac_on_the_line(client) as mac:
        out = draw(mac, {"html": PAGE, "finish": finish}, stopped)
    assert "script stopped" in out["message"]
    assert "seen" not in out
    assert rpc.call("artifact.list")["files"] == []


def test_svg_that_cannot_be_read_spends_no_look(client: TestClient, draw: Draw) -> None:
    garbled = {**DRAWN, "errors": ['Error: <feTurbulence> attribute seed: Trailing garbage, "3/".']}
    with mac_on_the_line(client) as mac:
        first = draw(mac, {"html": PAGE}, garbled)
        assert "Quote every attribute" in first["message"]
        assert "seen" not in first
        fixed = {"drawing": first["drawing"], "html": PAGE + "<p>fixed</p>"}
        assert draw(mac, fixed, DRAWN, look="Fine.")["looks_left"] == 2


def test_a_drawing_gets_three_looks(client: TestClient, draw: Draw) -> None:
    with mac_on_the_line(client) as mac:
        out = draw(mac, {"html": PAGE}, DRAWN, look="Look 1")
        for look in (2, 3):
            page = PAGE.replace("Spring", f"Spring {look}")
            out = draw(mac, {"drawing": out["drawing"], "html": page}, DRAWN, look=f"Look {look}")
        assert out["looks_left"] == 0
        assert "finish true" in out["next"]
        fourth = draw(mac, {"drawing": out["drawing"], "html": PAGE + "<p>4</p>"}, DRAWN)
        assert "seen" not in fourth
        assert "No looks are left" in fourth["message"]


def test_with_no_desktop_app_on_the_line_it_says_to_open_atlas(draw: Draw) -> None:
    assert draw(None, {"html": PAGE})["error"] == NO_DESKTOP


def test_an_app_too_old_to_draw_is_to_be_updated(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client) as mac:
        start_run(fake_openai, rpc, "DrawPicture", {"html": PAGE})
        mac.refuse(mac.next_ask(), "bad_request", "This computer can't do picture.render.")
        rpc.events_until_complete()
    assert tool_output(fake_openai)["error"] == OLD_DESKTOP


def test_a_placed_picture_must_be_one_the_chat_reaches(client: TestClient, draw: Draw) -> None:
    with mac_on_the_line(client):
        out = draw(None, {"html": '<img src="picture:nobodys">'})
    assert "No picture 'nobodys'" in out["error"]


def test_a_fact_the_user_never_gave_is_pointed_out_and_said_when_it_stays(
    client: TestClient, rpc: Rpc, draw: Draw
) -> None:
    parts = {"names": ["date"], "within": [0], "columns": 1, "rows": 1, "runs": [1, 1]}
    # The user asked for "a poster for our dinner".
    shown = {**DRAWN, "words": ["Our dinner", "12 March, 7pm"], "parts": parts}
    with mac_on_the_line(client) as mac:
        first = draw(mac, {"html": PAGE}, shown, look="Fine.")
        assert first["facts_to_check"]["lines"] == ["12 March, 7pm"]
        kept = draw(mac, {"drawing": first["drawing"], "finish": True}, shown)
        assert kept["not_in_their_words"] == ["12 March, 7pm"]
        found = rpc.call("artifact.picture_parts", {"id": kept["file"]["id"]})["parts"]
        assert found["not_given"] == ["12 March, 7pm"]

        # Changing something else: it stays listed, and isn't Atlas's to take out unasked.
        again = {
            "drawing": kept["file"]["id"],
            "edits": [{"old_string": "Spring", "new_string": "A"}],
        }
        same = {**shown, "words": ["Our dinner", "12 March, 7pm", "For 40 people"]}
        changed = draw(mac, again, same, look="Fine.")
        assert changed["facts_to_check"]["lines"] == ["For 40 people"]
        kept = draw(mac, {"drawing": changed["drawing"], "finish": True}, shown)
        assert "not_in_their_words" not in kept
        found = rpc.call("artifact.picture_parts", {"id": kept["file"]["id"]})["parts"]
        assert found["not_given"] == ["12 March, 7pm"]

        # An app from before the words were sent, or a picture with nothing of the kind.
        assert "facts_to_check" not in draw(mac, {"html": PAGE}, DRAWN, look="Fine.")


def test_a_picture_changed_from_another_chat_knows_what_was_first_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    shown = {**DRAWN, "words": ["Friday 12 June, 6pm"]}

    def once(mac: FakeMac, said: str, args: Json) -> Json:
        call_id = f"call-{len(fake_openai.requests)}"
        fake_openai.reply(ToolCall("DrawPicture", {**args, "finish": True}, call_id=call_id))
        fake_openai.reply("Done.")
        session_id = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session_id, "text": said})
        mac.answer(mac.next_ask(), shown)
        rpc.events_until_complete()
        out: Json = json.loads(result_item(fake_openai, call_id)["output"])
        return out

    with mac_on_the_line(client) as mac:
        first = once(mac, "an invitation, Friday 12 June, 6pm", {"html": PAGE})
        edits = [{"old_string": "Spring", "new_string": "Summer"}]
        again = once(mac, "say summer", {"drawing": first["file"]["id"], "edits": edits})
    assert "not_in_their_words" not in first
    assert "not_in_their_words" not in again


def _asked(rpc: Rpc, model: FakeOpenAI, **said: object) -> Json:
    """What GenerateImage answers a chat that asks for a fox."""
    call_id = f"make-{len(model.requests)}"
    model.reply(ToolCall("GenerateImage", {"description": "a fox", **said}, call_id=call_id))
    model.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Make a picture: a fox")
    answer: Json = json.loads(result_item(model, call_id)["output"])
    return answer


def test_with_no_image_model_the_chats_own_model_draws_and_asks_for_no_setup(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert _asked(rpc, fake_openai) == {"message": DRAW_IT}
    # Nobody else could make a photograph here, so Atlas draws its best.
    assert _asked(rpc, fake_openai, like_a_photo=True) == {"message": DRAW_IT}
    assert _asked(rpc, fake_openai, made_by="image_model")["model_setup_card"]
    view = rpc.call("image.get")
    assert (view["chosen"], view["draws"]) == (None, True)


def test_with_an_image_model_picked_atlas_draws_only_when_asked_to(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    images = FakeImages()
    images.made()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-images")
    monkeypatch.setattr(image_providers, "http_client", images.client)
    assert _asked(rpc, fake_openai, made_by="drawing") == {"message": DRAW_IT}
    assert images.requests == []
    assert "file" in _asked(rpc, fake_openai)
    view = rpc.call("image.get")
    assert (view["chosen"], view["draws"]) == ("openai-gpt-image-2", True)


@pytest.mark.parametrize(
    ("provider", "model", "draws"),
    [
        ("anthropic", "claude-opus-5-5", True),
        ("openai", "gpt-6-luna", True),
        ("gemini", "gemini-3.5-flash-lite", True),
        ("openrouter", "anthropic/claude-sonnet-5.5", True),
        ("deepseek", "deepseek-flash", True),
        ("kimi", "kimi-k3", True),
        ("model-server", "qwen3:4b", False),
    ],
)
def test_every_model_draws_but_one_on_the_users_own_server(
    rpc: Rpc, provider: str, model: str, *, draws: bool
) -> None:
    with closing(connect()) as database:
        assert model_keys.can_draw(database)
        key = SecretStr("sk-made-up-1234567890")
        own = provider == "model-server"
        server = ServerModel("http://localhost:11434/v1", 32_768, acts=True, sees=False)
        model_keys.save(
            database, provider, model, key, now=time.time(), server=server if own else None
        )
        assert model_keys.can_draw(database) is draws
        for plan in ("claude", "chatgpt"):
            model_keys.choose_subscription(database, plan, now=time.time())
            assert model_keys.can_draw(database)
