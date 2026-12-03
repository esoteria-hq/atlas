"""Any file Atlas can reach goes in an email: a file the rep sent in this chat, a file Atlas made,
a file posted in Slack or in another account's Drive. The card names each one as it was when the
card was made, and Send attaches exactly those bytes, or sends nothing and says which file changed
or is gone."""

import base64
import hashlib
import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import approvals, db, message_files
from tests.api.action_decisions import commit
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import ESOTERIA, connect_esoteria
from tests.api.test_ws_approvals import card_of, updates_until_settled
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import DriveFile, Mail
from tests.fakes.slack_content import SlackFile

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
OTHER = "rowan.holland@example.com"
TO_SAM = {"to": ["sam@acme.com"], "subject": "Price list", "body": "Here it is, Sam."}
TO_SARAH = {"to": ["sarah@acme.com"], "subject": "Our proposal", "body": "Attached, Sarah."}
PRICES = b"Plan,Price\nTeam,4200\nEnterprise,42000\n"
PDF = "application/pdf"
REPORT = b"%PDF-1.7 the quarter's numbers"
CONTRACT = b"%PDF-1.7 the signed contract"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def ask(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    session_id: str,
    words: str,
    email: Json,
    *files: str,
    tool: str = "email_send",
) -> list[Json]:
    """The rep's message in `session_id`, carrying `files`, in a run where the model calls `tool`
    with `email`; the run's events."""
    fake_openai.reply(ToolCall(tool, email, call_id="call-1"))
    fake_openai.reply("It's waiting for your Send.")
    params = {
        "session_id": session_id,
        "text": f"{words} {json.dumps(email)}",
        "file_ids": [*files],
    }
    assert rpc.call("prompt.submit", params)["status"] == "streaming"
    return rpc.events_until_complete(session_id=session_id)


def attached_to(fake_google: FakeGoogle) -> dict[str, tuple[str, object]]:
    """Each file the one email sent carried: its media type and exact bytes, by name."""
    [sent] = fake_google.sent(ACCOUNT)
    return {
        str(part.get_filename()): (part.get_content_type(), part.get_payload(decode=True))
        for part in sent.message.iter_attachments()
    }


def test_a_file_the_rep_sent_goes_out_with_the_email(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    email = {**TO_SAM, "attachments": [{"message_file_id": prices}]}

    events = ask(fake_openai, rpc, session, "Email this to Sam:", email, prices)

    assert card_of(events)["email"]["attached"] == [
        {"name": "prices.csv", "size": len(PRICES), "source": "message_file"}
    ]
    assert fake_google.sent(ACCOUNT) == []
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert attached_to(fake_google) == {"prices.csv": ("text/csv", PRICES)}


def test_a_draft_carries_a_file_the_rep_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    email = {**TO_SAM, "attachments": [{"message_file_id": prices}]}

    ask(fake_openai, rpc, session, "Draft this for Sam:", email, prices, tool="SaveEmailDraft")

    [draft] = fake_google.drafts(ACCOUNT)
    assert [
        (part.get_filename(), part.get_payload(decode=True))
        for part in draft.message.iter_attachments()
    ] == [("prices.csv", PRICES)]
    assert fake_google.sent(ACCOUNT) == []


def test_a_file_sent_in_another_chat_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    elsewhere = rpc.call("session.create")["session_id"]
    prices = upload(rpc, elsewhere, "prices.csv", PRICES, "text/csv", chunk=16)
    email = {**TO_SAM, "attachments": [{"message_file_id": prices}]}

    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "Email it:", email)

    assert not any(event["type"] == "approval.request" for event in events)
    step = next(e["payload"] for e in events if e["type"] == "tool.complete")
    assert step["ok"] is False
    said = tool_output(fake_openai, "call-1")["error"]
    assert said.startswith(f"No file '{prices}' was sent in this chat")


def test_a_file_whose_chat_was_deleted_since_the_card_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    email = {**TO_SAM, "attachments": [{"message_file_id": prices}]}
    events = ask(fake_openai, rpc, session, "Email this to Sam:", email, prices)
    # Deleting the chat deletes its files first, while its card is still being sent.
    with closing(db.connect()) as database:
        message_files.delete_session(database, session)

    done = commit(fake_openai, rpc, events)

    assert (done["status"], done["problem"]) == (
        "failed",
        "prices.csv is gone: the chat it was sent in was deleted. Nothing was sent.",
    )
    assert fake_google.sent(ACCOUNT) == []


def test_a_file_posted_in_slack_goes_out_with_the_email(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    fake_slack.content(ESOTERIA).add(SlackFile("F0TERMS", "terms.pdf", CONTRACT))
    link = "https://esoteria.slack.com/files/U0RAJ/F0TERMS/terms.pdf"
    email = {**TO_SARAH, "attachments": [{"file_id": link}]}

    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "Email it:", email)

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert attached_to(fake_google) == {"terms.pdf": ("application/pdf", CONTRACT)}


def test_a_file_in_another_accounts_drive_goes_out_with_the_email(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, OTHER)
    fake_google.drive(OTHER).add(DriveFile("contract", "Contract.pdf", PDF, content=CONTRACT))
    files = [{"file_id": "contract", "account": OTHER}]
    email = {**TO_SARAH, "account": ACCOUNT, "attachments": files}

    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "Email it:", email)

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert attached_to(fake_google) == {"Contract.pdf": ("application/pdf", CONTRACT)}


def test_an_emails_attachment_is_forwarded_with_the_email(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "t1",
            "Priya <priya@acme.com>",
            "Contract",
            attachments=[("contract.pdf", len(CONTRACT))],
            files={"contract.pdf": CONTRACT},
        )
    )
    files = [{"message_id": "t1-1", "attachment_id": "att-contract.pdf"}]
    email = {**TO_SARAH, "to": ["legal@esoteria.ai"], "attachments": files}

    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "Forward it:", email)

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert attached_to(fake_google) == {"contract.pdf": ("application/pdf", CONTRACT)}


def test_a_card_made_before_file_sources_still_sends_its_files(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
    connected: str,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/q3-report.pdf", REPORT)
    fake_google.drive(ACCOUNT).add(DriveFile("contract", "Contract.pdf", PDF, content=CONTRACT))
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Hello.")
    rpc.submit(session, "Hello")
    old_shape = [
        {
            "source": "cloud_computer",
            "path": "work/q3-report.pdf",
            "name": "q3-report.pdf",
            "size": len(REPORT),
            "digest": hashlib.sha256(REPORT).hexdigest(),
            "task_id": None,
            "epoch": None,
        },
        {"source": "file", "file_id": "contract", "name": "Contract.pdf"},
    ]
    with closing(db.connect()) as database:
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="old-call",
            connection_id=connected,
            account=ACCOUNT,
            kind="email.send",
            payload={**TO_SARAH, "cc": [], "bcc": [], "attachments": old_shape},
            summary="Email to sarah@acme.com: Our proposal",
            now=1791558000,
        )

    rpc.call("approval.decide", {"approval_id": card.id, "decision": "approve"})

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert attached_to(fake_google) == {
        "q3-report.pdf": ("application/pdf", REPORT),
        "Contract.pdf": ("application/pdf", CONTRACT),
    }


def test_files_over_what_one_email_carries_are_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/call-1.mp4", bytes(13 * 1024 * 1024))
    fake_cloud_computer.file("work/call-2.mp4", bytes(13 * 1024 * 1024))
    files = [{"path": "work/call-1.mp4"}, {"path": "work/call-2.mp4"}]

    events = ask(
        fake_openai,
        rpc,
        rpc.call("session.create")["session_id"],
        "Email both calls to Sarah:",
        {**TO_SARAH, "attachments": files},
    )

    assert not any(event["type"] == "approval.request" for event in events)
    said = tool_output(fake_openai, "call-1")["error"]
    assert said == (
        "The attachments come to 26 MB, too big for one email (24 MB at most in all). Offer to"
        " put them in the user's Drive with UploadFile and send the link in the email"
        " instead."
    )
    assert not any(request.path == "/files/read" for request in fake_cloud_computer.requests)


def test_a_file_in_the_chats_task_folder_goes_out_with_the_email(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    fake_google: FakeGoogle,
) -> None:
    name_cloud_computer()
    # The fake answers a path as the engine sends it; the cloud computer reads one relative to
    # the task folder sent with it.
    fake_cloud_computer.file("q3-report.pdf", REPORT)
    email = {**TO_SARAH, "attachments": [{"path": "q3-report.pdf"}]}

    events = ask(
        fake_openai, rpc, rpc.call("session.create")["session_id"], "Email the report:", email
    )

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert attached_to(fake_google) == {"q3-report.pdf": (PDF, REPORT)}
    asked = [
        r.body for r in fake_cloud_computer.requests if r.path in ("/files/info", "/files/read")
    ]
    assert [body.get("folder") for body in asked] == [
        "chats/Email the report to sarah acme.com"
    ] * len(asked)
    assert len(asked) >= 2


def make_proposal(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    """A one-page proposal for Acme, made by WriteDocument: the published file."""
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "Acme proposal.pdf", "blocks": [{"text": "Annual contract: 42000."}]},
    )
    return made.result["file"]


def test_a_file_atlas_made_goes_out_with_the_email(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    proposal = make_proposal(fake_openai, rpc)
    made = base64.b64decode(rpc.call("artifact.read", {"id": proposal["id"]})["data"])
    email = {**TO_SARAH, "attachments": [{"published_id": proposal["id"]}]}
    session = rpc.call("session.create")["session_id"]

    events = ask(fake_openai, rpc, session, "Email the proposal to Sarah:", email)

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert attached_to(fake_google) == {"Acme proposal.pdf": ("application/pdf", made)}


def test_a_file_atlas_made_that_changed_since_the_card_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    proposal = make_proposal(fake_openai, rpc)
    email = {**TO_SARAH, "attachments": [{"published_id": proposal["id"]}]}
    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "Email it:", email)
    kept = paths.published_dir() / proposal["id"]
    kept.write_bytes(bytes(len(kept.read_bytes())))

    done = commit(fake_openai, rpc, events)

    assert (done["status"], done["problem"]) == (
        "failed",
        "Acme proposal.pdf changed since the card was made. Nothing was sent.",
    )
    assert fake_google.sent(ACCOUNT) == []


def opened(rpc: Rpc, card: Json, index: int) -> bytes:
    """The card's attachment at `index` as the side pane reads it, a chunk at a time."""
    chunks: list[bytes] = []
    offset = 0
    while True:
        read = rpc.call(
            "approval.card_file", {"approval_id": card["id"], "index": index, "offset": offset}
        )
        chunks.append(base64.b64decode(read["data"]))
        offset = read["next_offset"]
        if read["eof"]:
            return b"".join(chunks)


def test_the_card_opens_a_file_the_rep_sent_and_a_file_atlas_made(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    proposal = make_proposal(fake_openai, rpc)
    made = base64.b64decode(rpc.call("artifact.read", {"id": proposal["id"]})["data"])
    session = rpc.call("session.create")["session_id"]
    prices = upload(rpc, session, "prices.csv", PRICES, "text/csv", chunk=16)
    files = [{"message_file_id": prices}, {"published_id": proposal["id"]}]

    events = ask(fake_openai, rpc, session, "Email both:", {**TO_SAM, "attachments": files}, prices)

    card = card_of(events)
    assert card["email"]["attached"] == [
        {"name": "prices.csv", "size": len(PRICES), "source": "message_file"},
        {"name": "Acme proposal.pdf", "size": len(made), "source": "published"},
    ]
    assert (opened(rpc, card, 0), opened(rpc, card, 1)) == (PRICES, made)


def test_the_card_says_a_file_atlas_made_changed_instead_of_opening_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    proposal = make_proposal(fake_openai, rpc)
    email = {**TO_SARAH, "attachments": [{"published_id": proposal["id"]}]}
    events = ask(fake_openai, rpc, rpc.call("session.create")["session_id"], "Email it:", email)
    kept = paths.published_dir() / proposal["id"]
    kept.write_bytes(bytes(len(kept.read_bytes())))

    with pytest.raises(RpcError) as refused:
        opened(rpc, card_of(events), 0)

    assert refused.value.message == "Acme proposal.pdf changed since the card was made."
