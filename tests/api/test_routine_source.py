"""Completed chat work read as evidence for a routine (`ReadRoutineSource`) through the
authenticated engine socket; what to gather fresh and how to present it goes into the routine's
instruction."""

import pytest
from fastapi.testclient import TestClient

from tests.api.routine_tool_calls import creates
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.waits import HANG_GUARD


def test_chat_can_read_its_completed_task_as_conversion_evidence(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Pipeline report: Acme is waiting for a quote.")
    rpc.submit(session, "Review the latest pipeline and give a report with risks and next steps.")
    source = rpc.call("task.list", {"session_id": session})["tasks"][0]
    fake_openai.reply(ToolCall("ReadRoutineSource", {"source_task_id": source["id"]}))
    fake_openai.reply("I can repeat this report. What time on Friday?")
    rpc.submit(session, "Make this report every Friday")
    assert "Pipeline report: Acme is waiting for a quote." in str(fake_openai.requests[-1])
    assert "conversion_evidence" in str(fake_openai.requests[-1])
    assert rpc.call("routine.list")["routines"] == []


def test_ambiguous_completed_work_requires_selection(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    import json

    session = rpc.call("session.create")["session_id"]
    for request, answer in [
        ("Make a pipeline report", "Pipeline report."),
        ("Make an account briefing", "Account briefing."),
    ]:
        fake_openai.reply(answer)
        rpc.submit(session, request)
    fake_openai.reply(ToolCall("ReadRoutineSource", {}))
    fake_openai.reply("Which report should I repeat?")
    rpc.submit(session, "Repeat that every week")
    outputs = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    ]
    assert outputs[-1]["requires_selection"] is True
    assert outputs[-1]["conversion_evidence"] is None
    assert {candidate["instruction"] for candidate in outputs[-1]["candidates"]} == {
        "Make a pipeline report",
        "Make an account briefing",
    }
    assert rpc.call("routine.list")["routines"] == []


def test_other_chat_cannot_be_used_as_conversion_source(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Private account result.")
    rpc.submit(session, "Review a private account")
    source = rpc.call("task.list", {"session_id": session})["tasks"][0]
    other = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("ReadRoutineSource", {"source_task_id": source["id"]}))
    fake_openai.reply("Choose work from this chat.")
    rpc.submit(other, "Repeat a report")
    request = str(fake_openai.requests[-1])
    assert "Choose a retained completed task from this chat." in request
    assert "Private account result." not in request


def test_conversion_evidence_keeps_the_account_and_verified_tool_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    import json

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_data import Mail

    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.mailbox("rep@example.com").add(
        Mail("t1", "Buyer <buyer@example.com>", "Pipeline", text="A fresh quote is needed.")
    )
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall("ReadEmailThread", {"account": "rep@example.com", "thread_id": "t1"})
    )
    fake_openai.reply("Buyer needs a quote.")
    rpc.submit(session, "Read the pipeline email in my work mailbox")
    source = rpc.call("task.list", {"session_id": session})["tasks"][0]
    fake_openai.reply(ToolCall("ReadRoutineSource", {"source_task_id": source["id"]}))
    fake_openai.reply("Should I check new email each Friday?")
    rpc.submit(session, "Repeat this on Fridays")
    output = next(
        json.loads(item["output"])
        for item in reversed(conversation(fake_openai.requests[-1]))
        if item.get("type") == "function_call_output"
    )
    step = output["conversion_evidence"]["tools"][0]
    assert step["name"] == "ReadEmailThread"
    assert step["succeeded"] is True
    assert step["source_choices"] == {"account": "rep@example.com"}
    assert "Read 1 message." in step["summary"]
    assert "thread_id" not in step["source_choices"]
    creates(
        fake_openai,
        {
            "name": "Fresh work mail",
            "prompt": (
                "Review my work pipeline mail. Each run, read new mail in rep@example.com. "
                "Present it as a short report."
            ),
            "schedule": "0 9 * * 5",
        },
    )
    fake_openai.reply("Saved.")
    rpc.submit(session, "Every Friday, use new mail")
    [routine] = rpc.call("routine.list")["routines"]
    fake_google.mailbox("rep@example.com").add(
        Mail("t2", "Buyer <buyer@example.com>", "New pipeline update", text="The deal closed.")
    )
    fake_openai.reply(ToolCall("SearchEmailThreads", {"query": "newer_than:7d"}))
    fake_openai.reply("New pipeline update reviewed.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    import time

    deadline = time.monotonic() + HANG_GUARD
    card: Json = {}
    while time.monotonic() < deadline:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] == "completed":
            break
        time.sleep(0.02)
    assert card["task"]["status"] == "completed"
    assert "New pipeline update" in str(fake_openai.requests[-1])
    assert fake_google.searches("rep@example.com")


def test_conversion_previews_are_bounded_and_do_not_grant_standing_file_access(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    import json

    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_cloud_computer.file("work/report.txt", b"Report fact. " * 700)
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("PublishFile", {"path": "work/report.txt"}))
    fake_openai.reply("Old report. " * 1500)
    rpc.submit(session, "Make this report file")
    source = rpc.call("task.list", {"session_id": session})["tasks"][0]
    cloud_reads = len(fake_cloud_computer.requests)
    fake_openai.reply(ToolCall("ReadRoutineSource", {"source_task_id": source["id"]}))
    fake_openai.reply("Which fresh sources should the next report use?")
    rpc.submit(session, "Repeat it weekly")
    evidence = next(
        json.loads(item["output"])["conversion_evidence"]
        for item in reversed(conversation(fake_openai.requests[-1]))
        if item.get("type") == "function_call_output"
    )
    assert len(evidence["result"]) <= 12000
    assert evidence["truncated"] is True
    assert evidence["files"][0]["name"] == "report.txt"
    assert len(evidence["files"][0]["content"]) == 4000
    assert evidence["files"][0]["truncated"] is True
    assert len(fake_cloud_computer.requests) == cloud_reads
    assert rpc.call("routine.list")["routines"] == []


@pytest.mark.parametrize("arguments", ["{broken", "[1]"])
def test_failed_malformed_tool_calls_do_not_block_completed_work_conversion(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: str
) -> None:
    import json

    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("ReadEmailThread", arguments))
    fake_openai.reply("The report is still useful.")
    rpc.submit(session, "Review pipeline")
    source = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert source["status"] == "completed"
    fake_openai.reply(ToolCall("ReadRoutineSource", {"source_task_id": source["id"]}))
    fake_openai.reply("Which sources should the next report use?")
    rpc.submit(session, "Repeat this every Friday")
    output = next(
        json.loads(item["output"])
        for item in reversed(conversation(fake_openai.requests[-1]))
        if item.get("type") == "function_call_output"
    )
    evidence = output["conversion_evidence"]
    assert evidence["result"] == "The report is still useful."
    assert evidence["tools"][0]["succeeded"] is False
    assert evidence["tools"][0]["source_choices"] == {}
