"""Deck templates stay private, and a deck keeps its source and checks through edits."""

import base64
import hashlib
import io
import json
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.store import document_sources, published_files
from atlas.store.db import connect
from tests.api.message_uploads import upload
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_results import result_item
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_vision_call

TEMPLATES = Path(__file__).resolve().parents[2] / "skills/pptx/templates"


PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def test_a_template_looked_at_is_never_a_file_another_chat_finds(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Inspected, the user's template was published as a file Atlas made, which SearchPublishedFiles
    # and CheckDocument then read from any other chat (seen live).
    template = (TEMPLATES / "dark.pptx").read_bytes()
    first = rpc.call("session.create")["session_id"]
    sent = upload(rpc, first, "brand-template.pptx", template, PPTX, chunk=1 << 16)
    inspect = {
        "name": "brand-template.pptx",
        "mode": "inspect",
        "source": {"message_file_id": sent},
    }
    fake_openai.reply(ToolCall("WriteDocument", inspect, call_id="inspect"))
    fake_openai.reply("Looked.")
    send(rpc, first, "Here's our template", [sent])

    looked = json.loads(result_item(fake_openai, "inspect")["output"])
    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {"query": "template"}).result

    assert "Title Slide" in [layout["name"] for layout in looked.get("layouts", [])], looked
    assert "file" not in looked
    assert found["files"] == [], found
    with closing(connect()) as database:
        digests = {file.digest for file in published_files.list_files(database)}
    assert hashlib.sha256(template).hexdigest() not in digests


def _master(content: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        return package.read("ppt/slideMasters/slideMaster1.xml")


@pytest.mark.usefixtures("pages_look_fine")
def test_a_deck_saved_before_decks_kept_their_start_rebuilds_on_its_own_look(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A deck saved before its start file was kept, with the font size every file kept then:
    # an edit rebuilt it on the blank deck, or refused the font size a deck can't take.
    def read(result: dict[str, Any]) -> bytes:
        return base64.b64decode(rpc.call("artifact.read", {"id": result["file"]["id"]})["data"])

    slide = {
        "layout": "Two Content",
        "title": "Where",
        "body": ["Acme"],
        "placeholders": [["Globex"]],
    }
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "source": {"skill": "pptx", "file_path": "templates/dark.pptx"},
            "slides": [slide],
        },
    ).result
    with closing(connect()) as database:
        document_sources.keep(
            database, made["file"]["id"], {"title": "", "slides": [slide], "font_size": 12}
        )
        database.commit()

    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "mode": "edit",
            "source": {"published_id": made["file"]["id"]},
            "replacements": {"Globex": "Globex signed"},
        },
    ).result

    assert "file" in edited, edited
    assert _master(read(edited)) == _master(read(made))


def test_a_check_question_never_replaces_a_decks_own_checks(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A question about slide 2 failed slides 1 and 3 and was saved as the deck's checks, so the
    # correct deck went to the user marked Unfinished (PR #262's third run).
    def asked_a_question(body: Json) -> bool:
        return is_vision_call(body) and "Is slide 2" in json.dumps(body)

    fake_openai.fallback_reply('{"passed": true, "reason": "Fine."}', when=is_vision_call)
    fake_openai.fallback_reply(
        '{"passed": false, "reason": "There is no chart here."}', when=asked_a_question
    )
    deck = {
        "name": "wins.pptx",
        "slides": [{"title": "Wins", "body": ["14 new logos"]}, {"title": "Next", "body": ["Q1"]}],
    }

    def made_id() -> str:
        with closing(connect()) as database:
            [made] = [f for f in published_files.list_files(database) if f.name == "wins.pptx"]
        return made.id

    def question(_: Json) -> Json:
        return {"id": made_id(), "question": "Is slide 2's chart readable?"}

    def attach(_: Json) -> Json:
        return {"type": "attachment", "url": made_id()}

    fake_openai.reply(ToolCall("WriteDocument", deck, call_id="write"))
    fake_openai.reply(ToolCall("CheckDocument", question, call_id="ask"))
    fake_openai.reply(ToolCall("SendToUser", attach, call_id="send"))
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make the wins deck")
    made = json.loads(result_item(fake_openai, "write")["output"])
    asked = json.loads(result_item(fake_openai, "ask")["output"])
    sent = json.loads(result_item(fake_openai, "send")["output"])

    assert made["verification"]["layout"] == "passed", made
    assert asked["verification"]["layout"] == "failed", asked
    assert sent == {"sent": True}, sent


@pytest.mark.usefixtures("pages_look_fine")
def test_a_deck_with_placeholder_text_left_is_unfinished_though_its_look_passed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # PR #276's real-app run: the last slide kept "[quantities]" placeholders, its look passed it,
    # and the deck went out as finished.
    deck = {
        "name": "order.pptx",
        "slides": [
            {"title": "Order for Acme", "body": ["Two pallets, March"], "notes": "Source: [1]"},
            {"title": "Pricing", "table": [["Item", "Qty"], ["Bottle", "[quantities]"]]},
        ],
    }

    made = run_tool(fake_openai, rpc, "WriteDocument", deck).result
    checked = run_tool(fake_openai, rpc, "CheckDocument", {"id": made["file"]["id"]}).result
    fixed = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "order.pptx",
            "mode": "edit",
            "source": {"published_id": made["file"]["id"]},
            "replacements": {"[quantities]": "400"},
        },
    ).result

    said = "Slide 2: placeholder text left: [quantities]"
    assert made["verification"]["warnings"] == [said], made
    assert "Not finished" in made["message"], made
    assert checked["verification"]["warnings"] == [said], checked
    assert fixed["verification"]["warnings"] == [], fixed
    assert "Not finished" not in fixed["message"], fixed
