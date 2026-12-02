"""A deck's files as the deck workflow makes them: a template the user sent is looked at, never
published as a file Atlas made that another chat finds; a storyboard stays one through its checks
and rebuilds and never goes to the user's drive; a deck saved before decks kept their start file
still rebuilds on its own look; and a file sent whose checks failed tells Atlas to tell the user
what is left (PR #262's re-review)."""

import base64
import hashlib
import io
import json
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.harness.undelivered_reply import UNFINISHED_UNSAID
from atlas.store import document_sources, published_files
from atlas.store.db import connect
from tests.api.message_uploads import upload
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_results import result_item
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call, is_vision_call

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


def _looks_pass_storyboards_only(fake_openai: FakeOpenAI) -> None:
    """A look passes a slide asked about as a storyboard's and fails any other for its plan
    text, as the look failed the storyboard the user approved."""

    def as_storyboard(body: Json) -> bool:
        return is_vision_call(body) and "storyboard slide" in json.dumps(body)

    def as_deck(body: Json) -> bool:
        return is_vision_call(body) and "storyboard slide" not in json.dumps(body)

    fake_openai.fallback_reply('{"passed": true, "reason": "A plan."}', when=as_storyboard)
    fake_openai.fallback_reply(
        '{"passed": false, "reason": "Template text left: plan lines."}', when=as_deck
    )


STORYBOARD: Json = {
    "name": "recap.pptx",
    "source": {"skill": "pptx", "file_path": "templates/light.pptx"},
    "storyboard": True,
    "slides": [
        {
            "layout": "Two Content",
            "title": "Deals",
            "body": ["What moved this week"],
            "table": [["Table: deals by stage"]],
        }
    ],
}


def test_a_storyboard_stays_one_through_its_checks_and_rebuilds(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _looks_pass_storyboards_only(fake_openai)
    made = run_tool(fake_openai, rpc, "WriteDocument", STORYBOARD).result
    checked = run_tool(fake_openai, rpc, "CheckDocument", {"id": made["file"]["id"]}).result
    rebuilt = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "mode": "edit",
            "source": {"published_id": made["file"]["id"]},
            "replacements": {"What moved": "What changed"},
        },
    ).result

    assert made["verification"]["layout"] == "passed", made
    assert checked["verification"]["layout"] == "passed", checked
    assert rebuilt["verification"]["layout"] == "passed", rebuilt


def test_a_storyboard_never_goes_to_the_users_drive(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    refused = run_tool(
        fake_openai, rpc, "WriteDocument", {**STORYBOARD, "save_to_drive": True}
    ).result

    assert "storyboard" in refused["error"], refused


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


def test_a_file_sent_whose_checks_failed_tells_atlas_to_tell_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The builder delivered a slide its look failed, and the chat sent it with no word on what
    # was left: the user saw only the card's "Unfinished" (PR #262's run).
    def attach(_: Json) -> Json:
        with closing(connect()) as database:
            [made] = [f for f in published_files.list_files(database) if f.name == "wins.pptx"]
        return {"type": "attachment", "url": made.id}

    fake_openai.fallback_reply(
        '{"passed": false, "reason": "The table\'s header row is an empty band."}',
        when=is_vision_call,
    )
    deck = {"name": "wins.pptx", "slides": [{"title": "Wins", "body": ["14 new logos"]}]}
    fake_openai.reply(ToolCall("WriteDocument", deck, call_id="write"))
    fake_openai.reply(ToolCall("SendToUser", attach, call_id="send"))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make the wins deck")

    sent = json.loads(result_item(fake_openai, "send")["output"])

    assert sent["sent"] is True, sent
    assert "Slide 1: The table's header row is an empty band." in sent["message"]
    assert "tell the user" in sent["message"]


def _a_failed_deck(fake_openai: FakeOpenAI) -> Json:
    """A deck whose look fails its one slide, as WriteDocument writes it."""
    fake_openai.fallback_reply(
        '{"passed": false, "reason": "The table\'s header row is an empty band."}',
        when=is_vision_call,
    )
    return {"name": "wins.pptx", "slides": [{"title": "Wins", "body": ["14 new logos"]}]}


def _attach_the_deck(_: Json) -> Json:
    with closing(connect()) as database:
        [made] = [f for f in published_files.list_files(database) if f.name == "wins.pptx"]
    return {"type": "attachment", "url": made.id}


def _sent(events: list[Json]) -> list[str]:
    return [event["payload"]["content"] for event in events if event["type"] == "message.sent"]


def _chat(body: Json) -> bool:
    return not is_side_call(body)


TOLD = "Slide 1 still has an empty header band on its table. Want me to fix it?"


def test_a_turn_that_ends_after_an_unfinished_deck_is_told_to_say_what_is_left(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Told by the send's result, the chat still ended on the attachment, and the user saw only
    # "Unfinished: its checks failed" (PR #262's third run, 2 of 2).
    deck = _a_failed_deck(fake_openai)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Writing the deck now."}), when=_chat)
    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", _attach_the_deck), when=_chat)
    fake_openai.reply("", when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": TOLD, "end_turn": True}), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make the wins deck")

    calls = [json.dumps(b["input"]) for b in fake_openai.requests if _chat(b)]
    assert [UNFINISHED_UNSAID in call for call in calls] == [False, False, False, False, True]
    assert (
        "Slide 1: The table's header row is an empty band."
        in calls[-1].split(UNFINISHED_UNSAID)[-1]
    )
    assert _sent(events)[-1] == TOLD


def test_an_unfinished_deck_sent_with_end_turn_does_not_end_the_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    deck = _a_failed_deck(fake_openai)

    def attach_and_end(body: Json) -> Json:
        return {**_attach_the_deck(body), "end_turn": True}

    fake_openai.reply(ToolCall("SendToUser", {"content": "Writing the deck now."}), when=_chat)
    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", attach_and_end, call_id="send"), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": TOLD, "end_turn": True}), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make the wins deck")
    sent = json.loads(result_item(fake_openai, "send")["output"])

    assert "turn" not in sent, sent
    assert _sent(events)[-1] == TOLD


def test_a_turn_that_said_what_is_left_ends_as_it_chose(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    deck = _a_failed_deck(fake_openai)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Writing the deck now."}), when=_chat)
    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", _attach_the_deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": TOLD}), when=_chat)
    fake_openai.reply("", when=_chat)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make the wins deck")

    told = [UNFINISHED_UNSAID in json.dumps(b["input"]) for b in fake_openai.requests if _chat(b)]
    assert told == [False] * 5


def test_the_chat_hears_a_decks_first_step_before_it_loads_slides(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The chat's first message names its first step, sent before any skill loads; asked for a
    # deck it said "Building the four-slide deck now", though a deck starts with an outline the
    # user approves (PR #262's third run, 2 of 2).
    fake_openai.reply("Ready.", when=_chat)
    rpc.submit(rpc.call("session.create")["session_id"], "Make me a four-slide Q4 pipeline deck")

    [line] = [
        line
        for line in skill_list(prompt_sent(fake_openai.requests[-1])).splitlines()
        if line.startswith("- slides:")
    ]

    assert "your first message says the outline comes first" in line
    assert "never that you are building the deck" in line


def test_a_chat_cant_brief_a_new_decks_build_past_an_unanswered_storyboard(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Told "go ahead, your own style", the chat briefed its builder "do NOT stop for template or
    # storyboard approval" (PR #262's third run).
    brief = {
        "subagent_type": "knowledgeWork",
        "description": "Q4 pipeline deck build",
        "prompt": "Read the `slides-executor` skill.\n\nWORKFLOW: new-plain. Phase: build. The "
        "user said go ahead, your own style, so do NOT stop for storyboard approval.",
    }
    fake_openai.reply(ToolCall("SendToUser", {"content": "Building it now."}), when=_chat)
    fake_openai.reply(ToolCall("Task", brief, call_id="build"), when=_chat)
    fake_openai.reply("", when=_chat)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Go ahead, your own style")

    refused = json.loads(result_item(fake_openai, "build")["output"])

    assert "storyboard" in refused["error"], refused
    assert "subagent_id" not in refused


def test_a_storyboard_sent_is_named_a_plan_and_never_ends_the_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A one-shot, one-slide deck went to the user as its storyboard, its plan text standing for the
    # deck (PR #262's run): sent, a storyboard says it is the plan, and the turn goes on.
    _looks_pass_storyboards_only(fake_openai)

    def attach_and_end(_: Json) -> Json:
        with closing(connect()) as database:
            [made] = [f for f in published_files.list_files(database) if f.name == "recap.pptx"]
        return {"type": "attachment", "url": made.id, "end_turn": True}

    asked = "That's the plan of the deck. Does it work?"
    fake_openai.reply(ToolCall("WriteDocument", STORYBOARD), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", attach_and_end, call_id="send"), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": asked, "end_turn": True}), when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make the recap deck")
    sent = json.loads(result_item(fake_openai, "send")["output"])

    assert sent["sent"] is True, sent
    assert "turn" not in sent, sent
    assert "recap.pptx is the deck's storyboard" in sent["storyboard"], sent
    assert _sent(events)[-1] == asked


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


def test_a_storyboard_inspected_for_its_layouts_is_never_failed_for_bracketed_plan_lines(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The deck's builder inspects the storyboard with WriteDocument to read its layouts (run
    # 2026-11-10-09-20-57-14407); its plan lines may name what goes there in brackets.
    _looks_pass_storyboards_only(fake_openai)
    planned = {
        **STORYBOARD,
        "slides": [{"title": "Deals", "body": ["[Photo: the bottle on a shelf]"]}],
    }
    made = run_tool(fake_openai, rpc, "WriteDocument", planned).result
    inspected = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "inspect-recap.pptx",
            "mode": "inspect",
            "source": {"published_id": made["file"]["id"]},
        },
    ).result

    assert made["verification"]["warnings"] == [], made
    assert inspected["verification"]["warnings"] == [], inspected
    assert inspected["verification"]["layout"] == "passed", inspected


@pytest.mark.usefixtures("pages_look_fine")
def test_a_storyboard_sent_is_never_a_document_or_a_made_file_only_the_deck_is(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Sent, the plan was recorded as delivered: Documents listed it until the deck replaced it,
    # and forever when the user never approved it. A plan is a step of the work, never listed;
    # the chat's card still shows it, named a plan.
    def attach(storyboard: bool):
        def attaching(_: Json) -> Json:
            with closing(connect()) as database:
                made = next(
                    f
                    for f in published_files.list_files(database)
                    if f.name == "recap.pptx"
                    and bool((document_sources.of(database, f.id) or {}).get("storyboard"))
                    == storyboard
                )
            return {"type": "attachment", "url": made.id, "end_turn": True}

        return attaching

    deck = {**STORYBOARD, "storyboard": False, "slides": [{"title": "Deals", "body": ["9 won"]}]}
    fake_openai.reply(ToolCall("WriteDocument", STORYBOARD), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", attach(True)), when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Does it work?", "end_turn": True}), when=_chat
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make the recap deck")

    def listed() -> tuple[list[str], list[str]]:
        documents = [d["id"] for d in rpc.call("document.list")["documents"]]
        made = [
            r["id"] for r in rpc.call("trail.list", {})["records"] if r["id"].startswith("file:")
        ]
        return documents, made

    [plan] = rpc.call("artifact.list", {"session_id": session})["files"]
    assert plan["storyboard"] is True, plan
    assert listed() == ([], [])

    fake_openai.reply(ToolCall("WriteDocument", deck), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", attach(False)), when=_chat)
    rpc.submit(session, "Plan works, go")

    files = rpc.call("artifact.list", {"session_id": session})["files"]
    [finished] = [f for f in files if not f["storyboard"]]
    assert listed() == ([finished["id"]], [f"file:{finished['id']}"])
