"""One reply card waits per conversation thread: a newer reply Atlas drafts on the same thread
replaces the one still waiting, and each run hears what already waits about that thread and its
people."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import approvals, open_items
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.store.work_origins import NOW, asked

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    connected = connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")
    fake_google.mailbox(ACCOUNT).add(
        Mail("t9", "Daniel Ross <daniel@brightwater.com>", "Renewal", text="Can we talk terms?")
    )
    return connected


def run(fake_openai: FakeOpenAI, rpc: Rpc, call: ToolCall) -> list[Json]:
    """A chat run of its own in which the model makes `call` once; the run's events."""
    fake_openai.reply(call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Answer Daniel about the renewal.")


def reply(call_id: str, body: str, *, tool: str = "email_send") -> ToolCall:
    return ToolCall(tool, {"thread_id": "t9", "body": body}, call_id=call_id)


def output_of(fake_openai: FakeOpenAI, call_id: str) -> Json:
    for request in fake_openai.requests:
        for item in conversation(request):
            if item.get("call_id") == call_id and item["type"] == "function_call_output":
                return json.loads(item["output"])
    raise AssertionError(f"no output for {call_id}")


def first_payload(database: Any, card_id: str) -> Json:
    card = approvals.find_card(database, card_id)
    assert card is not None
    return card.payload


def proposed(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def test_a_newer_reply_on_the_same_thread_replaces_the_one_still_waiting(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    events = run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works."))
    second = proposed(events)

    waiting = rpc.call("approval.list")["cards"]
    assert [card["id"] for card in waiting] == [second["id"]]
    [withdrawn] = [
        e["payload"]["card"]
        for e in events
        if e["type"] == "approval.update" and e["payload"]["card"]["id"] == first["id"]
    ]
    assert withdrawn["status"] == "dismissed"
    assert withdrawn["problem"] == "Replaced by a newer reply Atlas drafted on the same thread."
    said = output_of(fake_openai, "call-2")
    assert said["approval_id"] == second["id"]
    assert [each["approval_id"] for each in said["replaced"]] == [first["id"]]
    assert "Tuesday at 10 works." in json.dumps(said["replaced"])


def test_a_newer_reply_says_what_changed_in_this_revision(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Grok Bot's "Changed in this revision" on a redraft
    (`.scratch/chat-cards/issues/15-grok-bot-draft-details.md`): the fields the newer reply
    changed from the one it replaced; none on a first draft."""
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    [drafted] = rpc.call("approval.list")["cards"]
    assert (drafted["id"], drafted["changed_in_revision"]) == (first["id"], [])

    events = run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works."))

    second = proposed(events)
    [redrafted] = rpc.call("approval.list")["cards"]
    assert (redrafted["id"], redrafted["changed_in_revision"]) == (second["id"], ["body"])
    told = [
        e["payload"]["card"]
        for e in [*events, *rpc.received()]
        if e["type"] == "approval.update" and e["payload"]["card"]["id"] == second["id"]
    ]
    assert told[-1]["changed_in_revision"] == ["body"]


def test_a_reply_on_another_thread_leaves_the_waiting_one(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).add(
        Mail("t10", "Olivia Park <olivia@juniper.com>", "Call", text="When can we talk?")
    )
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    other = ToolCall("email_send", {"thread_id": "t10", "body": "Friday?"}, call_id="call-2")
    second = proposed(run(fake_openai, rpc, other))

    waiting = {card["id"] for card in rpc.call("approval.list")["cards"]}
    assert waiting == {first["id"], second["id"]}


def test_a_reply_the_user_changed_stays_and_the_newer_one_is_not_proposed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    # The user had Atlas reword it (approval.revise): what it shows now is theirs.
    with connect() as database:
        changed = {**first_payload(database, first["id"]), "body": "Tuesday at 11."}
        approvals.revise(database, first["id"], changed)
    run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works."))

    waiting = rpc.call("approval.list")["cards"]
    assert [card["id"] for card in waiting] == [first["id"]]
    said = output_of(fake_openai, "call-2")
    assert "approval_id" not in said
    assert "changed" in said["error"]
    assert "Tuesday at 11." in json.dumps(said)


def test_atlas_keeps_one_draft_of_its_own_per_thread_updating_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.", tool="SaveEmailDraft"))
    run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works.", tool="SaveEmailDraft"))

    [draft] = fake_google.drafts(ACCOUNT)
    assert (draft.thread_id, draft.body()) == ("t9", "Wednesday at 3 works.\n")
    assert "updated" in output_of(fake_openai, "call-2")["message"]


def test_a_draft_the_user_reworded_is_left_as_they_have_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.", tool="SaveEmailDraft"))
    [draft_id] = fake_google.mailbox(ACCOUNT).draft_ids
    fake_google.reword_draft(ACCOUNT, draft_id, "Tuesday at 11 works, see you then.")
    run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works.", tool="SaveEmailDraft"))

    [draft] = fake_google.drafts(ACCOUNT)
    assert draft.body() == "Tuesday at 11 works, see you then.\n"
    said = output_of(fake_openai, "call-2")
    assert "changed" in said["error"]
    assert "Nothing was saved" in said["error"]


def test_a_draft_the_user_sent_or_deleted_is_saved_afresh(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.", tool="SaveEmailDraft"))
    fake_google.clear_drafts(ACCOUNT)
    run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works.", tool="SaveEmailDraft"))

    [draft] = fake_google.drafts(ACCOUNT)
    assert draft.body() == "Wednesday at 3 works.\n"
    assert "Saved to the drafts" in output_of(fake_openai, "call-2")["message"]


def test_a_run_reading_the_thread_hears_what_already_waits_about_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    with closing(connect()) as database:
        task = asked(database, "Keep the Brightwater renewal moving", now=NOW)
        open_items.add(
            database,
            {
                "goal_key": "brightwater-renewal",
                "text": "Agree renewal terms with Daniel.",
                "done_when": "Daniel signs the renewal.",
                "next": "Offer Daniel a call.",
                "waiting_on": "user",
                "check_at": NOW + 3600,
                "people": ["Daniel Ross <daniel@brightwater.com>"],
            },
            evidence="Daniel asked to talk terms.",
            task_id=task.id,
            now=NOW,
        )
    read = ToolCall("ReadEmailThread", {"thread_id": "t9"}, call_id="call-2")
    run(fake_openai, rpc, read)

    said = output_of(fake_openai, "call-2")
    [waiting] = said["waiting_cards"]
    assert waiting["approval_id"] == first["id"]
    assert waiting["words"].startswith("Tuesday at 10 works.")
    [item] = said["open_items"]
    assert item["text"] == "Agree renewal terms with Daniel."


def test_a_reply_the_user_has_open_in_its_editor_stays_and_the_newer_one_is_not_proposed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    # The user opened the card's editor and is typing: their words live only in the app.
    held = rpc.call(
        "approval.editing", {"approval_id": first["id"], "editor": "editor-1", "editing": True}
    )
    assert held["held_for_seconds"] > 0
    run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works."))

    waiting = rpc.call("approval.list")["cards"]
    assert [card["id"] for card in waiting] == [first["id"]]
    said = output_of(fake_openai, "call-2")
    assert "approval_id" not in said
    assert "stays as they left it" in said["error"]
    assert [each["approval_id"] for each in said["waiting"]] == [first["id"]]


def test_a_reply_whose_editor_the_user_closed_is_replaced_as_any_other(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = proposed(run(fake_openai, rpc, reply("call-1", "Tuesday at 10 works.")))
    hold = {"approval_id": first["id"], "editor": "editor-1"}
    rpc.call("approval.editing", {**hold, "editing": True})
    released = rpc.call("approval.editing", {**hold, "editing": False})
    assert released["held_for_seconds"] == 0
    second = proposed(run(fake_openai, rpc, reply("call-2", "Wednesday at 3 works.")))

    waiting = rpc.call("approval.list")["cards"]
    assert [card["id"] for card in waiting] == [second["id"]]
