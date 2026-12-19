"""Retained meeting write-ups and transcript access through authenticated engine calls."""

from fastapi.testclient import TestClient

from tests.api.conftest import FakeMeetingTranscriber
from tests.api.loop_passes import notifications_of
from tests.api.rpc import Rpc
from tests.api.test_briefs import app_options as app_options
from tests.api.test_briefs import wait_documents
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.waits import until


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
    until(lambda: notifications_of(doc["task_id"]) == 1)
    notices = rpc.call("notification.claim", {"device_id": "brief-device"})["notifications"]
    assert [n["kind"] for n in notices if n["task_id"] == doc["task_id"]] == ["message"]
    from tests.api.meeting_questions import ask_about_meeting

    fake_openai.reply("The retained write-up marks the owner unresolved.")
    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "What did my write-up say?"})
    assert "owner unresolved" in str(conversation(fake_openai.requests[-1]))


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
