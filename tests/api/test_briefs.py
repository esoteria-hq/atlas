"""Brief delivery through authenticated engine calls and retained documents."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.loop_passes import brief_passes
from tests.api.rpc import Rpc
from tests.api.test_ws_notifications import stalls
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent
from tests.waits import HANG_GUARD, until


def test_default_brief_skills_load_without_optional_connectors(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for name in ("morning-brief", "meeting-brief", "meeting-write-up"):
        loaded = run_tool(fake_openai, rpc, "Skill", {"name": name})
        assert loaded.result.get("id") == "bundled:" + name
        assert "Source" in loaded.result["content"]


def test_personal_brief_replaces_default_in_live_index_and_reset_restores_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    import base64

    content = (
        "---\nname: morning-brief\ndescription: CRM-only morning\nsources: "
        "[crm]\n---\nUse CRM only; never Slack."
    )
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "morning-brief"})
    assert loaded.result["content"] == "Use CRM only; never Slack."
    found = run_tool(fake_openai, rpc, "Skill", {"query": "morning brief"}).result
    assert "- morning-brief: CRM-only morning" in found["matches"].splitlines()
    assert "bundled:morning-brief" not in found["matches"]
    assert rpc.call("skill.read", {"id": "bundled:morning-brief"})["content"] != content
    rpc.call("skill.remove", {"id": identity})
    assert (
        run_tool(fake_openai, rpc, "Skill", {"name": "morning-brief"}).result["id"]
        == "bundled:morning-brief"
    )


def test_on_demand_morning_is_retained_and_can_be_read(rpc: Rpc, fake_openai: FakeOpenAI) -> None:

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        "# First move\nCall Acme about their decision.\n\n# Coverage\nNo mailbox is connected."
    )
    run = rpc.call("brief.generate", {"kind": "morning"})
    assert run["task_id"]
    documents: list[dict[str, Any]] = until(lambda: rpc.call("document.list")["documents"])
    assert len(documents) == 1
    assert documents[0]["kind"] == "morning"
    assert documents[0]["for_date"] == "2026-10-09"
    opened = rpc.call("document.get", {"id": documents[0]["id"]})["document"]
    assert "Call Acme" in opened["body"]
    assert opened["skill_id"] == "bundled:morning-brief"
    stamp = rpc.call("document.read", {"id": opened["id"]})["read_at"]
    assert stamp
    assert rpc.call("document.list")["documents"][0]["read_at"] == stamp


def test_a_documents_preview_line_reads_as_words_not_markdown(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(
        "# Morning brief\n**As of 12:44 IST**, [Acme](https://acme.com) waits on `pricing`."
    )
    rpc.call("brief.generate", {"kind": "morning"})

    (document,) = wait_documents(rpc, 1)

    assert document["preview"] == "As of 12:44 IST, Acme waits on pricing."


def wait_documents(rpc: Rpc, count: int) -> list[dict[str, Any]]:
    import time

    end = time.monotonic() + HANG_GUARD
    documents: list[dict[str, Any]] = []
    while time.monotonic() < end:
        documents = rpc.call("document.list")["documents"]
        if len(documents) >= count:
            return documents
        time.sleep(0.05)
    raise AssertionError(f"Expected {count} documents, got {documents}")


def test_morning_runs_once_at_rep_local_time_and_obeys_its_switch(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    settings = rpc.call("brief.settings")
    assert settings["morning_time"] == "06:00"
    clock.now = datetime(2026, 10, 10, 0, 29, tzinfo=UTC)
    assert rpc.call("document.list")["documents"] == []
    fake_openai.reply("Morning on October 10.")
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    docs = wait_documents(rpc, 1)
    assert docs[0]["for_date"] == "2026-10-10"
    clock.now = datetime(2026, 10, 10, 0, 32, tzinfo=UTC)
    assert len(rpc.call("document.list")["documents"]) == 1
    rpc.call("brief.configure", {"morning": False})
    clock.now = datetime(2026, 10, 11, 0, 30, tzinfo=UTC)
    assert rpc.call("brief.settings")["morning"] is False
    assert len(rpc.call("document.list")["documents"]) == 1


def test_saved_late_morning_time_controls_delivery_in_the_reps_timezone(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    clock.now = datetime(2026, 10, 10, 18, 28, tzinfo=UTC)
    assert rpc.call("brief.configure", {"morning_time": "23:59"})["morning_time"] == "23:59"
    assert rpc.call("document.list")["documents"] == []
    fake_openai.reply("Morning at the user's chosen 23:59 local time.")
    clock.now = datetime(2026, 10, 10, 18, 29, tzinfo=UTC)
    docs = wait_documents(rpc, 1)
    assert docs[0]["for_date"] == "2026-10-10"
    clock.now = datetime(2026, 10, 10, 18, 30, tzinfo=UTC)
    assert len(rpc.call("document.list")["documents"]) == 1


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def test_a_meetings_brief_loads_the_current_personal_workflow(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import base64
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        ),
        Event(
            "globex",
            "Globex call",
            datetime(2026, 10, 11, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 11, 16, 1, tzinfo=UTC),
        ),
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    [first] = wait_documents(rpc, 1)
    assert first["kind"] == "pre"
    assert first["skill_id"] == "bundled:meeting-brief"
    content = (
        "---\nname: meeting-brief\ndescription: CRM-only preparation\n"
        "sources: [crm]\n---\nRead CRM only. Never read Slack. Return only "
        "risks."
    )
    rpc.call("skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}})
    fake_openai.reply("Globex risks from CRM.")
    clock.now = datetime(2026, 10, 11, 14, 1, tzinfo=UTC)
    second = wait_new_document(rpc, {first["id"]})
    assert second["skill_id"] == "personal:meeting-brief"
    assert "Return only risks" in prompt_sent(fake_openai.requests[-1])


def test_a_brief_written_within_the_hour_before_its_meeting_isnt_refreshed(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # Live 2026-10-20 a meeting set up 34 minutes ahead was briefed, then rewritten 4 minutes on.
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 0, tzinfo=UTC),
            datetime(2026, 10, 10, 15, 30, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 26, tzinfo=UTC)
    [first] = wait_documents(rpc, 1)
    asked = len(fake_openai.requests)

    clock.now = datetime(2026, 10, 10, 14, 31, tzinfo=UTC)
    time.sleep(1)

    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["id"]]
    assert len(fake_openai.requests) == asked


def test_a_brief_that_fails_is_not_started_again_by_itself(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Live 2026-10-25 a failed refresh started again about once a second until its meeting.
    from datetime import UTC, datetime, timedelta

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    for _ in range(3):
        fake_openai.fail(400, message="The request was refused.")

    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    passes = brief_passes(monkeypatch, "premeetings")
    until(lambda: len(fake_openai.requests) > 0)
    for _ in range(4):
        clock.now += timedelta(seconds=30)
        passes.wait()  # whole passes of the brief loop, each seeing the clock moved

    assert len(fake_openai.requests) == 1
    assert rpc.call("document.list")["documents"] == []


def test_ready_transcript_creates_writeup_once_and_grounds_meeting_chat(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI
) -> None:
    import hashlib
    from uuid import uuid4

    rpc.call("brief.configure", {"morning": False, "pre": False})
    recording_id = str(uuid4())
    meeting_id = rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Buyer call",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
            "mic_silent": True,
        },
    )["recording"]["meeting_id"]
    assert rpc.call("document.list")["documents"] == []
    fake_openai.reply(
        "Quote promised for Friday; owner unresolved. Transcript microphone was silent."
    )
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    doc = wait_documents(rpc, 1)[0]
    assert doc["kind"] == "post"
    assert doc["meeting_id"] == meeting_id
    assert "Send the quote on Friday" in str(conversation(fake_openai.requests[-1]))
    assert '"mic_silent": true' in str(conversation(fake_openai.requests[-1]))
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    assert len(rpc.call("document.list")["documents"]) == 1
    notices = rpc.call("notification.claim", {"device_id": "brief-device"})["notifications"]
    assert not any(n["task_id"] == doc["task_id"] for n in notices)
    from tests.api.meeting_questions import ask_about_meeting

    fake_openai.reply("The retained write-up marks the owner unresolved.")
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "What did my write-up say?"})
    assert "owner unresolved" in str(conversation(fake_openai.requests[-1]))


def test_chat_requests_use_same_generation_and_retained_document(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply(ToolCall("GenerateBrief", {"kind": "morning"}, call_id="make-brief"))
    fake_openai.reply("Today: call Acme first.")
    fake_openai.reply("Your brief is ready.")
    session = rpc.call("session.create")["session_id"]
    # No brief stands for today yet, so asking writes one.
    rpc.submit(session, "Give me a fresh morning brief")
    generated = tool_output(fake_openai, "make-brief")
    assert generated["body"] == "Today: call Acme first."
    assert (
        rpc.call("document.get", {"id": generated["document_id"]})["document"]["body"]
        == generated["body"]
    )


def test_a_chat_asking_for_todays_brief_gets_the_one_written_not_another(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Live 2026-10-22 "how is my day lined up today?" wrote a second morning brief beside the
    # 6 am one.
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Today: call Acme first.")
    first = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    fake_openai.reply(ToolCall("GenerateBrief", {"kind": "morning"}, call_id="ask-brief"))
    fake_openai.reply("Your day starts with Acme.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "How is my day lined up today?")

    standing = tool_output(fake_openai, "ask-brief")
    assert (standing["document_id"], standing["status"]) == (first["document_id"], "completed")
    assert standing["body"] == "Today: call Acme first."
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["document_id"]]


def test_a_chat_asking_for_a_fresh_brief_writes_one(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Today: call Acme first.")
    first = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "morning", "refresh": True}, call_id="fresh")
    )
    fake_openai.reply("Today: Globex moved up.")
    fake_openai.reply("Here is your fresh brief.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Give me a fresh morning brief")

    fresh = tool_output(fake_openai, "fresh")
    assert fresh["document_id"] != first["document_id"]
    assert fresh["body"] == "Today: Globex moved up."


def test_a_chat_asking_for_a_meetings_brief_gets_the_one_written_not_another(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 0, tzinfo=UTC),
            datetime(2026, 10, 10, 15, 30, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 26, tzinfo=UTC)
    [first] = wait_documents(rpc, 1)
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "pre", "meeting_id": first["meeting_id"]}, call_id="pre")
    )
    fake_openai.reply("Your Acme brief is ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Brief me for the Acme call")

    standing = tool_output(fake_openai, "pre")
    assert (standing["document_id"], standing["status"]) == (first["id"], "completed")
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["id"]]


def test_a_chat_asking_for_a_meetings_write_up_gets_the_one_written_not_another(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI
) -> None:
    import hashlib
    from uuid import uuid4

    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    rpc.call("brief.configure", {"morning": False, "pre": False})
    recording_id = str(uuid4())
    meeting_id = rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Buyer call",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
            "mic_silent": True,
        },
    )["recording"]["meeting_id"]
    fake_openai.reply("Quote promised for Friday; owner unresolved.")
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    [write_up] = wait_documents(rpc, 1)
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "post", "meeting_id": meeting_id}, call_id="post")
    )
    fake_openai.reply("The write-up is in Documents.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Write up the buyer call")

    standing = tool_output(fake_openai, "post")
    assert (standing["document_id"], standing["status"]) == (write_up["id"], "completed")
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [write_up["id"]]


def test_a_brief_routines_runs_name_the_document_each_wrote(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Live 2026-10-22 a brief's Open the result went to Approvals, where no brief is.
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Today: call Acme first.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)

    [brief] = [r for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:morning"]

    assert brief["documents"] == {run["task_id"]: run["document_id"]}


def test_a_chat_asking_for_todays_brief_while_it_waits_on_the_user_gets_that_one(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Today: call Acme first.")
    first = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    # The 6 am brief waits on the user's answer to a question it asked.
    with closing(connect()) as database:
        database.execute("UPDATE briefs SET body='' WHERE id=?", (first["document_id"],))
        database.execute(
            "UPDATE tasks SET status='waiting', wait_reason='answer' WHERE id=?",
            (first["task_id"],),
        )
        database.commit()
    fake_openai.reply(ToolCall("GenerateBrief", {"kind": "morning"}, call_id="ask-brief"))
    fake_openai.reply("Your brief waits on your answer.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "How is my day lined up today?")

    standing = tool_output(fake_openai, "ask-brief")
    assert (standing["document_id"], standing["status"]) == (first["document_id"], "waiting")


def test_a_chat_asking_for_a_cancelled_meetings_brief_is_told_so_never_handed_the_old_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 0, tzinfo=UTC),
            datetime(2026, 10, 10, 15, 30, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 26, tzinfo=UTC)
    [first] = wait_documents(rpc, 1)
    fake_google.calendar("rep@example.com").cancel("acme")
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "pre", "meeting_id": first["meeting_id"]}, call_id="pre")
    )
    fake_openai.reply("That call was cancelled.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Brief me for the Acme call")

    assert "could not verify this meeting" in tool_output(fake_openai, "pre")["error"]


def test_a_chat_asking_for_a_meeting_recorded_again_gets_a_write_up_of_the_new_recording(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI
) -> None:
    import hashlib
    from uuid import uuid4

    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    rpc.call("brief.configure", {"morning": False, "pre": False})

    def record(audio: bytes, hour: int, meeting_id: str | None = None) -> str:
        recording_id = str(uuid4())
        params = {
            "recording_id": recording_id,
            "title": "Buyer call",
            "started_at": f"2026-10-09T{hour}:00:00Z",
            "ended_at": f"2026-10-09T{hour}:30:00Z",
            "sha256": hashlib.sha256(audio).hexdigest(),
            "mic_silent": True,
        }
        if meeting_id:
            params["meeting_id"] = meeting_id
        made = rpc.call("recording.register", params)["recording"]["meeting_id"]
        assert client.put(f"/recordings/{recording_id}/audio", content=audio).status_code == 200
        return made

    fake_openai.reply("Quote promised for Friday.")
    meeting_id = record(b"audio", 13)
    [old] = wait_documents(rpc, 1)
    fake_openai.reply("The second take: pricing agreed.")
    record(b"audio again", 14, meeting_id)
    # The new recording's own write-up lands first, as it does when Atlas writes it unasked.
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end and not any(
        d["id"] != old["id"] for d in rpc.call("document.list")["documents"]
    ):
        time.sleep(0.02)
    [new] = [d for d in rpc.call("document.list")["documents"] if d["id"] != old["id"]]
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "post", "meeting_id": meeting_id}, call_id="post")
    )
    fake_openai.reply("The new write-up is in Documents.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Write up the buyer call")

    assert tool_output(fake_openai, "post")["document_id"] == new["id"]


def test_rep_can_reset_their_personal_brief_in_chat(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    content = (
        "---\nname: morning-brief\ndescription: Only CRM\nsources: [crm]\n---\nOnly show deals."
    )
    saved = run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": content}})
    assert "id" not in saved.result
    version = rpc.call("skill.read", {"id": "personal:morning-brief"})["version"]
    reset = run_tool(
        fake_openai, rpc, "UpdateSkill", {"name": "morning-brief", "expected_version": version}
    )
    assert "Atlas's own applies again" in reset.result["message"]
    assert not any(s["id"] == "personal:morning-brief" for s in rpc.call("skill.list")["skills"])


def test_disabled_personal_brief_fails_closed_without_running_default(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    import base64

    from tests.api.rpc import RpcError

    config.save_rep_timezone("Asia/Kolkata")
    content = (
        "---\nname: morning-brief\ndescription: Only CRM\nsources: [crm]\n---\nOnly show deals."
    )
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    rpc.call("skill.enable", {"id": identity, "enabled": False})
    with pytest.raises(RpcError, match="disabled"):
        rpc.call("brief.generate", {"kind": "morning"})
    assert not fake_openai.requests
    assert rpc.call("document.list")["documents"] == []


def test_unavailable_morning_workflow_records_one_failed_execution(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    import base64
    import time
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    content = "---\nname: morning-brief\ndescription: Unavailable\nsources: [crm]\n---\nUse CRM."
    identity = rpc.call(
        "skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}}
    )["id"]
    rpc.call("skill.enable", {"id": identity, "enabled": False})
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    end = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < end:
        routines = rpc.call("routine.list")["routines"]
        runs = next(r["runs"] for r in routines if r["id"] == "brief:morning")
        if runs:
            break
        time.sleep(0.05)
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"
    assert "disabled" in runs[0]["result"]
    assert not fake_openai.requests
    assert rpc.call("document.list")["documents"] == []


def test_writeup_can_page_its_exact_transcript_without_unbounded_prompt(
    rpc: Rpc,
    client: TestClient,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    import hashlib
    from uuid import uuid4

    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    rpc.call("brief.configure", {"morning": False, "pre": False})
    meeting_transcriber.turns = [
        {"at_sec": float(i), "speaker": "Buyer", "text": "Context " * 200} for i in range(300)
    ]
    meeting_transcriber.turns[-1]["text"] = "Final promise: send the quote."
    recording_id = str(uuid4())
    rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Long call",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    fake_openai.reply(
        ToolCall("ReadBriefTranscript", {"offset": 0, "length": 80}, call_id="transcript-page")
    )
    fake_openai.reply("Long call write-up.")
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_documents(rpc, 1)
    page = tool_output(fake_openai, "transcript-page")
    assert len(page["content"]) == 80
    assert page["next_offset"] == 80
    assert page["total_characters"] > 400000
    assert "Final promise" not in str(conversation(fake_openai.requests[0]))


def test_personal_writeup_pages_its_transcript_without_naming_it_a_source(
    rpc: Rpc,
    client: TestClient,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    import base64
    import hashlib
    from uuid import uuid4

    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    rpc.call("brief.configure", {"morning": False, "pre": False})
    content = (
        "---\nname: meeting-write-up\ndescription: CRM follow-ups\nsources: [crm]\n---\n"
        "Read the whole transcript, then list CRM follow-ups."
    )
    rpc.call("skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}})
    meeting_transcriber.turns = [{"at_sec": 0.0, "speaker": "Buyer", "text": "Send the quote."}]
    recording_id = str(uuid4())
    rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Short call",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    fake_openai.reply(
        ToolCall("ReadBriefTranscript", {"offset": 0, "length": 80}, call_id="transcript-page")
    )
    fake_openai.reply("Follow up with the quote.")
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    assert wait_documents(rpc, 1)[0]["skill_id"] == "personal:meeting-write-up"
    assert "Send the quote." in tool_output(fake_openai, "transcript-page")["content"]


def test_a_broken_config_pauses_automatic_briefs_until_it_is_fixed(
    rpc: Rpc, clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    import logging
    import time
    from datetime import UTC, datetime

    from atlas import paths

    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"pre": False, "post": False})
    working = paths.config_file().read_text()
    paths.config_file().write_text("timezone: [Asia/Kolkata\n")
    caplog.set_level(logging.ERROR, logger="atlas.api.brief_delivery")
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)

    def delivery_failures() -> list[logging.LogRecord]:
        return [r for r in caplog.records if r.name == "atlas.api.brief_delivery"]

    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end and not delivery_failures():
        time.sleep(0.05)
    assert "delivering briefs failed" in delivery_failures()[0].getMessage()
    paths.config_file().write_text(working)
    end = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < end and not runs:
        routines = rpc.call("routine.list")["routines"]
        runs = next(r["runs"] for r in routines if r["id"] == "brief:morning")
        time.sleep(0.05)
    assert len(runs) == 1


def test_cancelled_meeting_hides_its_preparation_and_starts_no_other(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "cancel",
            "Cancelled call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation before cancellation.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    doc = wait_documents(rpc, 1)[0]
    fake_google.calendar("rep@example.com").cancel("cancel")
    clock.now = datetime(2026, 10, 10, 14, 31, tzinfo=UTC)
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end and rpc.call("document.get", {"id": doc["id"]})["document"]:
        time.sleep(0.05)
    assert rpc.call("document.get", {"id": doc["id"]})["document"] is None
    assert rpc.call("document.list")["documents"] == []
    assert len(fake_openai.requests) == 1


def test_only_accepted_invites_are_prepared_automatically_but_the_rep_can_ask(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime, timedelta

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    start = datetime(2026, 10, 10, 15, 1, tzinfo=UTC)
    fake_google.calendar("rep@example.com").add(
        *(
            Event(
                answer,
                answer.title() + " call",
                start,
                start + timedelta(hours=1),
                [("rep@example.com", answer)],
                "buyer@acme.com",
            )
            for answer in ("tentative", "needsAction", "accepted")
        )
    )
    fake_openai.reply("Preparation for the accepted call.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    prepared = wait_documents(rpc, 1)[0]
    runs = next(r["runs"] for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:pre")
    assert len(runs) == 1
    assert rpc.call("meeting.get", {"meeting_id": prepared["meeting_id"]})["meeting"]["accepted"]
    maybe = next(
        m
        for m in rpc.call(
            "calendar.list",
            {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=2)).isoformat()},
        )["meetings"]
        if m["title"] == "Tentative call"
    )
    fake_openai.reply("Preparation the rep asked for.")
    run = rpc.call("brief.generate", {"kind": "pre", "meeting_id": maybe["id"]})
    assert wait_new_document(rpc, {prepared["id"]})["task_id"] == run["task_id"]


def test_moving_a_meeting_back_to_its_old_time_creates_a_fresh_edition(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime, timedelta

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    start = datetime(2026, 10, 10, 15, 1, tzinfo=UTC)
    box = fake_google.calendar("rep@example.com")
    box.add(Event("move", "Buyer call", start, start + timedelta(hours=1)))
    fake_openai.reply("Original preparation.")
    clock.now = start - timedelta(minutes=59)
    original = wait_documents(rpc, 1)[0]
    box.move("move", start + timedelta(hours=2), start + timedelta(hours=3))
    clock.now += timedelta(minutes=1)
    wait_listed(rpc, [])
    box.move("move", start, start + timedelta(hours=1))
    fake_openai.reply("New preparation after moving back.")
    clock.now += timedelta(minutes=1)
    back = wait_new_document(rpc, {original["id"]})
    assert back["id"] != original["id"]


def wait_listed(rpc: Rpc, ids: list[str]) -> None:
    import time

    end = time.monotonic() + HANG_GUARD
    while [d["id"] for d in rpc.call("document.list")["documents"]] != ids:
        assert time.monotonic() < end, rpc.call("document.list")["documents"]
        time.sleep(0.05)


def wait_new_document(rpc: Rpc, previous: set[str]) -> dict[str, Any]:
    import time

    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end:
        for doc in rpc.call("document.list")["documents"]:
            if doc["id"] not in previous:
                return doc
        time.sleep(0.05)
    raise AssertionError("No fresh document arrived")


def test_builtin_run_reports_missing_timezone_as_a_request_error(rpc: Rpc) -> None:
    from tests.api.rpc import RpcError

    rpc.call("brief.settings")
    with pytest.raises(RpcError, match="timezone") as caught:
        rpc.call("routine.run", {"routine_id": "brief:morning"})
    assert caught.value.code == -32602


def test_run_now_makes_a_morning_brief_while_its_schedule_is_off(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("Morning brief the rep asked for.")
    run = rpc.call("routine.run", {"routine_id": "brief:morning"})
    assert run["status"] == "started"
    assert wait_documents(rpc, 1)[0]["task_id"] == run["task_id"]


def test_routines_switch_stops_waiting_automatic_briefs_but_allows_explicit_requests(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    import time
    from datetime import UTC, datetime

    config.save_rep_timezone("Asia/Kolkata")
    # A brief's run has a routine run's tools and can't ask, so it waits by getting stuck.
    stalls(fake_openai)
    clock.now = datetime(2026, 10, 10, 0, 30, tzinfo=UTC)
    end = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < end:
        runs = next(
            r["runs"] for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:morning"
        )
        if runs and runs[0]["status"] == "waiting":
            break
        time.sleep(0.05)
    assert runs[0]["status"] == "waiting"
    rpc.call("routine.set", {"routine_id": "brief:morning", "enabled": False})
    runs = next(
        r["runs"] for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:morning"
    )
    assert runs[0]["status"] == "stopped"
    fake_openai.reply("Requested morning edition while the schedule is off.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    assert wait_documents(rpc, 1)[0]["task_id"] == run["task_id"]


def test_on_demand_preparation_refuses_a_cancelled_live_invite(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import timedelta

    from tests.api.google_accounts import connect_google
    from tests.api.rpc import RpcError
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False, "pre": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    box = fake_google.calendar("rep@example.com")
    box.add(
        Event(
            "cancel-request",
            "Buyer call",
            clock.now + timedelta(hours=1),
            clock.now + timedelta(hours=2),
        )
    )
    meeting = rpc.call(
        "calendar.list",
        {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=1)).isoformat()},
    )["meetings"][0]
    box.cancel("cancel-request")
    with pytest.raises(RpcError):
        rpc.call("brief.generate", {"kind": "pre", "meeting_id": meeting["id"]})
    assert not fake_openai.requests


def test_retained_brief_and_read_stamp_are_visible_to_another_engine(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from tests.api.rep_client import rep_client

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Persist this morning edition.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    stamp = rpc.call("document.read", {"id": run["document_id"]})["read_at"]
    second = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(),
        run_briefs=False,
        learn_your_voice=False,
    )
    with rep_client(second) as client, client.websocket_connect("/ws") as socket:
        doc = Rpc(socket).call("document.get", {"id": run["document_id"]})["document"]
        assert doc["body"] == "Persist this morning edition."
        assert doc["read_at"] == stamp


def test_viewing_a_brief_settles_its_notice_for_another_engine(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from tests.api.rep_client import rep_client

    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Morning edition open on the rep's screen.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    rpc.call(
        "notification.claim", {"device_id": "viewer", "viewing_document_id": run["document_id"]}
    )
    second = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(),
        run_briefs=False,
        learn_your_voice=False,
    )
    with rep_client(second) as client, client.websocket_connect("/ws") as socket:
        notices = Rpc(socket).call("notification.claim", {"device_id": "other"})["notifications"]
    assert all(n["task_id"] != run["task_id"] for n in notices)


def brief_cards(rpc: Rpc) -> list[dict[str, Any]]:
    return [
        c for c in rpc.call("execution.list")["cards"] if c["origin"]["id"].startswith("brief:")
    ]


def test_a_meeting_keeps_one_brief_card_on_home_until_it_ends(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    brief = wait_documents(rpc, 1)[0]

    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = brief_cards(rpc)
        if len(cards) == 1 and cards[0]["task"]["id"] == brief["task_id"]:
            break
        assert time.monotonic() < deadline, cards
        time.sleep(0.05)

    clock.now = datetime(2026, 10, 10, 16, 2, tzinfo=UTC)
    assert brief_cards(rpc) == []
