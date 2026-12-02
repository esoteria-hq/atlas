"""A text carries files: each pinned before the card, which shows it and lets the rep take it off;
after Send each is staged on the conversation's Mac in 1 MiB chunks into Atlas's folder in
Messages' attachments, then the words and each staged file go, and a file the Mac can't confirm
leaves the card unknown, never sent again. An SMS conversation takes pictures only."""

import base64
import json
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.imessage import ImessageService
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.approvals import text_files
from atlas.approvals.approvals import UNKNOWN_TEXT
from tests.api.fake_mac import FakeMac, mac_on_the_line, tool_output
from tests.api.message_uploads import PIXEL, upload
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

PRIYA = "+15551234567"
WITH_PRIYA = {"chat_id": "42", "name": PRIYA, "group": False, "people": [PRIYA]}
NEWEST = {
    "chat_id": "42",
    "chat": PRIYA,
    "group": False,
    "sender": PRIYA,
    "from_me": False,
    "sent": "2026-10-09T09:00:00.000Z",
    "service": "iMessage",
    "text": "Can you send the one-pager?",
}
MIB = 1024 * 1024
# Past one chunk, so it is staged in two.
ONE_PAGER = b"%PDF-1.7 " + bytes(range(256)) * (6 * 1024)
PHOTO = PIXEL
ATTACHMENTS = "/Users/vivek/Library/Messages/Attachments/Atlas"

type Sent = tuple[str, bytes, str]


def proposed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    mac: FakeMac,
    files: list[Sent],
    text: str | None = "Here's the one-pager.",
    conversation: Json = WITH_PRIYA,
    newest: Json = NEWEST,
) -> list[Json]:
    """The rep sent `files` in a new chat and Atlas called imessage_send with them (and `text`)
    to Priya, the Mac answering with `conversation` and its `newest` text: the run's events."""
    session = rpc.call("session.create")["session_id"]
    ids = [upload(rpc, session, name, content, media, chunk=MIB) for name, content, media in files]
    called: Json = {"person": PRIYA, "files": [{"message_file_id": each} for each in ids]}
    if text is not None:
        called["text"] = text
    fake_openai.reply(ToolCall("imessage_send", called, call_id="call-1"))
    fake_openai.reply("It's waiting for your Send.")
    asked = "Perform imessage_send with these requested arguments: " + json.dumps(called)
    params = {"session_id": session, "text": asked, "file_ids": ids}
    assert rpc.call("prompt.submit", params)["status"] == "streaming"
    ask = mac.next_ask()
    assert ask["method"] == "imessage.read"
    mac.answer(ask, {"conversation": conversation, "messages": [newest], "more": False})
    return rpc.events_until_complete(session_id=session)


def staged_then_sent(mac: FakeMac) -> tuple[dict[str, bytes], list[Json], Json]:
    """Answer each imessage.stage ask as the Mac would, until the imessage.send ask: the bytes
    staged at each path, each stage ask's params, and the send ask."""
    staged: dict[str, bytes] = {}
    stages: list[Json] = []
    while (ask := mac.next_ask())["method"] == "imessage.stage":
        params = ask["params"]
        stages.append(params)
        path = f"{ATTACHMENTS}/{params['card']}/{params['name']}"
        staged[path] = staged.get(path, b"") + base64.b64decode(params["data"])
        mac.answer(ask, {"path": path})
    assert ask["method"] == "imessage.send"
    return staged, stages, ask


def test_a_file_is_staged_in_chunks_on_the_mac_then_sent_after_the_words(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(
            proposed(fake_openai, rpc, mac, [("One-pager.pdf", ONE_PAGER, "application/pdf")])
        )
        assert card["text_message"]["attached"] == [
            {"name": "One-pager.pdf", "size": len(ONE_PAGER), "source": "message_file"}
        ]
        assert tool_output(fake_openai)["files"] == ["One-pager.pdf"]

        decide(rpc, card, "approve")
        staged, stages, send = staged_then_sent(mac)

        path = f"{ATTACHMENTS}/{card['id']}/One-pager.pdf"
        assert staged == {path: ONE_PAGER}
        assert [(each["offset"], each["end"]) for each in stages] == [(0, False), (MIB, True)]
        assert send["params"] == {
            "chat_id": "42",
            "to": PRIYA,
            "text": "Here's the one-pager.",
            "files": [path],
        }
        mac.answer(send, {"sent_to": PRIYA, "confirmed": True})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_the_cards_file_opens_from_the_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(proposed(fake_openai, rpc, mac, [("card.png", PHOTO, "image/png")]))

    read = rpc.call(
        "approval.card_file", {"approval_id": card["id"], "index": 0, "name": "card.png"}
    )

    assert (base64.b64decode(read["data"]), read["media_type"]) == (PHOTO, "image/png")


def test_a_text_without_words_carries_its_file_alone(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        events = proposed(fake_openai, rpc, mac, [("card.png", PHOTO, "image/png")], text=None)
        card = card_of(events)
        assert card["text_message"]["text"] == ""

        decide(rpc, card, "approve")
        staged, _, send = staged_then_sent(mac)

        assert list(staged.values()) == [PHOTO]
        assert send["params"]["text"] == ""
        assert send["params"]["files"] == list(staged)
        mac.answer(send, {"sent_to": PRIYA, "confirmed": True})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_words_cleared_while_a_file_stays_send_the_file_alone(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(proposed(fake_openai, rpc, mac, [("card.png", PHOTO, "image/png")]))

        decided = decide(rpc, card, "approve", {"text": "  "})
        _, _, send = staged_then_sent(mac)

        assert decided["text_message"]["text"] == ""
        assert send["params"]["text"] == ""
        mac.answer(send, {"sent_to": PRIYA, "confirmed": True})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_two_files_of_one_name_are_staged_apart(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    pdf = "application/pdf"
    files = [("One-pager.pdf", ONE_PAGER, pdf), ("One-pager.pdf", b"%PDF-1.7 v2", pdf)]
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(proposed(fake_openai, rpc, mac, files))
        decide(rpc, card, "approve")
        staged, _, send = staged_then_sent(mac)

        names = [path.rsplit("/", 1)[1] for path in send["params"]["files"]]
        assert names == ["One-pager.pdf", "One-pager 2.pdf"]
        assert list(staged.values()) == [ONE_PAGER, b"%PDF-1.7 v2"]
        mac.answer(send, {"sent_to": PRIYA, "confirmed": True})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_a_send_the_mac_cant_confirm_is_unknown_and_never_sent_again(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        events = proposed(fake_openai, rpc, mac, [("card.png", PHOTO, "image/png")])
        card = card_of(events)
        decide(rpc, card, "approve")
        _, _, send = staged_then_sent(mac)
        mac.answer(send, {"sent_to": PRIYA, "confirmed": False})

        done = updates_until_settled(rpc)[-1]
        assert (done["status"], done["problem"]) == ("unknown", UNKNOWN_TEXT)
        [task] = rpc.call("task.list", {"session_id": card["session_id"]})["tasks"]
        assert task["wait_reason"] == "reconciliation"
        assert not rpc.call("task.continue", {"task_id": task["id"]})["accepted"]
        assert mac.asks_nothing_for(0.5)


def test_every_file_taken_off_sends_just_the_words(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    pdf = "application/pdf"
    files = [("One-pager.pdf", ONE_PAGER, pdf), ("Pricing.pdf", b"%PDF-1.7 prices", pdf)]
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(proposed(fake_openai, rpc, mac, files))

        decided = decide(rpc, card, "approve", {"files": []})
        send = mac.next_ask()

        assert decided["text_message"]["attached"] == []
        assert (send["method"], send["params"]) == (
            "imessage.send",
            {"chat_id": "42", "to": PRIYA, "text": "Here's the one-pager."},
        )
        mac.answer(send, {"sent_to": PRIYA})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_taking_the_only_file_off_a_text_without_words_is_refused(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        events = proposed(fake_openai, rpc, mac, [("card.png", PHOTO, "image/png")], text=None)

        with pytest.raises(RpcError) as refused:
            decide(rpc, card_of(events), "approve", {"files": []})

    assert (refused.value.code, refused.value.message) == (
        RpcErrorCode.INVALID_PARAMS,
        "Keep a file or write some words: there's nothing else to send.",
    )
    assert [card["status"] for card in rpc.call("approval.list")["cards"]] == ["pending"]


@pytest.mark.parametrize(
    ("conversation", "newest"),
    [
        ({**WITH_PRIYA, "service": "SMS"}, NEWEST),
        # A Mac on an older Atlas doesn't say the conversation's service: its newest text does.
        (WITH_PRIYA, {**NEWEST, "service": "SMS"}),
    ],
    ids=["said", "from-the-newest-text"],
)
def test_an_sms_conversation_takes_a_picture_and_refuses_another_file_before_any_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, conversation: Json, newest: Json
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        pdf = [("One-pager.pdf", ONE_PAGER, "application/pdf")]
        refused = proposed(fake_openai, rpc, mac, pdf, conversation=conversation, newest=newest)
        assert not any(event["type"] == "approval.request" for event in refused)
        assert tool_output(fake_openai) == {
            "error": f"One-pager.pdf can't go to {PRIYA}: it's an SMS conversation, and SMS"
            " takes only pictures. iMessage takes any file, but SMS doesn't: share it by email"
            " or a link instead."
        }

        photo = [("card.png", PHOTO, "image/png")]
        taken = proposed(fake_openai, rpc, mac, photo, conversation=conversation, newest=newest)
        assert card_of(taken)["text_message"]["attached"][0]["name"] == "card.png"


def test_the_services_a_texts_files_are_checked_for_are_the_ones_the_mac_names() -> None:
    assert get_args(text_files.Service.__value__) == get_args(ImessageService.__value__)


def test_a_mac_that_cant_stage_a_file_sends_nothing(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(proposed(fake_openai, rpc, mac, [("card.png", PHOTO, "image/png")]))
        decide(rpc, card, "approve")
        stage = mac.next_ask()
        assert stage["method"] == "imessage.stage"
        mac.refuse(stage, "failed", "The Mac's disk is full.")

        done = updates_until_settled(rpc)[-1]
        assert (done["status"], done["problem"]) == (
            "failed",
            "card.png: The Mac's disk is full. Nothing was sent.",
        )
        assert mac.asks_nothing_for(0.5)


def test_more_files_than_a_text_carries_are_refused_before_the_mac_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    called = {"person": PRIYA, "files": [{"message_file_id": "x"}] * 11, "text": "Hi"}
    fake_openai.reply(ToolCall("imessage_send", called, call_id="call-1"))
    fake_openai.reply("Too many.")
    session = rpc.call("session.create")["session_id"]
    asked = "Perform imessage_send with these requested arguments: " + json.dumps(called)
    with mac_on_the_line(client, "imessage"):
        rpc.call("prompt.submit", {"session_id": session, "text": asked})
        events = rpc.events_until_complete(session_id=session)

    assert not any(event["type"] == "approval.request" for event in events)
    assert tool_output(fake_openai) == {"error": "A text from Atlas carries at most 10 files."}
