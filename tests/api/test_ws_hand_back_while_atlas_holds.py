"""A Hand back on a step the user never took the Screen for, Grok Bot's `EndGrokBotBoxHandoff`
(PR #166 `cards/CARD-PRESSES.md` 2.12): Skip, I'm done or closing the Screen ends the step and
resumes Atlas with that ending's words, and asks nothing of the cloud computer, whose own Hand
back would check a page Atlas never handed over. Once the user holds the Screen, their Hand back
goes to the cloud computer as before, its page check included. Its steps are a helper's own
hand-over, as a profile may keep one from before the chat alone asked (`helpers_hand_over`)."""

import json
import time

import pytest

from atlas.api.screen_control import HANDED_BACK, SKIPPED_AFTER_TAKING_IT
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.usefixtures("helpers_hand_over")

FILLED = (
    "This page contains filled credential or payment fields. "
    "Use Take over to handle private input, then explicitly Hand back."
)
# Grok Bot's Skip prompt (PR #166 `cards/CARD-PRESSES.md` 2.12), its box Atlas's screen.
# Grok Bot's Skip, with the look again after every way back between its two parts
# (`screen_control._LOOK_AGAIN`).
GROK_BOTS_SKIP = (
    "The user dismissed your request for the screen without doing the step you asked for. ",
    "Treat it as declined: do not assume the step happened, and do not immediately request the "
    "screen again for the same step. Continue the task without it if you can — skip the step or "
    "find another way. If the task cannot proceed without it, send the user a brief message "
    "saying what is blocked, then stop and wait for their reply.",
)


def _helper(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _chat(body: Json) -> bool:
    return not _helper(body) and not is_side_call(body)


def _waiting_helper(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    """A computerUse helper that asked the user to take over on a page holding a password Atlas
    didn't type, waiting for them; the page refuses the cloud computer's Hand back."""
    name_cloud_computer()
    task = ToolCall(
        "Task",
        {"subagent_type": "computerUse", "description": "Portal", "prompt": "Click Continue."},
        call_id="start",
    )
    fake_openai.reply(task, when=_chat)
    fake_openai.reply("A helper is on it.", when=_chat)
    fake_openai.reply(
        ToolCall("RequestTakeOver", {"instruction": "Click Continue on the portal page."}),
        when=_helper,
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Click Continue on the portal page")
    deadline = time.monotonic() + HANG_GUARD
    helper: Json = {}
    while helper.get("status") != "waiting":
        assert time.monotonic() < deadline, helper
        time.sleep(0.05)
        listed: list[Json] = rpc.call("task.list")["tasks"]
        helper = next((t for t in listed if t["parent_id"]), helper)
    return helper


def _chat_session(rpc: Rpc) -> str:
    """The chat whose Screen the helper uses, which keeps the step's hand-over and ending."""
    return next(t for t in rpc.call("task.list")["tasks"] if not t["parent_id"])["session_id"]


def _hand_back(helper: Json, ending: str) -> Json:
    return {
        "session_id": helper["session_id"],
        "task_id": helper["id"],
        "continue_session": True,
        "ending": ending,
        "ask": helper["id"],
    }


def _told_the_helper(fake_openai: FakeOpenAI, words: str) -> bool:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if any(
            _helper(r) and words in json.dumps(r, ensure_ascii=False) for r in fake_openai.requests
        ):
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("ending", ["skipped", "done", "closed"])
def test_a_hand_back_the_user_never_took_the_screen_for_ends_the_step_without_the_computer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, ending: str
) -> None:
    helper = _waiting_helper(fake_openai, rpc)
    fake_cloud_computer.refuse_next("/screen/hand-back", 409, FILLED, fields="filled")
    fake_openai.reply("Status: blocked\nThe user declined the step.", when=_helper)
    fake_openai.fallback_reply("The helper couldn't click Continue.", when=_chat)

    handed = rpc.call("screen.hand_back", _hand_back(helper, ending))

    endings = rpc.call("screen.endings", {"session_id": _chat_session(rpc)})["endings"]
    assert handed["continuation"] == "queued", handed
    assert {"ask": helper["id"], "ending": ending} in endings, endings
    assert not [r for r in fake_cloud_computer.requests if r.path == "/screen/hand-back"], (
        "a Hand back with Atlas holding the Screen asked the cloud computer to check the page"
    )
    assert _told_the_helper(fake_openai, HANDED_BACK[ending][:60]), (
        f"the helper wasn't resumed with the {ending} words"
    )


def test_a_skip_resumes_atlas_with_grok_bots_declined_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    helper = _waiting_helper(fake_openai, rpc)
    fake_openai.reply("Status: blocked\nThe user declined the step.", when=_helper)
    fake_openai.fallback_reply("The helper couldn't click Continue.", when=_chat)

    rpc.call("screen.hand_back", _hand_back(helper, "skipped"))

    assert all(_told_the_helper(fake_openai, part) for part in GROK_BOTS_SKIP), (
        "the Skip's words aren't Grok Bot's"
    )


@pytest.mark.parametrize("ending", ["done", "closed"])
def test_once_the_user_holds_the_screen_their_hand_back_still_has_the_page_checked(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, ending: str
) -> None:
    helper = _waiting_helper(fake_openai, rpc)
    rpc.call("screen.take_over", {"session_id": helper["session_id"], "task_id": helper["id"]})
    fake_cloud_computer.refuse_next("/screen/hand-back", 409, FILLED, fields="filled")

    with pytest.raises(RpcError) as refused:
        rpc.call("screen.hand_back", _hand_back(helper, ending))

    assert refused.value.message == FILLED, "the user was shown words meant for the model"
    [handed] = [r for r in fake_cloud_computer.requests if r.path == "/screen/hand-back"]
    assert not handed.body.get("declined"), handed.body
    assert rpc.call("screen.state", {"session_id": _chat_session(rpc)})["holder"] == "rep"


def test_a_skip_after_the_user_took_the_screen_gives_it_back_unchecked_and_resumes_atlas(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    """Grok Bot's Skip ends the hand-over and checks no page, whoever holds the screen."""
    helper = _waiting_helper(fake_openai, rpc)
    rpc.call("screen.take_over", {"session_id": helper["session_id"], "task_id": helper["id"]})
    fake_openai.reply("Status: blocked\nThe user declined the step.", when=_helper)
    fake_openai.fallback_reply("The helper couldn't click Continue.", when=_chat)

    handed = rpc.call("screen.hand_back", _hand_back(helper, "skipped"))

    [request] = [r for r in fake_cloud_computer.requests if r.path == "/screen/hand-back"]
    assert request.body.get("declined") is True, request.body
    assert handed["continuation"] == "queued", handed
    assert rpc.call("screen.state", {"session_id": _chat_session(rpc)})["holder"] == "atlas"
    assert _told_the_helper(fake_openai, SKIPPED_AFTER_TAKING_IT), (
        "the helper wasn't told they took it"
    )
