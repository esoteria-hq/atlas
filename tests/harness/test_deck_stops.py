"""A new deck's builder is briefed only past the storyboard the user answered, as the `slides`
skill's stops say: told "go ahead, your own style", the chat briefed its builder "do NOT stop for
template or storyboard approval" (PR #262's third run). Only the user's own words ask for one
shot, so a brief that skips the stop quotes them."""

import json
from collections.abc import Mapping

from atlas.harness.deck_stops import unapproved_build
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message, ToolCall

_ids = iter(range(1, 1000))

BUILD = "Read the `slides-executor` skill.\n\nworkflow: new-plain\nphase: build\ngroup: g1"
STORYBOARD = "Read the `slides-executor` skill.\n\nworkflow: new-plain\nphase: storyboard"


def _user(words: str, *, atlas: bool = False) -> Message:
    return Message("user", words, display_metadata=DisplayMetadata(from_atlas=atlas))


def _called(name: str, args: Mapping[str, object], result: Mapping[str, object]) -> list[Message]:
    call = ToolCall(f"call_{next(_ids)}", name, json.dumps(args))
    return [
        Message("assistant", "", tool_calls=[call]),
        Message("tool", json.dumps(result), tool_call_id=call.call_id, tool_name=name),
    ]


def _task(prompt: str) -> list[Message]:
    brief = {"subagent_type": "knowledgeWork", "description": "Deck", "prompt": prompt}
    return _called("Task", brief, {"subagent_id": "c1", "status": "running"})


def _sent(content: str) -> list[Message]:
    return _called("SendToUser", {"content": content}, {"sent": True})


ASKED = [_user("Make me a four-slide Q4 pipeline deck"), *_sent("Here's the outline.")]


def test_a_build_with_no_storyboard_is_refused() -> None:
    history = [*ASKED, _user("Go ahead, your own style")]

    refused = unapproved_build(BUILD, history)

    assert refused is not None and "storyboard" in refused


def test_a_build_after_the_storyboard_the_user_answered_goes() -> None:
    history = [
        *ASKED,
        _user("Go ahead, your own style"),
        *_task(STORYBOARD),
        *_sent("Here's the storyboard. Does the plan work?"),
        _user("Yes, write the slides"),
    ]

    assert unapproved_build(BUILD, history) is None


def test_a_build_right_after_the_storyboard_returned_is_refused() -> None:
    # The storyboard's report wakes the chat as Atlas's own words, not the user's answer.
    history = [
        *ASKED,
        _user("Go ahead, your own style"),
        *_task(STORYBOARD),
        _user("[The storyboard Subagent finished.]", atlas=True),
        *_sent("Here's the storyboard."),
    ]

    assert unapproved_build(BUILD, history) is not None


def test_one_shot_goes_only_on_the_users_own_words() -> None:
    history = [_user("Just make it, don't ask me anything"), *_sent("On it.")]
    quoted = BUILD + '\none shot: "just make it, don\'t ask me anything"'
    made_up = BUILD + '\none shot: "go ahead without stops"'

    assert unapproved_build(quoted, history) is None
    assert unapproved_build(made_up, history) is not None


def test_briefs_with_no_stop_to_pass_go() -> None:
    edit = "workflow: edit\nphase: build\ngroup: g1"
    template_build = "Workflow: new-template. Phase: build, covering all three slides."

    assert unapproved_build(STORYBOARD, ASKED) is None
    assert unapproved_build(edit, ASKED) is None
    assert unapproved_build("Research Acme's last quarter.", ASKED) is None
    assert unapproved_build(template_build, ASKED) is not None


def test_a_brief_is_read_by_its_labelled_phase_not_a_word_before_it() -> None:
    # "follow it for this phase. Build with WriteDocument." read as phase build, and a storyboard
    # brief was refused (live run, 2026-11-10).
    storyboard = (
        "Read the `slides-executor` skill first and follow it for this phase. Build with "
        "WriteDocument.\n\nWORKFLOW: new-plain\nPHASE: storyboard\nDECK FILE NAME: q4-wins.pptx"
    )
    build = "The workflow. New-plain decks are built here.\n\nworkflow: new-plain\nphase: build"

    assert unapproved_build(storyboard, ASKED) is None
    assert unapproved_build(build, [*ASKED, _user("Go ahead")]) is not None
