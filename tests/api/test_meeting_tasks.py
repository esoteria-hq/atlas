"""Meeting page questions share durable task admission, authority and cost tracking."""

import time

from tests.api.meeting_questions import ask_about_meeting
from tests.api.rpc import Json, Rpc
from tests.api.test_meeting_recordings import register
from tests.api.test_ws_notifications import stalls
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def test_meeting_answer_resumes_the_same_question_task(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, meeting_id = register(rpc)
    fake_openai.reply(
        "Which year?",
        ask("Which year?", ["2026", "2027"]),
    )
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "Analyze this renewal"})
    waiting = rpc.call("task.list")["tasks"][0]
    assert waiting["wait_reason"] == "answer"
    fake_openai.reply("The 2027 renewal is annual.")
    answer = ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "2027"})
    listed = rpc.call("task.list")["tasks"]
    assert len(listed) == 1
    assert listed[0]["id"] == waiting["id"]
    assert listed[0]["status"] == "completed"
    assert answer["text"] == "The 2027 renewal is annual."
    assert (
        rpc.call("meeting.history", {"meeting_id": meeting_id})["session_id"]
        == waiting["session_id"]
    )


def test_meeting_followup_can_redirect_work_without_handing_back_the_private_screen(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.cloud_computers import name_cloud_computer
    from tests.api.tool_runs import in_computer_use
    from tests.fakes.side_calls import is_side_call

    name_cloud_computer()
    _, meeting_id = register(rpc)

    def asked(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    start = {
        "subagent_type": "computerUse",
        "description": "The call's portal",
        "prompt": "Read the portal for this call.",
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start), when=asked)
    fake_openai.reply("Status: blocked\nThe portal asks for a sign-in.", when=in_computer_use)
    fake_openai.reply(ToolCall("RequestTakeOver", {"reason": "Sign in"}), when=asked)
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "Read the portal for this call"})
    deadline = time.monotonic() + HANG_GUARD
    while not any(t["wait_reason"] == "sign-in" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    fake_openai.reply("I'll work from the meeting notes instead.", when=asked)
    answer = ask_about_meeting(
        rpc, {"meeting_id": meeting_id, "text": "Use the meeting notes instead"}
    )
    # The follow-up carries the meeting's own task on; no new one, and the Screen stays the user's.
    assert len([t for t in rpc.call("task.list")["tasks"] if not t["parent_id"]]) == 1
    assert answer["text"] == "I'll work from the meeting notes instead."


def test_retired_dollar_caps_do_not_block_a_meeting_question(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas import paths

    _, meeting_id = register(rpc)
    paths.config_file().write_text(
        "execution:\n  task_usd: 0.000001\n  profile_day_usd: 0.000001\n"
    )
    fake_openai.reply("The renewal is annual.")

    answer = ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "Research this call"})

    assert answer["text"] == "The renewal is annual."
    assert rpc.call("task.list")["tasks"][0]["status"] == "completed"


def test_meeting_notice_opens_the_meeting_instead_of_a_hidden_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, meeting_id = register(rpc)
    stalls(fake_openai)
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "Research this call"})
    notice = rpc.call("notification.claim", {"device_id": "mac"})["notifications"][0]
    assert notice["meeting_id"] == meeting_id
    assert (
        notice["session_id"]
        == rpc.call("meeting.history", {"meeting_id": meeting_id})["session_id"]
    )


def test_viewed_meeting_suppresses_its_task_notice(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, meeting_id = register(rpc)
    stalls(fake_openai)
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "Research this call"})
    assert (
        rpc.call("notification.claim", {"device_id": "mac", "viewing_meeting_id": meeting_id})[
            "notifications"
        ]
        == []
    )
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []


def test_meeting_acknowledges_before_progress_and_stop_remains_responsive(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.fakes.fake_openai import Hold

    _, meeting_id = register(rpc)
    hold = Hold()
    fake_openai.reply(hold, "Long research result.")
    request_id = rpc.send("meeting.ask", {"meeting_id": meeting_id, "text": "Research overnight"})
    try:
        frame = rpc.frame()
        assert frame.get("id") == request_id
        accepted = frame["result"]
        assert accepted["status"] == "streaming"
        hold.wait_reached()
        assert rpc.call("task.stop", {"task_id": accepted["task_id"]})["accepted"]
        rpc.events_until_complete()
        task = rpc.call("task.list", {"session_id": accepted["session_id"]})["tasks"][0]
        assert task["status"] == "stopped"
    finally:
        hold.release()
