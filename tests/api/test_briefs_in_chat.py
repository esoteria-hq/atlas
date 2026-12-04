"""Brief generation and retained editions requested in authenticated chat."""

import time

from fastapi.testclient import TestClient

from atlas import config
from tests.api.rpc import Rpc
from tests.api.test_briefs import app_options as app_options
from tests.api.test_briefs import wait_documents
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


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
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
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
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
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
    fake_google.calendar("user@example.com").cancel("acme")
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
