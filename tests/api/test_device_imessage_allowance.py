"""Recipient identity and the floor for sending one-to-one texts without a card."""

from typing import Any

from fastapi.testclient import TestClient

from atlas import config
from tests.api.campaign_reviews import after_the_wake
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

PRIYA = "+15551234567"
RULE = f"Send texts to {PRIYA} without a card"
PRIYAS: Json = {
    "chat_id": "42",
    "name": PRIYA,
    "group": False,
    "people": [PRIYA],
    "service": "iMessage",
}
GROUP: Json = {
    "chat_id": "43",
    "name": "Acme deal",
    "group": True,
    "people": [PRIYA, "sam@acme.com"],
    "service": "iMessage",
}


def _text(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    arguments: Json,
    conversation: Json | None = PRIYAS,
    *,
    goes: bool = False,
) -> tuple[list[Json], Json | None]:
    """A run that texts; the Mac answers the conversation (none: no such conversation yet) and,
    when the text `goes`, its send. The run's events and the send's ask."""
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "imessage_send", arguments)
        read = mac.next_ask()
        if conversation is None:
            mac.refuse(read, "not_found", "There's no such conversation in Messages.")
        else:
            mac.answer(read, {"conversation": conversation, "messages": [], "more": False})
        sent = None
        if goes:
            sent = mac.next_ask()
            mac.answer(sent, {"sent_to": PRIYA, "confirmed": True})
        events = rpc.events_until_complete()
    return events, sent


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _allow(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, person: str, chat: Json) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "SendIMessage", {"person": person, "body": "Hi"})
        mac.answer(mac.next_ask(), {"conversation": chat, "messages": [], "more": False})
        [card] = _cards(rpc.events_until_complete())
        assert card["always_allow"]
        decide(rpc, card, "always_allow")
        mac.answer(mac.next_ask(), {"sent_to": chat["people"][0], "confirmed": True})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    after_the_wake(rpc, card["session_id"])
    fake_openai.requests.clear()


def test_a_legacy_text_rule_cannot_skip_the_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.call("auto_review.add_rule", {"text": RULE, "kind": "allow_automatically"})
    events, _ = _text(client, rpc, fake_openai, {"person": PRIYA, "text": "Running late"})
    [card] = _cards(events)
    assert card["status"] == "pending"


def test_an_allowed_persons_text_of_words_alone_goes_with_no_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow(client, rpc, fake_openai, PRIYA, PRIYAS)

    events, sent = _text(
        client, rpc, fake_openai, {"person": PRIYA, "text": "Running late"}, goes=True
    )

    assert sent is not None
    assert (sent["method"], sent["params"]["text"]) == ("imessage.send", "Running late")
    assert all(card["status"] != "pending" for card in _cards(events))
    assert tool_output(fake_openai)["status"] == "sent"
    [recipient] = rpc.call("text_sends.read")["allowed_recipients"]
    assert recipient["handle"] == PRIYA


def test_removing_the_allowance_brings_the_card_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow(client, rpc, fake_openai, PRIYA, PRIYAS)
    rpc.call("text_sends.remove_recipient", {"handle": PRIYA})

    events, _ = _text(client, rpc, fake_openai, {"person": PRIYA, "text": "Running late"})

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("imessage.send", "pending")


def test_a_group_or_someone_not_allowed_keeps_the_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow(client, rpc, fake_openai, PRIYA, PRIYAS)

    to_group, _ = _text(client, rpc, fake_openai, {"chat_id": "43", "text": "Hi all"}, GROUP)
    to_someone_new, _ = _text(
        client, rpc, fake_openai, {"person": "+447700900123", "text": "Hi"}, None
    )

    for events in (to_group, to_someone_new):
        [card] = _cards(events)
        assert card["status"] == "pending"
    assert _cards(to_group)[0]["draft_rule"] is None


def test_a_new_recipient_must_be_a_phone_number_or_an_email(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    events, _ = _text(client, rpc, fake_openai, {"person": "Priya", "text": "Hi"}, None)

    assert _cards(events) == []
    assert "FindMacContacts" in tool_output(fake_openai)["error"]


def test_an_allowed_person_is_the_same_person_however_their_number_is_written(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("America/New_York")
    sam = "+14155550100"
    sams: Json = {**PRIYAS, "chat_id": "45", "name": sam, "people": [sam]}
    _allow(client, rpc, fake_openai, "(415) 555-0100", sams)

    events, sent = _text(
        client,
        rpc,
        fake_openai,
        {"person": "415.555.0100", "text": "Running late"},
        sams,
        goes=True,
    )

    assert sent is not None
    assert all(card["status"] != "pending" for card in _cards(events))


def test_a_person_in_another_country_with_the_same_last_digits_keeps_the_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """New Jersey's +1 551-234-5678 is allowed. A text asked for Mexico City's +52 55 1234 5678
    that the Mac matched to New Jersey's conversation (its last ten digits are the same) keeps its
    card, which shows who it would really go to."""
    new_jersey = "+15512345678"
    theirs: Json = {**PRIYAS, "chat_id": "46", "name": new_jersey, "people": [new_jersey]}
    _allow(client, rpc, fake_openai, new_jersey, theirs)

    events, _ = _text(
        client, rpc, fake_openai, {"person": "+52 55 1234 5678", "text": "Hola"}, theirs
    )

    [card] = _cards(events)
    assert (card["status"], card["text_message"]["people"]) == ("pending", [new_jersey])


def test_an_allowed_person_with_no_conversation_yet_keeps_the_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """With no conversation yet, the Mac may send over SMS when iMessage can't reach them, and an
    SMS keeps its card."""
    _allow(client, rpc, fake_openai, PRIYA, PRIYAS)

    events, _ = _text(client, rpc, fake_openai, {"person": PRIYA, "text": "Running late"}, None)

    [card] = _cards(events)
    assert card["status"] == "pending"


def test_a_number_without_its_country_is_read_in_the_users_region_or_refused(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("UTC")
    nowhere, _ = _text(client, rpc, fake_openai, {"person": "4155550100", "text": "Hi"}, None)
    assert _cards(nowhere) == []
    assert "international form" in tool_output(fake_openai)["error"]

    config.save_rep_timezone("America/Los_Angeles")
    events, _ = _text(client, rpc, fake_openai, {"person": "4155550100", "text": "Hi"}, None)

    [card] = _cards(events)
    assert card["text_message"]["people"] == ["+14155550100"]
