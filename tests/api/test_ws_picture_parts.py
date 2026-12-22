"""A user points at a part of a picture Atlas drew and says what to change: the app is told the
parts, the comment reaches the model by the part's name, and what else moved is measured. While a
picture is drawn, the app can show the draft so far."""

import base64
import io
import json

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Json, Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

PAGE = '<svg><g data-part="field"/><g data-part="T-shirt" fill="blue"/></svg>'
# Eight by eight cells: the T-shirt is the four by four in the middle of the field.
PARTS: Json = {
    "names": ["field", "T-shirt"],
    "within": [0, 0],
    "columns": 8,
    "rows": 8,
    "runs": [1, 18, 2, 4, 1, 4, 2, 4, 1, 4, 2, 4, 1, 4, 2, 4, 1, 18],
}


def _drawn(shirt: str, field: str = "green") -> Json:
    picture = Image.new("RGB", (400, 400), field)
    ImageDraw.Draw(picture).rectangle((100, 100, 299, 299), fill=shirt)
    out = io.BytesIO()
    picture.save(out, "PNG")
    data = base64.b64encode(out.getvalue()).decode()
    return {
        "media_type": "image/png",
        "data": data,
        "errors": [],
        "cut_off": [],
        "unfinished": False,
        "parts": PARTS,
    }


def _call(client: TestClient, rpc: Rpc, model: FakeOpenAI, submit: Json, *turns: Json) -> str:
    """One message in a chat in which the model draws each of `turns` (its call, the app's answer);
    the last call's result."""
    for number, turn in enumerate(turns):
        model.reply(ToolCall("DrawPicture", turn["call"], call_id=f"{submit['text']}-{number}"))
    model.reply("Done.")
    with mac_on_the_line(client) as mac:
        rpc.call("prompt.submit", submit)
        for turn in turns:
            if "drawn" in turn:
                mac.answer(mac.next_ask(), turn["drawn"])
        rpc.events_until_complete()
    said: str = result_item(model, f"{submit['text']}-{len(turns) - 1}")["output"]
    return said


def test_a_comment_on_a_part_reaches_the_model_and_what_it_moved_is_measured(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    first = {"call": {"html": PAGE, "finish": True}, "drawn": _drawn("blue")}
    submit = {"session_id": session_id, "text": "a boy in a field"}
    picture = json.loads(_call(client, rpc, fake_openai, submit, first))["file"]["id"]
    named = rpc.call("artifact.picture_parts", {"id": picture})["parts"]
    assert named == {**PARTS, "not_given": []}
    # Its page and parts are the picture's own: no file of theirs shows anywhere.
    assert len(rpc.call("artifact.list")["files"]) == 1

    comment = {"kind": "picture", "file_id": picture, "x": 0.5, "y": 0.4, "part": "T-shirt"}
    submit = {
        "session_id": session_id,
        "text": "T-shirt: red",
        "review_comments": [{**comment, "note": "red"}],
    }
    edits = [{"old_string": "blue", "new_string": "red"}]
    drawing = {"call": {"drawing": picture, "edits": edits}, "drawn": _drawn("red")}
    fake_openai.reply("Looks right.", when=lambda body: "input_image" in json.dumps(body))
    seen = json.loads(_call(client, rpc, fake_openai, submit, drawing))
    assert seen["changed"]["percent_of_each_part"] == {"T-shirt": 100}

    [*_, said] = [
        str(item["content"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "message" and item.get("role") == "user"
    ]
    assert f'target="picture" published_id="{picture}" drawn_in_code=yes part="T-shirt"' in said
    assert 'at="50% across, 40% down"' in said
    assert 'note: "red"' in said
    assert "keep all else in it as it is" in said


def test_a_draft_shows_as_the_picture_is_drawn(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    asked = {"session_id": session_id}
    assert rpc.call("artifact.picture_draft", asked)["draft"] is None
    fake_openai.reply("Looks right.", when=lambda body: "input_image" in json.dumps(body))
    draft = {"call": {"html": PAGE}, "drawn": _drawn("blue")}
    drawing = json.loads(_call(client, rpc, fake_openai, {**asked, "text": "a boy"}, draft))
    shown = rpc.call("artifact.picture_draft", asked)["draft"]
    assert shown["number"] == 1
    with Image.open(io.BytesIO(base64.b64decode(shown["jpeg"]))) as picture:
        assert picture.format == "JPEG"

    # Kept, it still shows until the app has read the picture itself; the next one starts at 1.
    kept = {"call": {"drawing": drawing["drawing"], "finish": True}, "drawn": _drawn("blue")}
    _call(client, rpc, fake_openai, {**asked, "text": "keep it"}, kept)
    assert rpc.call("artifact.picture_draft", asked)["draft"]["number"] == 1
    fake_openai.reply("Looks right.", when=lambda body: "input_image" in json.dumps(body))
    _call(client, rpc, fake_openai, {**asked, "text": "another boy"}, draft)
    another = rpc.call("artifact.picture_draft", asked)["draft"]
    assert another["number"] == 1
    # The app tells one job's drafts from the last one's, which a new change must not show.
    assert another["job"] != shown["job"]


def test_a_draft_left_behind_is_not_counted_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    asked = {"session_id": session_id}
    draft = {"call": {"html": PAGE}, "drawn": _drawn("blue")}
    for text in ("a boy", "try again"):
        fake_openai.reply("Looks right.", when=lambda body: "input_image" in json.dumps(body))
        _call(client, rpc, fake_openai, {**asked, "text": text}, draft)
        assert rpc.call("artifact.picture_draft", asked)["draft"]["number"] == 1


def test_a_picture_with_nothing_named_has_no_parts(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    plain = {key: value for key, value in _drawn("blue").items() if key != "parts"}
    turn = {"call": {"html": PAGE, "finish": True}, "drawn": plain}
    submit = {"session_id": session_id, "text": "a boy in a field"}
    picture = json.loads(_call(client, rpc, fake_openai, submit, turn))["file"]["id"]
    assert rpc.call("artifact.picture_parts", {"id": picture})["parts"] is None
