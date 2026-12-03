"""Any file Atlas can reach goes in a Slack message: a file the rep sent in this chat, a file Atlas
made, a file on the cloud computer. The card names each one as it was when the card was made, and
Send uploads exactly those bytes and shares them with the words as one message, or shares nothing
and says which file changed or is gone. A card made before file sources still shares its files."""

import base64
import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import approvals, db, message_files
from atlas.store.connections import list_connections
from tests.api.action_decisions import commit
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.slack_cards import ESOTERIA, card_of, connect_esoteria, updates_until_settled
from tests.api.test_ws_email_files import make_proposal
from tests.api.tool_runs import tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import DriveFile
from tests.fakes.slack_content import SlackFile
from tests.fakes.slack_uploads import Completion

type Json = dict[str, Any]

REP = "rowan@example.com"  # allow-word: rep
PRICES = b"Plan,Price\nTeam,4200\nEnterprise,42000\n"
CHART = b"\x89PNG\r\n\x1a\n the pipeline by stage"
DECK = b"%PDF-1.4 the Acme proposal"
TERMS = b"%PDF terms"
TO_DEALS = {"channel": "#deals", "text": "The numbers."}


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def ask(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, message: Json, *files: str
) -> list[Json]:
    """The rep's message in `session_id`, carrying `files`, in a run where the model calls
    slack_send with `message`; the run's events."""
    fake_openai.reply(ToolCall("slack_send", message, call_id="call-1"))
    fake_openai.reply("It's waiting for your Send.")
    params = {
        "session_id": session_id,
        "text": f"Send this requested Slack message: {json.dumps(message)}",
        "file_ids": [*files],
    }
    assert rpc.call("prompt.submit", params)["status"] == "streaming"
    return rpc.events_until_complete(session_id=session_id)


def test_a_file_the_rep_sent_one_atlas_made_and_one_on_the_cloud_computer_go_as_one_message(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/pipeline.png", CHART)
    proposal = make_proposal(fake_openai, rpc)
    made = base64.b64decode(rpc.call("artifact.read", {"id": proposal["id"]})["data"])
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    files = [
        {"message_file_id": prices},
        {"published_id": proposal["id"]},
        {"path": "work/pipeline.png"},
    ]

    events = ask(fake_openai, rpc, session, {**TO_DEALS, "files": files}, prices)

    shown = [file["name"] for file in card_of(events)["slack"]["attached"]]
    assert shown == ["prices.csv", "Acme proposal.pdf", "pipeline.png"]
    assert fake_slack.calls("files.getUploadURLExternal") == []
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert fake_slack.uploads.received == {"F0UP1": PRICES, "F0UP2": made, "F0UP3": CHART}
    assert fake_slack.uploads.completed == [
        Completion(
            "C0DEALS",
            None,
            "The numbers.",
            [("F0UP1", "prices.csv"), ("F0UP2", "Acme proposal.pdf"), ("F0UP3", "pipeline.png")],
        )
    ]
    assert fake_slack.calls("chat.postMessage") == []


def test_cloud_computer_files_over_what_one_message_shares_are_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    calls = [f"work/call-{number}.mp4" for number in (1, 2, 3)]
    for path in calls:
        fake_cloud_computer.file(path, bytes(35 * 1024 * 1024))
    message = {**TO_DEALS, "files": [{"path": path} for path in calls]}

    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], message)

    assert not any(event["type"] == "approval.request" for event in events)
    assert tool_output(fake_openai, "call-1") == {
        "error": "The files come to 105 MB; Atlas shares at most 100 MB in one Slack message."
        " Share fewer or smaller files, or put a link to them in the message."
    }
    assert not any(request.path == "/files/read" for request in fake_cloud_computer.requests)


def test_more_files_than_one_message_shares_are_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    message = {**TO_DEALS, "files": [{"message_file_id": prices}] * 11}

    events = ask(fake_openai, rpc, session, message, prices)

    assert not any(event["type"] == "approval.request" for event in events)
    assert tool_output(fake_openai, "call-1") == {
        "error": "A Slack message from Atlas shares at most 10 files."
    }


def test_a_file_sent_in_another_chat_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    elsewhere = rpc.call("session.create")["session_id"]
    prices = upload(rpc, elsewhere, "prices.csv", PRICES, "text/csv", chunk=16)
    message = {**TO_DEALS, "files": [{"message_file_id": prices}]}

    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], message)

    assert not any(event["type"] == "approval.request" for event in events)
    assert tool_output(fake_openai, "call-1")["error"].startswith(
        f"No file '{prices}' was sent in this chat"
    )


def test_a_file_whose_chat_was_deleted_since_the_card_shares_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    events = ask(fake_openai, rpc, session, {**TO_DEALS, "files": [{"message_file_id": prices}]})
    # Deleting the chat deletes its files first, while its card is still being sent.
    with closing(db.connect()) as database:
        message_files.delete_session(database, session)

    done = commit(fake_openai, rpc, events)

    assert (done["status"], done["problem"]) == (
        "failed",
        "prices.csv is gone: the chat it was sent in was deleted. Nothing was shared.",
    )
    assert fake_slack.calls("files.getUploadURLExternal") == []


def test_a_file_atlas_made_that_changed_since_the_card_shares_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    proposal = make_proposal(fake_openai, rpc)
    message = {**TO_DEALS, "files": [{"published_id": proposal["id"]}]}
    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], message)
    kept = paths.published_dir() / proposal["id"]
    kept.write_bytes(bytes(len(kept.read_bytes())))

    done = commit(fake_openai, rpc, events)

    assert (done["status"], done["problem"]) == (
        "failed",
        "Acme proposal.pdf changed since the card was made. Nothing was shared.",
    )
    assert fake_slack.calls("files.getUploadURLExternal") == []


def test_a_cloud_computer_file_that_changed_since_the_card_shares_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/pipeline.png", CHART)
    message = {**TO_DEALS, "files": [{"path": "work/pipeline.png"}]}
    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], message)
    fake_cloud_computer.file("work/pipeline.png", CHART + b" redrawn")

    done = commit(fake_openai, rpc, events)

    assert (done["status"], done["problem"]) == (
        "failed",
        "pipeline.png changed since the card was made. Nothing was shared.",
    )
    assert fake_slack.calls("files.getUploadURLExternal") == []


def test_a_card_made_before_file_sources_still_shares_its_files(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    fake_google.drive(REP).add(
        DriveFile("d2", "Acme proposal.pdf", "application/pdf", content=DECK)
    )
    fake_slack.content(ESOTERIA).add(SlackFile("F0TERMS", "terms.pdf", TERMS))
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Hello.")
    rpc.submit(session, "Hello")
    with closing(db.connect()) as database:
        connections = {c.provider: c.id for c in list_connections(database)}
        # As a card named its files before file sources: no media type and no digest.
        old_shape = [
            {
                "source": "file",
                "connection_id": connections["google"],
                "account": REP,
                "file_id": "d2",
                "name": "Acme proposal.pdf",
                "size": len(DECK),
            },
            {
                "source": "slack",
                "connection_id": connections["slack"],
                "account": "Esoteria workspace",
                "file_id": "F0TERMS",
                "name": "terms.pdf",
                "size": len(TERMS),
            },
        ]
        destination = {
            "channel_id": "C0DEALS",
            "label": "#deals",
            "kind": "channel",
            "shared": False,
            "members": 2,
        }
        payload = {
            "workspace": "Esoteria",
            "workspace_address": "esoteria.slack.com",
            "destination": destination,
            "thread": None,
            "text": "The deck and the terms.",
            "people": {},
            "channels": {},
            "files": old_shape,
        }
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="old-call",
            connection_id=connections["slack"],
            account="Esoteria workspace",
            kind="slack.send",
            payload=payload,
            summary="Slack message to #deals in Esoteria",
            now=1791558000,
        )

    rpc.call("approval.decide", {"approval_id": card.id, "decision": "approve"})

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_slack.uploads.received == {"F0UP1": DECK, "F0UP2": TERMS}
    assert fake_slack.uploads.completed == [
        Completion(
            "C0DEALS",
            None,
            "The deck and the terms.",
            [("F0UP1", "Acme proposal.pdf"), ("F0UP2", "terms.pdf")],
        )
    ]
