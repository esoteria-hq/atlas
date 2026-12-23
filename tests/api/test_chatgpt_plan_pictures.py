"""Pictures on the user's ChatGPT plan: with no image model set up, one like a photograph that
`GenerateImage` is asked for in a chat on the plan is made by the user's own Codex with its own
picture tool, the only one it is started with, and published as any other; Atlas draws the rest. An
image model the user picked stays in charge. ChatGPT Free, whose Codex makes no pictures, and a
hosted Atlas have Atlas draw those too
(docs/adr/2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md,
docs/adr/2026-12-22-every-model-draws-pictures-in-code.md)."""

import io
import json
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from atlas import config, trace_view
from atlas.harness import codex_program, codex_subscription
from atlas.integrations import image_providers
from atlas.store import runs
from atlas.store.db import connect
from atlas.tools.ask_to_connect import PLAN_MAKES_PICTURES
from atlas.tools.images import DRAW_IT
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send, upload
from tests.fakes.fake_codex import Call, FakeCodex, Own, Step
from tests.fakes.fake_openai_images import FakeImages
from tests.fakes.holds import Hold

type Json = dict[str, Any]

FOX = "A red fox in snow, a quiet watercolour."


def _png(colour: str = "white") -> bytes:
    made = io.BytesIO()
    Image.new("RGB", (8, 8), colour).save(made, format="PNG")
    return made.getvalue()


PICTURE = _png("red")
PHOTO = _png("blue")


@pytest.fixture
def codex_home(
    fake_codex: FakeCodex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """Codex's own folder, with a picture the user's own Codex made earlier in it, on a profile
    with no image model set up."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    home = tmp_path / "codex-home"
    (home / "generated_images" / "the-users-own").mkdir(parents=True)
    (home / "generated_images" / "the-users-own" / "cat.png").write_bytes(PHOTO)
    monkeypatch.setenv("CODEX_HOME", str(home))
    codex_subscription.clear_models_cache()
    yield home
    codex_subscription.clear_models_cache()


def _asks(fake: FakeCodex, arguments: Json, call_id: str = "call_fox") -> None:
    """Asks for a picture, one like a photograph unless `arguments` say otherwise."""
    asked = {"like_a_photo": True, **arguments}
    make = {"namespace": "atlas", "toolName": "GenerateImage", "arguments": asked}
    fake.turn(
        Step(Call("CallDynamicTool", make, call_id)),
        Step(Call("SendToUser", {"content": "Here you go.", "end_turn": True}, "call_said")),
    )


def _result(fake: FakeCodex, call_id: str = "call_fox") -> Json:
    answer = fake.runs[-1].answers[call_id]
    return json.loads("".join(str(part.get("text", "")) for part in answer["contentItems"]))


def _made(fake: FakeCodex, rpc: Rpc, arguments: Json) -> tuple[str, Json]:
    """The chat in which Atlas made a picture as `arguments` say, and what its tool answered."""
    _asks(fake, arguments)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make me a picture of a red fox")
    return session, _result(fake)


def _files(rpc: Rpc, session: str) -> list[Json]:
    return rpc.call("artifact.list", {"session_id": session})["files"]


def _setup_cards(rpc: Rpc, session: str) -> list[Json]:
    return rpc.call("model_setup_card.list", {"session_id": session})["cards"]


def test_a_picture_asked_for_on_the_plan_is_made_by_the_plan_with_no_key(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.picture(PICTURE)

    session, result = _made(
        fake_codex, rpc, {"description": FOX, "aspect_ratio": "16:9", "filename": "fox"}
    )

    assert _setup_cards(rpc, session) == []
    [shown] = _files(rpc, session)
    assert (shown["name"], shown["kind"], shown["size"]) == ("fox.png", "image", len(PICTURE))
    assert result["file"]["id"] == shown["id"]
    [maker] = fake_codex.picture_makers
    asked = json.loads(maker.prompt)
    assert asked["description"] == FOX
    assert asked["shape"].startswith("16:9")


def test_the_codex_that_makes_a_picture_has_no_other_tool_and_a_chats_still_has_none(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.picture(PICTURE)

    _made(fake_codex, rpc, {"description": FOX})

    [maker] = fake_codex.picture_makers
    assert maker.switched_off == set(codex_program.SWITCHED_OFF) - {"image_generation"}
    assert maker.tools == []
    assert maker.thread is not None
    assert (maker.thread["sandbox"], maker.thread["ephemeral"]) == ("read-only", True)
    assert maker.closed
    [chat] = fake_codex.runs
    assert chat.switched_off == set(codex_program.SWITCHED_OFF)


def test_a_chosen_model_that_takes_no_pictures_still_makes_one(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    # Codex offers its picture tool only for a model whose entry takes pictures.
    only_words = {"slug": codex_program.MODEL, "input_modalities": ["text"]}
    (codex_home / "models_cache.json").write_text(json.dumps({"models": [only_words]}))
    fake_codex.picture(PICTURE)

    _made(fake_codex, rpc, {"description": FOX})

    [maker] = fake_codex.picture_makers
    assert maker.models is not None
    assert maker.models["models"][0]["input_modalities"] == ["text", "image"]
    [chat] = fake_codex.runs
    assert chat.models is not None
    assert chat.models["models"][0]["input_modalities"] == ["text"]


def test_codexs_own_copy_of_the_picture_goes_and_the_users_own_stay(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.picture(PICTURE)

    _made(fake_codex, rpc, {"description": FOX})

    left = [path.name for path in (codex_home / "generated_images").rglob("*") if path.is_file()]
    assert left == ["cat.png"]


def test_an_image_model_the_user_picked_makes_the_picture_instead_of_the_plan(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-images")
    config.save_value("image_model", "openai-gpt-image-2")
    images = FakeImages()
    images.made()
    monkeypatch.setattr(image_providers, "http_client", images.client)

    session, _ = _made(fake_codex, rpc, {"description": FOX, "filename": "fox"})

    assert [sent.fields["prompt"] for sent in images.requests] == [FOX]
    assert [shown["name"] for shown in _files(rpc, session)] == ["fox.png"]
    assert fake_codex.picture_makers == []


def test_on_the_plan_atlas_draws_what_is_no_photograph_unless_the_plan_is_asked_for(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    session, result = _made(fake_codex, rpc, {"description": FOX, "like_a_photo": False})
    assert result["message"] == DRAW_IT
    assert (_setup_cards(rpc, session), fake_codex.picture_makers) == ([], [])

    _, result = _made(fake_codex, rpc, {"description": FOX, "made_by": "drawing"})
    assert result["message"] == DRAW_IT

    fake_codex.picture(PICTURE)
    asked = {"description": FOX, "like_a_photo": False, "made_by": "image_model"}
    session, _ = _made(fake_codex, rpc, asked)
    assert len(_files(rpc, session)) == 1


def test_on_chatgpt_free_atlas_draws_a_photograph_too_and_no_picture_turn_is_spent(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.plan = "free"

    session, result = _made(fake_codex, rpc, {"description": FOX})
    assert result["message"] == DRAW_IT
    assert (_setup_cards(rpc, session), fake_codex.picture_makers) == ([], [])

    session, result = _made(fake_codex, rpc, {"description": FOX, "made_by": "image_model"})
    [card] = _setup_cards(rpc, session)
    assert (card["capability"], card["state"]) == ("image", "waiting")
    assert result["model_setup_card"] == card["id"]
    assert fake_codex.picture_makers == []


def test_a_hosted_atlas_never_makes_pictures_on_a_plan(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # OpenAI never allows Codex's own sign-in in a hosted service (the ADR).
    monkeypatch.setattr(config, "self_hosted", lambda: False)

    session, result = _made(fake_codex, rpc, {"description": FOX})
    assert result["message"] == DRAW_IT

    session, _ = _made(fake_codex, rpc, {"description": FOX, "made_by": "image_model"})
    assert [card["capability"] for card in _setup_cards(rpc, session)] == ["image"]
    assert fake_codex.picture_makers == []
    assert rpc.call("image.get", {})["on_plan"] is False


def test_a_picture_is_made_from_the_users_photo(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.picture(PICTURE)
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "desk.png", PHOTO, "image/png")
    _asks(fake_codex, {"description": "This desk at night.", "reference_images": [photo]})

    send(rpc, session, "Paint my desk at night", [photo])

    [maker] = fake_codex.picture_makers
    [given] = json.loads(maker.prompt)["reference_pictures"]
    assert Path(given).parent == maker.cwd
    assert _result(fake_codex)["file"]["id"] in [shown["id"] for shown in _files(rpc, session)]


@pytest.mark.parametrize(
    "read", [("/home/rowan/passport.png",), ()], ids=["another file", "none of them"]
)
def test_a_picture_codex_didnt_make_from_the_pictures_it_was_given_isnt_kept(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path, read: tuple[str, ...]
) -> None:
    fake_codex.picture(PICTURE, read=read)
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "desk.png", PHOTO, "image/png")
    _asks(fake_codex, {"description": "This desk at night.", "reference_images": [photo]})

    send(rpc, session, "Paint my desk at night", [photo])

    assert "didn't make it from the pictures it was given" in _result(fake_codex)["error"]
    assert [shown["id"] for shown in _files(rpc, session) if shown["id"] != photo] == []


def test_more_pictures_than_codex_takes_are_refused_before_it_is_asked(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "desk.png", PHOTO, "image/png")
    _asks(fake_codex, {"description": "This desk at night.", "reference_images": [photo] * 6})

    send(rpc, session, "Paint my desk at night", [photo])

    assert _result(fake_codex)["error"] == (
        "Your ChatGPT plan makes a picture from at most 5 reference pictures."
    )
    assert fake_codex.picture_makers == []


def test_a_picture_chatgpt_wont_make_comes_back_with_its_reason(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.picture(None, said="The request was rejected by the safety system.")

    session, result = _made(fake_codex, rpc, {"description": FOX})

    assert result["error"] == (
        "ChatGPT didn't make the picture: The request was rejected by the safety system."
    )
    assert (_files(rpc, session), _setup_cards(rpc, session)) == ([], [])


def test_at_the_plans_picture_limit_atlas_says_so(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    limit = {"type": "usageLimitExceeded", "limitId": "image_gen", "resetsAt": 1_800_000_000}
    fake_codex.picture(None, failure=limit)

    _, result = _made(fake_codex, rpc, {"description": FOX})

    assert result["error"] == (
        "Your ChatGPT plan has reached its limit for pictures for now. Try again once it resets,"
        " ask Atlas to draw it instead, or pick an image model in Settings › Models › Image."
    )


def test_a_tool_of_codexs_own_ends_the_picture(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.pictures.append(Own("commandExecution"))

    session, result = _made(fake_codex, rpc, {"description": FOX})

    assert "a tool Atlas doesn't allow" in result["error"]
    assert _files(rpc, session) == []
    assert all(maker.closed for maker in fake_codex.picture_makers)


def test_a_picture_that_comes_after_a_stop_isnt_kept(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    hold = Hold()
    fake_codex.pictures.append(hold)
    fake_codex.picture(PICTURE)
    _asks(fake_codex, {"description": FOX})
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Make me a picture of a red fox"})
    hold.wait_reached()

    rpc.call("session.interrupt", {"session_id": session})
    hold.release()
    events = rpc.events_until_complete(session_id=session)

    assert events[-1]["payload"]["status"] == "interrupted"
    [maker] = fake_codex.picture_makers
    assert maker.closed
    assert _files(rpc, session) == []
    assert not (codex_home / "generated_images" / str(maker.thread_id)).exists()


def test_a_picture_on_the_plan_is_in_the_runs_trace_at_no_cost(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    fake_codex.picture(PICTURE)

    _made(fake_codex, rpc, {"description": FOX})

    with closing(connect()) as database:
        [run] = runs.recent(database)
        shown = trace_view.shown(database, run)
    [call] = [line for line in shown.splitlines() if "gpt-image-2" in line]
    assert " image " in call
    assert "$0.0000" in call


@pytest.mark.parametrize(("plan", "makes"), [("plus", True), ("go", True), ("free", False)])
def test_settings_and_make_are_told_whether_the_plan_makes_the_pictures(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path, plan: str, makes: bool
) -> None:
    fake_codex.plan = plan

    view = rpc.call("image.get", {})

    assert (view["chosen"], view["on_plan"]) == (None, makes)


def test_the_plan_is_asked_about_once_for_many_reads(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    for _ in range(3):
        rpc.call("image.get", {})

    assert len(fake_codex.started) == 1


def test_with_an_image_model_in_use_the_plan_isnt_said_to_make_pictures_or_asked(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-images")

    view = rpc.call("image.get", {})

    assert (view["chosen"], view["on_plan"]) == ("openai-gpt-image-2", False)
    assert fake_codex.started == []


def test_asking_to_set_up_an_image_model_says_the_plan_makes_pictures(
    rpc: Rpc, fake_codex: FakeCodex, codex_home: Path
) -> None:
    arguments = {"model": "image", "why": "to draw a fox"}
    ask = {"namespace": "atlas", "toolName": "AskToConnect", "arguments": arguments}
    fake_codex.turn(
        Step(Call("CallDynamicTool", ask, "call_ask")),
        Step(Call("SendToUser", {"content": "On it.", "end_turn": True}, "call_said")),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me a picture of a red fox")

    assert _result(fake_codex, "call_ask")["error"] == PLAN_MAKES_PICTURES
    assert _setup_cards(rpc, session) == []
