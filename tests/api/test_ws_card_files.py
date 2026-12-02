"""The files on an email or Slack card, taken off before Send: the rep's edit is the positions of
the card's files that stay, and what goes is exactly those stored files, in the card's order.
Anything else (a reorder, a file twice, a position the card hasn't, a file in place of a position)
is refused, and taking every file off sends the words alone. A Slack card's files open from the
card as an email card's do, each read by its place and name, so a file that moved up when one
before it came off is never read as another."""

import base64
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.action_decisions import commit, woken_told
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import connect_esoteria
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_email_files import attached_to, opened
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import DriveFile
from tests.fakes.slack_uploads import Completion

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
TO_SAM = {"to": ["sam@acme.com"], "subject": "Price list", "body": "Here it is, Sam."}
TO_DEALS = {"channel": "#deals", "text": "The numbers."}
PRICES = b"Plan,Price\nTeam,4200\nEnterprise,42000\n"
CONTRACT = b"%PDF-1.7 the signed contract"
PDF = "application/pdf"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    fake_google.drive(ACCOUNT).add(DriveFile("contract", "Contract.pdf", PDF, content=CONTRACT))
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


def proposed(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, asked: Json) -> tuple[str, list[Json]]:
    """A chat where the rep sent the price list and Atlas proposed `tool` with `asked`, carrying
    the price list and the contract from Drive: the session and the run's events."""
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    files = [{"message_file_id": prices}, {"file_id": "contract", "account": ACCOUNT}]
    called = {**asked, ("attachments" if tool == "email_send" else "files"): files}
    fake_openai.reply(ToolCall(tool, called, call_id="call-1"))
    fake_openai.reply("It's waiting for your Send.")
    params = {"session_id": session, "text": f"Send these: {json.dumps(called)}"}
    assert rpc.call("prompt.submit", {**params, "file_ids": [prices]})["status"] == "streaming"
    return session, rpc.events_until_complete(session_id=session)


def email_card(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, list[Json]]:
    return proposed(fake_openai, rpc, "email_send", TO_SAM)


def slack_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> list[Json]:
    connect_esoteria(rpc, browser, fake_slack)
    return proposed(fake_openai, rpc, "slack_send", TO_DEALS)[1]


def test_an_edit_keeping_one_of_two_files_sends_only_that_one(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = email_card(fake_openai, rpc)

    done = commit(fake_openai, rpc, events, edits={"files": [1]})

    assert (done["status"], done["edited"]) == ("sent", True)
    assert [file["name"] for file in done["email"]["attached"]] == ["Contract.pdf"]
    assert attached_to(fake_google) == {"Contract.pdf": (PDF, CONTRACT)}
    # Send wakes Atlas with which files went, by name (`api/chat_wakes.py`).
    told = woken_told(fake_openai.requests)
    assert "Send on your email draft card after editing it" in told
    assert "Attachments: Contract.pdf" in told


def test_an_edit_keeping_every_file_leaves_the_card_as_it_was(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = email_card(fake_openai, rpc)

    done = commit(fake_openai, rpc, events, edits={"files": [0, 1]})

    assert (done["status"], done["edited"]) == ("sent", False)
    assert attached_to(fake_google) == {
        "prices.csv": ("text/csv", PRICES),
        "Contract.pdf": (PDF, CONTRACT),
    }


def test_an_email_with_every_file_taken_off_goes_as_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = email_card(fake_openai, rpc)

    done = commit(fake_openai, rpc, events, edits={"files": [], "subject": "Prices"})

    assert (done["status"], done["email"]["attached"]) == ("sent", [])
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["Subject"] == "Prices"
    assert list(sent.message.iter_attachments()) == []


@pytest.mark.parametrize(
    ("kept", "why"),
    [
        ([1, 0], "The files stay in the card's order, each once."),
        ([0, 0], "The files stay in the card's order, each once."),
        ([2], "That file isn't on this card. Ask Atlas in the chat to add a file."),
        ([-1], "That file isn't on this card. Ask Atlas in the chat to add a file."),
    ],
    ids=["reordered", "twice", "past-the-end", "before-the-start"],
)
def test_an_edit_naming_files_other_than_the_cards_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, kept: list[int], why: str
) -> None:
    _, events = email_card(fake_openai, rpc)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"files": kept})

    assert (refused.value.code, refused.value.message) == (RpcErrorCode.INVALID_PARAMS, why)
    assert [card["status"] for card in rpc.call("approval.list")["cards"]] == ["pending"]
    assert fake_google.sent(ACCOUNT) == []


def test_a_file_in_place_of_a_position_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = email_card(fake_openai, rpc)
    forged = {"source": "published", "published_id": "elsewhere", "name": "invoice.pdf"}

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"files": [0, forged]})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert [card["status"] for card in rpc.call("approval.list")["cards"]] == ["pending"]
    assert fake_google.sent(ACCOUNT) == []


def test_a_slack_message_with_every_file_taken_off_posts_as_text(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    events = slack_card(fake_openai, rpc, browser, fake_slack)

    done = commit(fake_openai, rpc, events, edits={"files": []})

    assert (done["status"], done["slack"]["attached"]) == ("sent", [])
    [posted] = fake_slack.calls("chat.postMessage")
    assert (posted.form["channel"], posted.form["text"]) == ("C0DEALS", "The numbers.")
    assert fake_slack.calls("files.getUploadURLExternal") == []


def test_a_slack_edit_keeping_one_file_shares_it_with_the_reps_words(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    events = slack_card(fake_openai, rpc, browser, fake_slack)

    edits = {"text": "Just the contract.", "files": [1]}
    done = commit(fake_openai, rpc, events, edits=edits)

    assert done["status"] == "sent"
    assert [file["name"] for file in done["slack"]["attached"]] == ["Contract.pdf"]
    assert fake_slack.uploads.received == {"F0UP1": CONTRACT}
    assert fake_slack.uploads.completed == [
        Completion("C0DEALS", None, "Just the contract.", [("F0UP1", "Contract.pdf")])
    ]


def test_a_reordered_slack_edit_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    events = slack_card(fake_openai, rpc, browser, fake_slack)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"files": [1, 0]})

    assert refused.value.message == "The files stay in the card's order, each once."
    assert fake_slack.calls("chat.postMessage") == []
    assert fake_slack.uploads.completed == []


def test_a_slack_cards_files_show_and_open_from_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    card = card_of(slack_card(fake_openai, rpc, browser, fake_slack))

    assert card["slack"]["attached"] == [
        {"name": "prices.csv", "size": len(PRICES), "source": "message_file"},
        {"name": "Contract.pdf", "size": len(CONTRACT), "source": "file"},
    ]
    assert (opened(rpc, card, 0), opened(rpc, card, 1)) == (PRICES, CONTRACT)
    with pytest.raises(RpcError) as refused:
        opened(rpc, card, 2)
    assert refused.value.message == "That file isn't on this card."


def read(rpc: Rpc, card: Json, index: int, name: str) -> bytes:
    """The card's file at `index`, as the side pane reads it under `name`."""
    answer = rpc.call(
        "approval.card_file", {"approval_id": card["id"], "index": index, "name": name}
    )
    assert answer["eof"]
    return base64.b64decode(answer["data"])


def test_a_file_is_read_at_its_new_place_once_one_before_it_came_off(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = email_card(fake_openai, rpc)
    card = card_of(events)
    assert read(rpc, card, 0, "prices.csv") == PRICES
    with pytest.raises(RpcError) as moved:
        read(rpc, card, 0, "Contract.pdf")
    assert moved.value.message == (
        "The card's files changed since this one opened: open it from the card again."
    )

    commit(fake_openai, rpc, events, edits={"files": [1]})

    # The contract now sits where the price list was read a moment ago.
    assert read(rpc, card, 0, "Contract.pdf") == CONTRACT
