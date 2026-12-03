"""Sharing files in a Slack message: slack_send takes files from Drive, OneDrive, an email or Slack
itself (any other file in the file shape: `test_ws_slack_send_any_file.py`), the card lists their
names, and Approve uploads them through Slack's three steps so the words and the files arrive as
one message, in the thread when it is a reply."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.slack_cards import (
    ASKED,
    ASKED_LINK,
    ESOTERIA,
    action_outcome,
    connect_esoteria,
    propose,
    tool_output,
)
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import DriveFile, Mail
from tests.fakes.slack_content import SlackFile
from tests.fakes.slack_uploads import Completion

type Json = dict[str, Any]

REP = "rowan@example.com"  # allow-word: rep
OUTLOOK = "rowan@contoso.com"
DECK = b"%PDF-1.4 the Acme proposal"


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


@pytest.fixture
def drive(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    """Rowan's Google account, whose Drive holds the Acme proposal."""
    connect_google(rpc, browser, fake_google, REP)
    fake_google.drive(REP).add(
        DriveFile("d2", "Acme proposal.pdf", "application/pdf", content=DECK)
    )


@pytest.mark.usefixtures("drive")
def test_a_drive_file_and_the_words_arrive_as_one_message(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _, _events = propose(
        fake_openai,
        rpc,
        {
            "channel": "#deals",
            "text": "The deck, <@U0SAM>.",
            "files": [{"file_id": "d2", "account": REP}],
        },
    )

    updates = [action_outcome(_events)]

    assert tool_output(fake_openai)["files"] == ["Acme proposal.pdf"]

    [asked] = fake_slack.calls("files.getUploadURLExternal")

    assert asked.form == {"filename": "Acme proposal.pdf", "length": str(len(DECK))}

    assert fake_slack.uploads.received == {"F0UP1": DECK}

    assert fake_slack.uploads.completed == [
        Completion("C0DEALS", None, "The deck, <@U0SAM>.", [("F0UP1", "Acme proposal.pdf")])
    ]

    assert fake_slack.calls("chat.postMessage") == []

    assert [
        (post.user, post.text, post.files)
        for post in fake_slack.content(ESOTERIA).posts
        if post.channel_id == "C0DEALS"
    ] == [("U0ROWAN", "The deck, <@U0SAM>.", (("F0UP1", "Acme proposal.pdf"),))]

    assert (updates[-1]["status"], updates[-1]["link"]) == (
        "sent",
        "https://esoteria.slack.com/archives/C0DEALS/p1791558000000001",
    )


def test_a_slack_file_shared_in_a_reply_lands_in_the_thread_with_the_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(SlackFile("F0TERMS", "terms.pdf", b"%PDF terms"))

    _, _events = propose(
        fake_openai,
        rpc,
        {
            "link": ASKED_LINK,
            "text": "Here are the terms.",
            "files": [{"file_id": "https://esoteria.slack.com/files/U0RAJ/F0TERMS/terms.pdf"}],
        },
    )

    updates = [action_outcome(_events)]

    assert fake_slack.uploads.received == {"F0UP1": b"%PDF terms"}

    assert fake_slack.uploads.completed == [
        Completion("C0ACME", ASKED, "Here are the terms.", [("F0UP1", "terms.pdf")])
    ]

    [reply] = [p for p in fake_slack.content(ESOTERIA).posts if p.text == "Here are the terms."]

    assert (reply.channel_id, reply.thread_ts, reply.files) == (
        "C0ACME",
        ASKED,
        (("F0UP1", "terms.pdf"),),
    )

    assert (
        updates[-1]["link"]
        == "https://esoteria.slack.com/archives/C0ACME/p1791558000000001?thread_ts=1791554400.000100&cid=C0ACME"
    )


def test_a_onedrive_file_and_an_email_attachment_go_together_from_their_own_accounts(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, REP)

    contract = b"%PDF the signed contract"

    fake_google.mailbox(REP).add(
        Mail(
            "t1",
            "Priya <priya@acme.com>",
            "Contract",
            attachments=[("contract.pdf", len(contract))],
            files={"contract.pdf": contract},
        )
    )

    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)

    pricing = b"PK pricing workbook"

    fake_microsoft.drive(OUTLOOK).add(OneDriveFile("i1", "Pricing.xlsx", pricing))

    _, _events = propose(
        fake_openai,
        rpc,
        {
            "people": ["Priya Rao"],
            "text": "Both, as promised.",
            "files": [
                {"file_id": "drive-1/i1", "account": OUTLOOK},
                {"message_id": "t1-1", "attachment_id": "att-contract.pdf", "account": REP},
            ],
        },
    )

    updates = [action_outcome(_events)]

    assert [r.form for r in fake_slack.calls("files.getUploadURLExternal")] == [
        {"filename": "Pricing.xlsx", "length": str(len(pricing))},
        {"filename": "contract.pdf", "length": str(len(contract))},
    ]

    assert fake_slack.uploads.received == {"F0UP1": pricing, "F0UP2": contract}

    assert fake_slack.uploads.completed == [
        Completion(
            "DU0PRIYA",
            None,
            "Both, as promised.",
            [("F0UP1", "Pricing.xlsx"), ("F0UP2", "contract.pdf")],
        )
    ]

    assert updates[-1]["status"] == "sent"


GB = 1024 * 1024 * 1024


@pytest.mark.parametrize(
    ("files", "refusal"),
    [
        (
            [{"file_id": "F0VIDEO"}],
            "The files come to 2048 MB; Atlas shares at most 100 MB in one Slack message. Share"
            " fewer or smaller files, or put a link to them in the message.",
        ),
        (
            [{"file_id": "F0LINKED"}],
            "Roadmap is kept outside Slack, which holds only a link to it, so Atlas can't take it"
            " from Slack. Put its link in the message instead.",
        ),
        (
            [{"file_id": "F0TERMS"}] * 11,
            "A Slack message from Atlas shares at most 10 files.",
        ),
        (
            [{"file_id": "F0NOWHERE"}],
            "Slack has no file F0NOWHERE in Esoteria, or the user can't see it.",
        ),
        (
            [{"name": "terms.pdf"}],
            "Name each file one way: {message_file_id} a file the user sent in this chat,"
            " {published_id} a file Atlas made, {path} a file on your cloud computer (in the task"
            " folder, or ~/…), {file_id, account} a Drive or OneDrive file from"
            " SearchConnectedFiles or a Slack file's id (F…) or link, or {message_id,"
            " attachment_id, account} an email's attachment from ReadEmailThread.",
        ),
    ],
)
def test_files_atlas_cant_share_are_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, files: list[Json], refusal: str
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackFile("F0TERMS", "terms.pdf", b"%PDF terms"),
        SlackFile("F0VIDEO", "demo.mp4", b"", mimetype="video/mp4", size=2 * GB),
        SlackFile("F0LINKED", "Roadmap", external=True),
    )

    _, events = propose(fake_openai, rpc, {"channel": "#deals", "text": "Here.", "files": files})

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {"error": refusal}

    assert fake_slack.calls("files.getUploadURLExternal") == []


@pytest.mark.usefixtures("drive")
def test_a_drive_folder_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.drive(REP).add(DriveFile("f1", "Acme", "application/vnd.google-apps.folder"))

    _, events = propose(
        fake_openai,
        rpc,
        {"channel": "#deals", "text": "Here.", "files": [{"file_id": "f1", "account": REP}]},
    )

    assert "approval.request" not in [e["type"] for e in events]

    assert tool_output(fake_openai) == {"error": "Acme is a folder, not a file."}
