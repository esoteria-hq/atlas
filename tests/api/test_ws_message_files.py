"""Files the rep sends with a chat message: kept with the session, named to the model with the
message, pictures shown with it, and read again later with ReadMessageFile."""

import asyncio
import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from atlas import pictures
from tests.api.corrections_while_held import Handed
from tests.api.message_uploads import PIXEL, upload
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation

type Json = dict[str, Any]

FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"


def send(rpc: Rpc, session_id: str, text: str, file_ids: list[str], **more: Any) -> Json:
    params = {"session_id": session_id, "text": text, "file_ids": file_ids, **more}
    accepted = rpc.call("prompt.submit", params)
    rpc.events_until_complete()
    return accepted


def first_user_content(request: Json) -> list[Json]:
    return next(item for item in conversation(request) if item.get("role") == "user")["content"]


def test_a_file_sent_with_a_message_is_named_to_the_model_and_shown_on_the_message(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    notes = upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")
    fake_openai.reply("Read it.")
    send(rpc, session, "What does this say?", [notes])

    sent = json.dumps(conversation(fake_openai.requests[0]))
    assert "notes.txt" in sent and notes in sent and "ReadMessageFile" in sent
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert history[0]["text"] == "What does this say?"
    assert history[0]["files"] == [
        {"id": notes, "name": "notes.txt", "media_type": "text/plain", "size": 21}
    ]
    assert history[1]["files"] == []


def test_a_picture_goes_to_the_model_with_its_message(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    shot = upload(rpc, session, "shot.png", PIXEL, "image/png", chunk=32)
    fake_openai.reply("A pixel.")
    send(rpc, session, "What is this?", [shot])

    images = [
        part
        for part in first_user_content(fake_openai.requests[0])
        if part["type"] == "input_image"
    ]
    assert images == [
        {
            "type": "input_image",
            "image_url": "data:image/png;base64," + base64.b64encode(PIXEL).decode(),
            "detail": "auto",
        }
    ]


def test_atlas_reads_a_document_sent_earlier_in_a_later_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    notes = upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")
    fake_openai.reply("Got it.")
    send(rpc, session, "Keep this", [notes])
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": notes}, call_id="read-1"))
    fake_openai.reply("March.")
    send(rpc, session, "When does Acme renew?", [])

    output = result_item(fake_openai, "read-1")
    read = json.loads(output["output"])
    assert read["name"] == "notes.txt"
    assert read["text"] == "Acme renews in March."


def test_atlas_reads_a_notebook_and_an_outlook_email_the_rep_sent(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    whole = 1024 * 1024
    notebook = (FIXTURES / "pipeline.ipynb").read_bytes()
    notebook_id = upload(rpc, session, "pipeline.ipynb", notebook, "", chunk=whole)
    email = (FIXTURES / "tutanota-reply.msg").read_bytes()
    email_id = upload(rpc, session, "reply.msg", email, "application/vnd.ms-outlook", chunk=whole)
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": notebook_id}, call_id="read-1"))
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": email_id}, call_id="read-2"))
    fake_openai.reply("A pipeline notebook and Arne's reply.")
    send(rpc, session, "What are these?", [notebook_id, email_id])

    named = json.dumps(fake_openai.requests[0]["input"])
    assert "pipeline.ipynb (Notebook, 6 KB" in named and "reply.msg (Email, 62 KB" in named
    read = {
        item["call_id"]: json.loads(item["output"])
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output"
    }
    assert read["read-1"]["type"] == "Notebook"
    assert "```python\nimport pandas as pd\n" in read["read-1"]["text"]
    assert "Output: a picture (image/png), not read." in read["read-1"]["text"]
    assert read["read-2"]["type"] == "Email"
    assert read["read-2"]["text"].startswith(
        'From: "bedfortest at TEST" <bedfortest@tutanota.de>\n'
        "To: Arne Möhle <arne.moehle@tutao.onmicrosoft.com>\n"
    )
    assert read["read-2"]["text"].endswith(
        "Attachments (each read by its name with inside):\n- serveimage.jpg (36 KB)"
    )


def test_without_deepgram_a_recording_is_refused_plainly_as_audio_atlas_cant_listen_to(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call = upload(rpc, session, "call.mp3", b"ID3 audio", "audio/mpeg")
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": call}, call_id="read-1"))
    fake_openai.reply("I can't listen to it here.")
    send(rpc, session, "What did they object to?", [call])

    output = result_item(fake_openai, "read-1")
    assert json.loads(output["output"]) == {
        "error": "Atlas can't listen to audio here, so it can't read call.mp3."
    }


def test_an_upload_is_checked_before_it_is_kept(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    empty = {"session_id": session, "name": "notes.txt", "media_type": "text/plain"}
    with pytest.raises(RpcError, match="empty"):
        rpc.call("message_file.start", {**empty, "size": 0})
    big = {"session_id": session, "name": "big.pdf", "media_type": "application/pdf"}
    with pytest.raises(RpcError, match="250 MB"):
        rpc.call("message_file.start", {**big, "size": 250 * 1024 * 1024 + 1})
    file_id = rpc.call("message_file.start", {**big, "size": 4})["file_id"]
    with pytest.raises(RpcError, match="offset"):
        rpc.call("message_file.write", {"file_id": file_id, "offset": 2, "data": "AAA="})
    rpc.call("message_file.write", {"file_id": file_id, "offset": 0, "data": "AAAAAA=="})
    with pytest.raises(RpcError, match="changed"):
        rpc.call("message_file.finish", {"file_id": file_id, "sha256": "0" * 64})


def test_a_message_takes_at_most_twenty_files_and_only_its_own_sessions(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    other = rpc.call("session.create")["session_id"]
    mine = [upload(rpc, session, f"{n}.txt", b"x", "text/plain") for n in range(21)]
    theirs = upload(rpc, other, "theirs.txt", b"x", "text/plain")
    with pytest.raises(RpcError, match="at most 20"):
        rpc.call("prompt.submit", {"session_id": session, "text": "Read", "file_ids": mine})
    with pytest.raises(RpcError, match="isn't in this chat"):
        rpc.call("prompt.submit", {"session_id": session, "text": "Read", "file_ids": [theirs]})
    assert fake_openai.requests == []


def test_editing_a_message_keeps_its_files_and_deleting_the_chat_deletes_them(
    isolated_home: Path, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    notes = upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")
    fake_openai.reply("First.")
    send(rpc, session, "Read this", [notes])
    asked = rpc.call("session.history", {"session_id": session})["messages"][0]["id"]
    fake_openai.reply("Second.")
    send(
        rpc,
        session,
        "Read this closely",
        [notes],
        truncate_before_message_id=asked,
        confirm_truncate=True,
    )
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history] == ["Read this closely", "Second."]
    assert [f["name"] for f in history[0]["files"]] == ["notes.txt"]

    rpc.call("session.delete", {"session_id": session})
    assert list((isolated_home / "message_files").iterdir()) == []


def test_files_sent_with_an_answer_to_atlas_are_named_to_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    question = {"question": "Which contract?", "options": ["Current", "Previous"]}
    fake_openai.reply(ToolCall("AskUserQuestion", {"questions": [question]}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare the renewal terms")
    contract = upload(rpc, session, "contract.txt", b"Renews yearly.", "text/plain")
    fake_openai.reply("It renews yearly.")
    send(rpc, session, "This one", [contract])

    sent = json.dumps(conversation(fake_openai.requests[-1]))
    assert "contract.txt" in sent and contract in sent


def test_a_subagent_reads_a_file_the_user_sent_in_its_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The user's template deck, sent in the chat, was out of reach of the knowledgeWork Subagent
    # building the deck on it: "No file … belongs to this chat or card" (PR #262, run
    # 2026-11-09-21-47-12-12532).
    from tests.fakes.fake_openai import prompt_sent

    def subagent(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    session = rpc.call("session.create")["session_id"]
    notes = upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "knowledgeWork", "description": "Read", "prompt": f"Read {notes}"},
        )
    )
    fake_openai.reply("A helper is reading it.")
    read = {"namespace": "atlas", "toolName": "ReadMessageFile", "arguments": {"file_id": notes}}
    fake_openai.reply(ToolCall("CallDynamicTool", read, call_id="sub-read"), when=subagent)
    answered = Hold()
    fake_openai.reply(answered, "Acme renews in March.", when=subagent)
    fake_openai.reply("March.")
    send(rpc, session, "Have a helper read this", [notes])
    answered.release()
    rpc.events_until_complete(session_id=session)

    output = json.loads(result_item(fake_openai, "sub-read")["output"])
    assert output.get("text") == "Acme renews in March.", output


def test_a_subagent_never_reads_a_file_sent_in_another_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A Subagent reads the files of the chat it works for, and no other chat's (PR #262's
    # re-review: the desktop's own read never reached the Subagent's rule).
    from tests.fakes.fake_openai import prompt_sent

    def subagent(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    first = rpc.call("session.create")["session_id"]
    notes = upload(rpc, first, "notes.txt", b"Acme renews in March.", "text/plain")
    fake_openai.reply("Noted.")
    send(rpc, first, "Keep this", [notes])
    second = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "knowledgeWork", "description": "Read", "prompt": f"Read {notes}"},
        )
    )
    fake_openai.reply("A helper is reading it.")
    read = {"namespace": "atlas", "toolName": "ReadMessageFile", "arguments": {"file_id": notes}}
    fake_openai.reply(ToolCall("CallDynamicTool", read, call_id="sub-read"), when=subagent)
    answered = Hold()
    fake_openai.reply(answered, "Couldn't.", when=subagent)
    fake_openai.reply("Done.")
    send(rpc, second, "Have a helper read that file", [])
    answered.release()
    rpc.events_until_complete(session_id=second)

    output = result_item(fake_openai, "sub-read")["output"]
    assert "Acme renews" not in output, output
    assert "belongs to this chat or card" in output, output


def test_a_picture_the_rep_sent_reads_back_whole_in_its_chat_only(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    picture = upload(rpc, session, "deck.png", PIXEL, "image/png")
    fake_openai.reply("A pixel.")
    send(rpc, session, "What's this?", [picture])

    read = rpc.call("message_file.read", {"session_id": session, "file_id": picture})
    assert base64.b64decode(read["data"]) == PIXEL
    assert read["eof"] is True and read["next_offset"] == len(PIXEL)
    assert read["digest"] == hashlib.sha256(PIXEL).hexdigest()
    elsewhere = rpc.call("session.create")["session_id"]
    with pytest.raises(RpcError, match="wasn't sent in this chat"):
        rpc.call("message_file.read", {"session_id": elsewhere, "file_id": picture})


def read_result(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for item in conversation(fake_openai.requests[-1])
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def test_a_file_atlas_cant_read_itself_is_kept_and_the_model_told_where_to_open_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    session = rpc.call("session.create")["session_id"]
    deck = upload(rpc, session, "Acme.sketch", b"a Sketch design", "application/octet-stream")
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": deck}, call_id="read-1"))
    fake_openai.reply("It's a Sketch design.")
    send(rpc, session, "What's in this design?", [deck])

    told = json.dumps(first_user_content(fake_openai.requests[0]))
    assert "can't read Acme.sketch itself" in told
    assert "CopyToCloudComputer" in told
    error = read_result(fake_openai, "read-1")["error"]
    assert "Acme.sketch" in error and "CopyToCloudComputer" in error


def test_without_a_cloud_computer_atlas_says_it_keeps_the_file_but_cant_open_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    deck = upload(rpc, session, "Acme.sketch", b"a Sketch design", "application/octet-stream")
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": deck}, call_id="read-1"))
    fake_openai.reply("I can't open it here.")
    send(rpc, session, "What's in this design?", [deck])

    told = json.dumps(first_user_content(fake_openai.requests[0]))
    assert "can't open" in told and "CopyToCloudComputer" not in told
    error = read_result(fake_openai, "read-1")["error"]
    assert "keeps Acme.sketch" in error and "can't open it" in error


def test_a_send_cut_off_carries_on_from_what_arrived(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    content = b"Acme renews in March."
    file_id = rpc.call(
        "message_file.start",
        {"session_id": session, "name": "notes.txt", "media_type": "text/plain", "size": 21},
    )["file_id"]
    rpc.call(
        "message_file.write",
        {"file_id": file_id, "offset": 0, "data": base64.b64encode(content[:8]).decode()},
    )

    # The connection dropped; the desktop asks how much arrived and sends the rest from there.
    received = rpc.call("message_file.received", {"file_id": file_id})["received"]
    rest = base64.b64encode(content[received:]).decode()
    rpc.call("message_file.write", {"file_id": file_id, "offset": received, "data": rest})
    kept = rpc.call(
        "message_file.finish", {"file_id": file_id, "sha256": hashlib.sha256(content).hexdigest()}
    )

    assert received == 8
    assert kept["file"]["size"] == 21


def test_a_picture_message_and_later_text_are_taken_in_the_order_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch, handed: Handed
) -> None:
    session = rpc.call("session.create")["session_id"]
    picture = upload(rpc, session, "deck.png", PIXEL, "image/png")
    preparing, answering = Hold(), Hold()
    prepared = pictures.prepared

    async def slowly(content: bytes | str) -> pictures.Picture:
        await preparing.reach()
        return await prepared(content)

    def reads_quick(body: Json) -> bool:
        return any("Quick one" in str(item.get("content", "")) for item in conversation(body))

    monkeypatch.setattr(pictures, "prepared", slowly)
    fake_openai.reply(answering, "Examining the picture.", when=lambda body: not reads_quick(body))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "I read both messages.", "end_turn": True}),
        when=reads_quick,
    )
    photo = {"session_id": session, "text": "What's this?", "file_ids": [picture]}
    first = rpc.send("prompt.submit", {**photo, "client_message_id": "photo-1"})
    preparing.wait_reached()
    second = rpc.send("prompt.submit", {"session_id": session, "text": "Quick one"})
    preparing.release()

    assert rpc.answer(first)["status"] == "streaming"
    # The call reading the picture finishes before the run takes the later message.
    assert handed.wait_for(1), "the run was never handed the later message"
    answering.release()
    assert rpc.answer(second)["status"] == "steered"
    rpc.events_until_complete(session_id=session)
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert (history[0]["text"], history[0]["files"][0]["id"]) == ("What's this?", picture)
    corrections = [part for part in history[-1]["parts"] if part["kind"] == "correction"]
    assert [part["text"] for part in corrections] == ["Quick one"]
    assert reads_quick(fake_openai.requests[-1])
    assert (
        rpc.call("prompt.status", {"session_id": session, "client_message_id": "photo-1"})[
            "received"
        ]
        is True
    )


def test_finishing_an_upload_checks_its_digest_off_the_event_loop(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hashing up to 200 MB on the loop would stall every chat meanwhile."""
    on_loop: list[bool] = []
    real_sha256 = hashlib.sha256

    def sha256(*args: Any, **kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real_sha256(*args, **kwargs)

    session = rpc.call("session.create")["session_id"]
    monkeypatch.setattr(hashlib, "sha256", sha256)
    upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")

    assert True not in on_loop and False in on_loop
