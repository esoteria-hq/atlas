"""A computerUse Subagent drives the browser of the task that started it, one at a time, with the
computerUse instructions: it reports a human step blocked, and never hands the user the screen
itself."""

import time

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.model_calls import at_rest
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.outside_words import outside_words
from tests.waits import HANG_GUARD, until

LABEL_NEVER_VALUE = "name the site/step and each field's visible label, never its value"
REFUSAL_AS_WRITTEN = (
    "If a tool refused, quote its reason as written, never a cause it didn't give, such as who "
    "filled a field or when."
)


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _start(prompt: str, call_id: str) -> ToolCall:
    return ToolCall(
        "Task",
        {"subagent_type": "computerUse", "description": "Acme's site", "prompt": prompt},
        call_id=call_id,
    )


def _settled(rpc: Rpc) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while not at_rest(listed):
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in listed]
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]
    return listed


def test_a_computeruse_subagent_drives_its_parents_browser_with_its_own_instructions(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page("https://acme.com", title="Acme", snapshot="[1]<h1 />Acme")
    fake_openai.reply(_start("Open acme.com and report its heading.", "start"), when=_parent)
    fake_openai.reply("Opening Acme's site.", when=_parent)
    fake_openai.reply(ToolCall("OpenUrl", {"url": "https://acme.com"}), when=_child)
    fake_openai.reply("Status: done\nThe heading is Acme.", when=_child)
    fake_openai.fallback_reply("The heading is Acme.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "What's the heading on acme.com?")
    listed = _settled(rpc)

    parent = next(task for task in listed if not task["parent_id"])
    browsed = [r for r in fake_cloud_computer.requests if r.path.startswith("/browser/")]
    assert browsed and {r.body["task_id"] for r in browsed} == {parent["id"]}
    told = next(body for body in fake_openai.requests if _child(body))
    assert prompt_sent(told).startswith("You are Atlas running as the computerUse Subagent.")
    for section in (
        "## Your cloud computer",
        "You drive the desktop and browser of the task that started you on your cloud computer",
        "## Browser and desktop",
        "use ClickElement with mode hold and hold_ms",
        "## Working fast",
        "Every tool call costs a model step of a few seconds",
        "## Workflow",
        "You can't talk to the user or hand off the screen.",
        "stop and say so clearly in your final report",
        "so the parent can take the next step",
        "You cannot call DraftExternalMessage.",
    ):
        assert section in prompt_sent(told), section
    assert "RequestTakeOver" not in prompt_sent(told)
    assert outside_words(prompt_sent(told)) == []
    assert "`Status: done`, `Status: partial` or `Status: blocked`" in prompt_sent(told)
    assert prompt_sent(told).count(LABEL_NEVER_VALUE) == 2, "a field's value can reach a report"
    assert "empty or filled" not in prompt_sent(told), "a report can't say a box is empty"
    assert REFUSAL_AS_WRITTEN in prompt_sent(told), "a report can guess a refusal's cause"
    names = {tool["name"] for tool in told["tools"]}
    assert {"OpenUrl", "ClickElement", "Shell"} <= names
    assert not names & {"WebSearch", "SearchEmailThreads", "EditCrmRecord", "RequestTakeOver"}


def test_a_computeruse_click_is_checked_against_its_parents_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page("https://acme.com", title="Acme", snapshot="[1]<button>Pricing")
    fake_openai.reply(_start("Open acme.com and click Pricing.", "start"), when=_parent)
    fake_openai.reply("Opening Acme's site.", when=_parent)
    fake_openai.reply(ToolCall("OpenUrl", {"url": "https://acme.com"}), when=_child)
    fake_openai.reply(ToolCall("ClickElement", {"ref": 1}), when=_child)
    fake_openai.reply("Status: done\nClicked Pricing.", when=_child)
    fake_openai.fallback_reply("Clicked it.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Click Pricing on acme.com")
    listed = _settled(rpc)

    parent = next(task for task in listed if not task["parent_id"])
    [evidence] = [r for r in fake_cloud_computer.requests if r.path == "/browser/evidence"]
    assert evidence.body["task_id"] == parent["id"]


def test_only_one_computeruse_subagent_works_in_a_tasks_browser_at_a_time(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    first = Hold()
    fake_openai.reply(
        _start("Open acme.com.", "one"), _start("Open globex.com.", "two"), when=_parent
    )
    fake_openai.reply("Opening the sites.", when=_parent)
    fake_openai.reply(first, "Status: done\nOpened.", when=_child)
    fake_openai.fallback_reply("Done.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Open Acme's and Globex's sites")

    refused = next(
        item["output"]
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == "two" and item["type"] == "function_call_output"
    )
    assert "already working in this task's browser" in refused
    assert len([t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]) == 1
    first.release()


@pytest.mark.usefixtures("helpers_hand_over")
def test_a_computeruse_sign_in_hands_the_user_the_parents_screen(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_openai.reply(_start("Read the signed-in account.", "start"), when=_parent)
    fake_openai.reply("Handed off.", when=_parent)
    fake_openai.reply(
        ToolCall("RequestTakeOver", {"reason": "Sign in to read your account"}), when=_child
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Read my account")
    deadline = time.monotonic() + HANG_GUARD
    child: Json = {}
    while not child or child["status"] != "waiting":
        assert time.monotonic() < deadline
        time.sleep(0.05)
        empty: Json = {}
        child = next((t for t in rpc.call("task.list")["tasks"] if t["parent_id"]), empty)
    parent = next(t for t in rpc.call("task.list")["tasks"] if not t["parent_id"])

    rpc.call("screen.take_over", {"session_id": child["session_id"], "task_id": child["id"]})

    [taken] = [r for r in fake_cloud_computer.requests if r.path == "/screen/take-over"]
    assert taken.body["task_id"] == parent["id"]
    fake_openai.reply("Status: done\nAccount read.", when=_child)
    fake_openai.fallback_reply("Your account is read.", when=_parent)
    rpc.call(
        "screen.hand_back",
        {"session_id": child["session_id"], "task_id": child["id"], "continue_session": True},
    )
    _settled(rpc)


def test_a_computeruse_subagent_lets_go_of_its_parents_browser_when_it_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page("https://acme.com", title="Acme", snapshot="[1]<h1 />Acme")
    told = Hold()
    fake_openai.reply(_start("Open acme.com and report its heading.", "start"), when=_parent)
    fake_openai.reply("Opening Acme's site.", when=_parent)
    fake_openai.reply(ToolCall("OpenUrl", {"url": "https://acme.com"}), when=_child)
    answered = Hold()
    fake_openai.reply(answered, "Status: done\nThe heading is Acme.", when=_child)
    fake_openai.reply(told, "The heading is Acme.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "What's the heading on acme.com?")
    answered.release()
    told.wait_reached()

    [release, *_] = until(
        lambda: [r for r in fake_cloud_computer.requests if r.path == "/browser/release"]
    )
    assert release.body["session_id"] == session
    told.release()
    _settled(rpc)


def test_a_computeruse_subagent_keeps_its_parents_browser_while_the_parent_runs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page("https://acme.com", title="Acme", snapshot="[1]<h1 />Acme")
    answering = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "Acme's site",
                "prompt": "Open acme.com and report its heading.",
                "run_in_background": False,
            },
            call_id="start",
        ),
        when=_parent,
    )
    fake_openai.reply(ToolCall("OpenUrl", {"url": "https://acme.com"}), when=_child)
    fake_openai.reply("Status: done\nThe heading is Acme.", when=_child)
    fake_openai.reply(answering, "The heading is Acme.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.call("prompt.submit", {"session_id": session, "text": "What's the heading on acme.com?"})
    answering.wait_reached()
    try:
        assert [r for r in fake_cloud_computer.requests if r.path == "/browser/release"] == []
    finally:
        answering.release()
    rpc.events_until_complete(session_id=session)
    _settled(rpc)
    [release] = [r for r in fake_cloud_computer.requests if r.path == "/browser/release"]
    assert release.body["session_id"] == session
