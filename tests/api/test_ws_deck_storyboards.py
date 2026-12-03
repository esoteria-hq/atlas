"""A storyboard stays a plan through checks, edits, delivery and approval."""

import json
from contextlib import closing

import pytest

from atlas.store import document_sources, published_files
from atlas.store.db import connect
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Json, Rpc
from tests.api.tool_results import result_item
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call, is_vision_call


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


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def _sent(events: list[Json]) -> list[str]:
    return [event["payload"]["content"] for event in events if event["type"] == "message.sent"]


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
