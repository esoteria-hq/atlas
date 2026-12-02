"""In a chat the user sees only what Atlas sends with SendToUser: each send is a message of its own,
a file arrives attached, end_turn ends the turn, and Atlas's steps, reasoning and other words stay
in its Trace. A turn that ends on words it never sent delivers them anyway, and its Trace says so
(docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md)."""

from contextlib import closing
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from atlas import paths
from atlas.harness.prompt_text import MEDIA_LINES
from atlas.store import run_marks
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line
from tests.api.fake_mac_files import MacFolders
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, conversation, prompt_sent

# Event types that would show the user Atlas's work rather than its messages.
_WORK = {"message.delta", "message.retract", "tool.start", "tool.complete", "reasoning.thought"}


def send(content: str, **more: Any) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, **more})


def sent(events: list[Json]) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == "message.sent"]


def shown(rpc: Rpc, session_id: str) -> list[str]:
    """What the reopened chat shows of Atlas's replies: their messages' words."""
    replies = rpc.call("session.history", {"session_id": session_id})["messages"]
    return [
        part["content"]
        for reply in replies
        for part in reply.get("parts", [])
        if part["kind"] == "message"
    ]


def todos(*items: tuple[str, str], revision: int = 0) -> ToolCall:
    return ToolCall(
        "TodoWrite",
        {
            "action": "update",
            "expected_revision": revision,
            "items": [{"id": id, "text": id.title(), "status": status} for id, status in items],
        },
    )


def _marks(session_id: str) -> dict[str, float]:
    with closing(connect()) as database:
        [(run_id,)] = database.execute("SELECT id FROM runs WHERE session_id = ?", (session_id,))
        return run_marks.marks_of(database, run_id)


def test_a_turn_shows_the_acknowledgement_a_milestone_and_the_result_as_separate_messages(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        Reasoning("enc-1", summary=("**Weighing the renewal clause**\n\nIt auto-renews.",)),
        "Private: the clause auto-renews unless cancelled.",
        send("Checking the Acme thread now."),
    )
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewal"}, call_id="look"))
    fake_openai.reply(send("Found the renewal terms; checking the date next."))
    fake_openai.reply(send("Acme renews on **1 March**.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == [
        "Checking the Acme thread now.",
        "Found the renewal terms; checking the date next.",
        "Acme renews on **1 March**.",
    ]
    assert {message["type"] for message in sent(events)} == {"text"}
    assert not [event for event in events if event["type"] in _WORK]
    assert "Private" not in str(events) and "Weighing" not in str(events)
    complete = events[-1]["payload"]
    assert (complete["status"], complete["text"]) == ("complete", "Acme renews on **1 March**.")
    # end_turn ended the turn: no model call after the last send.
    assert len(fake_openai.requests) == 4
    assert _marks(session).get("unsent_answer") is None


def test_the_reopened_chat_shows_the_same_messages_and_nothing_private(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Private notes.", send("Looking now."))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look"))
    fake_openai.reply(send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")

    [_, reply] = rpc.call("session.history", {"session_id": session})["messages"]

    assert [part["kind"] for part in reply["parts"]] == ["message", "message"]
    assert [part["content"] for part in reply["parts"]] == [
        "Looking now.",
        "Acme renews on 1 March.",
    ]
    assert reply["text"] == "Acme renews on 1 March."
    assert "look" in reply["call_ids"]
    assert "Private" not in str(reply)


def test_a_chat_runs_ending_names_the_calls_its_reply_holds_as_a_reopened_chat_does(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Its steps never reach the window that follows it live, so their calls come with its ending:
    a helper's Take over card stays under the reply whose call started it."""
    fake_openai.reply(send("Looking now."))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look"))
    fake_openai.reply(send("Acme renews on 1 March.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert not [event for event in events if event["type"] == "tool.start"]
    [_, reply] = rpc.call("session.history", {"session_id": session})["messages"]
    assert "look" in events[-1]["payload"]["call_ids"]
    assert events[-1]["payload"]["call_ids"] == reply["call_ids"]


def test_a_turn_that_never_sends_still_delivers_the_words_it_ended_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert sent(events) == [
        {
            "tool_call_id": None,
            "type": "text",
            "content": "Acme renews on 1 March.",
            "images": [],
            "attachment": None,
            "voice_memo": False,
            "cards_at": None,
            "coding_jobs": [],
        }
    ]
    assert not [event for event in events if event["type"] in _WORK]
    assert _marks(session)["unsent_answer"] == 1
    [_, reply] = rpc.call("session.history", {"session_id": session})["messages"]
    assert [part["content"] for part in reply["parts"]] == ["Acme renews on 1 March."]


def test_words_after_work_its_messages_never_reported_are_delivered(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Checking now."))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply("Acme renews on 1 March.")
    # Told the words reached nobody, the model writes nothing more: the fallback still sends them.
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == [
        "Checking now.",
        "Acme renews on 1 March.",
    ]


def test_words_that_only_repeat_the_last_message_stay_private(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Acme renews on 1 March."))
    fake_openai.reply("I told the user Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == ["Acme renews on 1 March."]
    assert "I told the user" not in str(events)
    assert _marks(session).get("unsent_answer") is None


def test_words_repeating_a_message_sent_before_the_model_failed_are_not_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # The model failed after the send, so the task yielded and a later run carried the turn on.
    fake_openai.reply(send("Acme renews on 1 March."))
    fake_openai.fail(503)
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, "When does Acme renew?")
    assert first[-1]["payload"]["status"] == "yielded"
    clock.now += timedelta(seconds=6)
    second = rpc.events_until_complete(session_id=session)

    assert [message["content"] for message in sent(first + second)] == ["Acme renews on 1 March."]
    assert second[-1]["payload"]["text"] == "Acme renews on 1 March."
    assert len(fake_openai.requests) == 3
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def test_words_after_a_message_sent_before_the_model_failed_stay_private(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply(send("Acme renews on 1 March."))
    fake_openai.fail(503)
    fake_openai.reply("I told the user Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, "When does Acme renew?")
    clock.now += timedelta(seconds=6)
    second = rpc.events_until_complete(session_id=session)

    assert [message["content"] for message in sent(first + second)] == ["Acme renews on 1 March."]
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def test_words_repeating_a_message_sent_before_the_model_was_held_are_not_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # Out of credit, the task waits for the model and goes on by itself once it can be called.
    fake_openai.reply(send("Acme renews on 1 March."))
    fake_openai.fail(402, message="Insufficient Balance")
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, "When does Acme renew?")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] == "model"
    clock.now += timedelta(seconds=61)
    second = rpc.events_until_complete(session_id=session)

    assert [message["content"] for message in sent(first + second)] == ["Acme renews on 1 March."]
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def test_words_repeating_a_message_sent_before_the_model_api_gave_out_are_not_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Its one try used up, the chat pauses on the user; Try again carries the turn on with no new
    # message from them.
    paths.config_file().write_text("execution:\n  model_api_attempts: 1\n")
    fake_openai.reply(send("Acme renews on 1 March."))
    fake_openai.fail(503)
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, "When does Acme renew?")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] == "provider-exhausted"
    rpc.call("task.continue", {"task_id": task["id"]})
    second = rpc.events_until_complete(session_id=session)

    assert [message["content"] for message in sent(first + second)] == ["Acme renews on 1 March."]
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def test_words_beside_a_send_and_a_step_in_the_same_call_stay_private(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "Let me tick the list off.",
        send("Acme renews on 1 March.", end_turn=True),
        todos(("acme", "completed")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == ["Acme renews on 1 March."]
    assert "tick the list" not in str(events)
    assert shown(rpc, session) == ["Acme renews on 1 March."]
    assert _marks(session).get("unsent_answer") is None


def test_words_repeating_a_send_made_beside_another_step_stay_private(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Acme renews on 1 March."), todos(("acme", "completed")))
    fake_openai.reply("Acme renews on 1 March.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == ["Acme renews on 1 March."]
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def test_the_answer_after_a_holding_line_sent_beside_a_lookup_is_delivered(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        send("Checking the Acme thread now."), ToolCall("SearchPastChats", {"query": "Acme"})
    )
    fake_openai.reply("Acme renews on **1 March**.")
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == [
        "Checking the Acme thread now.",
        "Acme renews on **1 March**.",
    ]
    assert events[-1]["payload"]["text"] == "Acme renews on **1 March**."
    assert shown(rpc, session) == ["Checking the Acme thread now.", "Acme renews on **1 March**."]
    assert _marks(session)["unsent_answer"] == 1


def test_words_repeating_a_send_made_beside_a_lookup_are_not_sent_twice(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        send("Acme renews on 1 March."), ToolCall("SearchPastChats", {"query": "Acme"})
    )
    fake_openai.reply("Acme renews on 1 March.\n")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == ["Acme renews on 1 March."]
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def open_items_write() -> ToolCall:
    return ToolCall(
        "UpdateOpenItems",
        {"action": "write", "expected_revision": 0, "block": "## Reply to Akash\nOwner: user"},
    )


def test_words_after_atlas_updates_its_own_records_stay_private(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Akash is waiting on five answers from you."))
    fake_openai.reply(send("Want me to draft the reply?"))
    fake_openai.reply(open_items_write())
    fake_openai.reply(todos(("akash", "completed")))
    fake_openai.reply("No changes needed there, both are already tracked as open.")
    # Told nobody saw it, the model ends quietly: it was a note to itself.
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Who haven't I replied to?")

    assert [message["content"] for message in sent(events)] == [
        "Akash is waiting on five answers from you.",
        "Want me to draft the reply?",
    ]
    assert "already tracked" not in str(events)
    assert shown(rpc, session) == [
        "Akash is waiting on five answers from you.",
        "Want me to draft the reply?",
    ]
    assert _marks(session).get("unsent_answer") is None


def test_the_answer_after_a_lookup_is_delivered_past_atlas_updating_its_records(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Checking now."), ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply(open_items_write())
    fake_openai.reply("Acme renews on 1 March.")
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == [
        "Checking now.",
        "Acme renews on 1 March.",
    ]


def test_the_answer_a_to_do_reminder_held_is_what_the_reopened_chat_shows(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(todos(("acme", "in_progress")))
    fake_openai.reply("Acme renews on 1 March.")
    fake_openai.reply(todos(("acme", "completed"), revision=1))
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert [message["content"] for message in sent(events)] == ["Acme renews on 1 March."]
    assert shown(rpc, session) == ["Acme renews on 1 March."]


def test_a_stall_notice_sent_live_is_what_the_reopened_chat_shows(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    for number in range(7):
        fake_openai.reply(
            ToolCall("SearchPastChats", {"query": "unfindable-acme"}, call_id=f"call-{number}")
        )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Find the old Acme conversation")

    [notice] = [message["content"] for message in sent(events)]
    assert notice.startswith("Paused after repeated SearchPastChats operations")
    assert shown(rpc, session) == [notice]


def test_a_task_stalling_again_after_continue_tells_the_user_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Continue writes no message from the user, so the second pause's notice is word for word
    # the first's, in what reads as the same turn.
    search = ("SearchPastChats", {"query": "unfindable-acme"})
    for number in range(7):
        fake_openai.reply(ToolCall(*search, call_id=f"call-{number}"))
    session = rpc.call("session.create")["session_id"]
    [notice] = [message["content"] for message in sent(rpc.submit(session, "Find Acme's chat"))]
    for number in range(7):
        fake_openai.reply(ToolCall(*search, call_id=f"again-{number}"))

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    rpc.call("task.continue", {"task_id": task["id"]})
    again = rpc.events_until_complete(session_id=session)

    assert [message["content"] for message in sent(again)] == [notice]
    assert shown(rpc, session) == [notice, notice]


def test_a_task_stalling_again_after_continue_and_a_checkpoint_tells_the_user_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The run after the checkpoint carries the turn on, which Continue never reopened, so it
    # reads back the first pause's notice; a stall notice is sent all the same.
    paths.config_file().write_text("execution:\n  iterations: 8\n")
    search = ("SearchPastChats", {"query": "unfindable-acme"})
    for number in range(7):
        fake_openai.reply(ToolCall(*search, call_id=f"call-{number}"))
    session = rpc.call("session.create")["session_id"]
    [notice] = [message["content"] for message in sent(rpc.submit(session, "Find Acme's chat"))]
    for number in range(8):
        fake_openai.reply(ToolCall("SearchPastChats", {"query": f"acme {number}"}))
    fake_openai.reply("Checkpoint: eight searches on Acme, nothing yet.")
    for number in range(7):
        fake_openai.reply(ToolCall(*search, call_id=f"again-{number}"))

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    rpc.call("task.continue", {"task_id": task["id"]})
    checkpointed = rpc.events_until_complete(session_id=session)
    assert checkpointed[-1]["payload"]["status"] == "yielded"
    again = rpc.events_until_complete(session_id=session)

    assert [message["content"] for message in sent(checkpointed + again)] == [notice]
    assert shown(rpc, session) == [notice, notice]


def test_a_stall_notice_reaches_the_user_even_after_a_send_in_the_same_step(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    search = ("SearchPastChats", {"query": "unfindable-acme"})
    for number in range(6):
        fake_openai.reply(ToolCall(*search, call_id=f"call-{number}"))
    fake_openai.reply(send("Still looking."), ToolCall(*search, call_id="call-6"))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Find the old Acme conversation")

    [looking, notice] = [message["content"] for message in sent(events)]
    assert looking == "Still looking."
    assert notice.startswith("Paused after repeated SearchPastChats operations")
    assert events[-1]["payload"]["text"] == notice
    assert shown(rpc, session) == [looking, notice]


def test_a_file_atlas_made_arrives_attached_and_is_published(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("~/chats/Acme/proposal.pdf", b"%PDF proposal")
    fake_cloud_computer.file("~/chats/Acme/pipeline.png", b"\x89PNG chart")
    fake_openai.reply(
        send("Here's the proposal.", images=[{"url": "file:///data/home/chats/Acme/pipeline.png"}])
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "attachment",
                "url": "file:///data/home/chats/Acme/proposal.pdf",
                "alt": "Acme proposal",
                "end_turn": True,
            },
        )
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make the Acme proposal as a PDF")

    [words, attachment] = sent(events)
    assert words["images"] == [{"path": "~/chats/Acme/pipeline.png", "alt": ""}]
    assert (attachment["type"], attachment["attachment"]) == (
        "attachment",
        {"path": "~/chats/Acme/proposal.pdf", "alt": "Acme proposal"},
    )
    files = rpc.call("artifact.list", {"session_id": session})["files"]
    assert sorted(file["source_path"] for file in files) == [
        "~/chats/Acme/pipeline.png",
        "~/chats/Acme/proposal.pdf",
    ]


def test_a_file_on_the_users_mac_is_attached_by_its_path_and_never_uploaded(
    client: TestClient, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", {"type": "attachment", "url": "~/Work/Acme deck.pptx"}),
    )
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]
    folders = MacFolders()
    folders.add("~/Work/Acme deck.pptx", b"PK deck", changed=1_791_460_800.0)

    with mac_on_the_line(client, "mac_files") as mac, mac.serving(folders):
        events = rpc.submit(session, "Find the Acme deck on my Mac")

    [message] = sent(events)
    assert message["attachment"] == {"path": "~/Work/Acme deck.pptx", "alt": ""}
    assert [method for method, _ in folders.asked] == ["files.list"]
    assert rpc.call("artifact.list", {"session_id": session})["files"] == []


def test_a_file_that_cant_be_attached_sends_nothing_and_says_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_openai.reply(
        ToolCall(
            "SendToUser", {"type": "attachment", "url": "file:///data/home/chats/Acme/missing.pdf"}
        )
    )
    fake_openai.reply(send("I couldn't find that file.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Send me the report")

    assert [message["content"] for message in sent(events)] == ["I couldn't find that file."]
    [result] = [item for item in conversation(fake_openai.requests[1]) if "output" in item]
    assert "attach ~/chats/Acme/missing.pdf" in result["output"]
    assert "Nothing was sent." in result["output"]


def test_the_chat_is_told_how_a_turn_works_and_given_send_to_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    fake_openai.reply(send("Hi.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Hi")

    [request] = fake_openai.requests
    instructions = prompt_sent(request)
    assert "## How a turn works\nSendToUser is your only user-visible output." in instructions
    assert "Plain assistant text is private and never delivered." in instructions
    assert "your first action is a text SendToUser" in instructions
    assert MEDIA_LINES not in prompt_sent(request)
    [tool] = [tool for tool in request["tools"] if tool["name"] == "SendToUser"]
    properties = tool["parameters"]["properties"]
    assert set(properties) == {
        "type",
        "content",
        "url",
        "images",
        "alt",
        "widget",
        "cards",
        "coding_jobs",
        "voice_memo",
        "end_turn",
    }
    assert all(properties[name].get("description") for name in properties)


OUTLINE = (
    "Here's the plan, in the order the argument should land. Audience: your VP, who wants to "
    "know how big the miss is, why, and what changes. Slide 1, title: Q4 Pipeline Review, $2.9M "
    "against a $4.0M target. Slide 2, the gap: target, actual, 73%, and win rate falling from "
    "28% to 21%. Slide 3, where the $1.1M went: the deal table. Slide 4, the fix plan: weekly "
    "deal reviews and earlier legal engagement."
)
# The same outline sent again in one turn, a few words changed (PR #262's third run).
OUTLINE_AGAIN = (
    OUTLINE.replace("should land", "lands")
    .replace("how big the miss is", "the size of the miss")
    .replace("the deal table", "your deal table")
)


def test_a_message_nearly_the_same_as_one_sent_this_turn_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send(OUTLINE))
    fake_openai.reply(send(OUTLINE_AGAIN))
    fake_openai.reply(send("Does this outline work?", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make me a four-slide Q4 pipeline deck")

    assert [message["content"] for message in sent(events)] == [
        OUTLINE,
        "Does this outline work?",
    ]


def test_a_short_update_like_an_earlier_one_still_goes(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(send("Still working on slide 3."))
    fake_openai.reply(send("Still working on slide 4."))
    fake_openai.reply(send("Done.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make me the deck")

    assert len(sent(events)) == 3


def test_a_short_message_the_same_as_one_sent_this_turn_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # "Laying out the three slides now — I'll send the deck as soon as it's built." went twice in
    # one turn, a few steps apart (a deck run, 2026-11-10): under the near-copy check's length.
    update = "Laying out the three slides now — I'll send the deck as soon as it's built."
    fake_openai.reply(send(update))
    fake_openai.reply(
        send("laying out the three slides now -- I'll send the deck as soon as it's built")
    )
    fake_openai.reply(send("Done.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Make me the deck")

    assert [message["content"] for message in sent(events)] == [update, "Done."]


def test_a_file_changed_since_it_was_sent_goes_again_as_it_is_now(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # A cloud computer file sent, changed and sent again in one turn went out as its first version:
    # SendToUser took the path as already published. Grok Bot reads the file at each send
    # (~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/tools/
    # send-message-tool.ts:138-158).
    name_cloud_computer()
    path = "file:///data/home/chats/Acme/notes.txt"
    fake_cloud_computer.file("~/chats/Acme/notes.txt", b"First draft.")

    def attach_changed(_: Json) -> Json:
        fake_cloud_computer.file("~/chats/Acme/notes.txt", b"Second draft.")
        return {"type": "attachment", "url": path}

    fake_openai.reply(ToolCall("SendToUser", {"type": "attachment", "url": path}))
    fake_openai.reply(ToolCall("SendToUser", attach_changed))
    fake_openai.reply(ToolCall("SendToUser", {"type": "attachment", "url": path}))
    fake_openai.reply(send("Here are the notes.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Write the Acme notes")

    files = rpc.call("artifact.list", {"session_id": session})["files"]
    sizes = sorted(file["size"] for file in files if file["name"] == "notes.txt")
    # Each content once: the unchanged third send reuses the second version.
    assert sizes == [len(b"First draft."), len(b"Second draft.")]
