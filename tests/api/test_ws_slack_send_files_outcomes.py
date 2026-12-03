"""What becomes of an approved Slack card that shares files: Failed, with nothing shared, when any
step before Slack is asked to share goes wrong (a file that can't be fetched, an upload Slack
refuses or doesn't answer, an upload address off Slack's files host, too many bytes); Failed with
Slack's reason when it refuses to share; Couldn't confirm when the sharing was cut off, never
tried again; and the card's link when Slack is slow to say where the files went."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.tools.step_words import shown_summary
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_cards import action_outcome, connect_esoteria, propose
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_data import DriveFile

type Json = dict[str, Any]

REP = "rowan@example.com"  # allow-word: rep
DECK = b"%PDF-1.4 the Acme proposal"
WITH_THE_DECK = {
    "channel": "#deals",
    "text": "The deck.",
    "files": [{"file_id": "d2", "account": REP}],
}


@pytest.fixture(autouse=True)
def connected(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, fake_google: FakeGoogle
) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    connect_google(rpc, browser, fake_google, REP)
    fake_google.drive(REP).add(
        DriveFile("d2", "Acme proposal.pdf", "application/pdf", content=DECK)
    )


def approved(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json = WITH_THE_DECK) -> Json:
    """The card the model proposed, approved and settled."""

    _, _events = propose(fake_openai, rpc, arguments)

    return action_outcome(_events)


def outcome(card: Json) -> tuple[str, str | None]:
    return card["status"], card["problem"]


@pytest.mark.parametrize("host", ["uploads.example.net", "uploads.slack.com", "slack.com"])
def test_an_upload_address_off_slacks_files_host_is_never_sent_the_file(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, host: str
) -> None:
    fake_slack.uploads.host = host

    settled = approved(fake_openai, rpc)

    assert outcome(settled) == (
        "failed",
        (
            "Acme proposal.pdf: Slack gave Atlas an upload address it doesn't "
            "trust. Nothing was shared."
        ),
    )

    assert [r for r in fake_slack.requests if r.url.path.startswith("/upload/")] == []

    assert fake_slack.calls("files.completeUploadExternal") == []

    assert fake_slack.uploads.completed == []


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        ("file_uploads_disabled", "This Slack workspace's admin has turned off sharing files."),
        (
            "file_uploads_except_images_disabled",
            "This Slack workspace's admin allows sharing only images.",
        ),
        ("file_type_not_allowed", "This Slack workspace doesn't allow that kind of file."),
        ("file_upload_size_restricted", "This Slack workspace doesn't allow files that large."),
        (
            "storage_limit_reached",
            "This Slack workspace has used up the file storage its plan allows.",
        ),
        (
            "user_is_external_guest",
            "The rep is a guest from another company in this Slack workspace, and guests can't"
            " share files there.",
        ),
    ],
)
def test_an_upload_slack_refuses_fails_and_shares_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, error: str, problem: str
) -> None:
    fake_slack.fail("files.getUploadURLExternal", error)

    settled = approved(fake_openai, rpc)

    said = shown_summary(f"Acme proposal.pdf: {problem} Nothing was shared.")
    assert outcome(settled) == ("failed", said)

    assert fake_slack.calls("files.completeUploadExternal") == []


def test_bytes_slack_wont_take_fail_and_share_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.uploads.status = 500

    settled = approved(fake_openai, rpc)

    assert outcome(settled) == (
        "failed",
        "Acme proposal.pdf: Slack didn't take the file (500). Nothing was shared.",
    )

    assert fake_slack.calls("files.completeUploadExternal") == []


@pytest.mark.parametrize("step", ["files.getUploadURLExternal", "the upload"])
def test_an_upload_cut_off_fails_since_nothing_was_shared_yet(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, step: str
) -> None:
    if step == "the upload":
        fake_slack.uploads.dropping = True
    else:
        fake_slack.drop(step)

    settled = approved(fake_openai, rpc)

    assert outcome(settled) == (
        "failed",
        "Acme proposal.pdf: Slack didn't answer. Nothing was shared.",
    )

    assert fake_slack.calls("files.completeUploadExternal") == []


def test_sharing_slack_refuses_fails_with_its_reason(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.fail("files.completeUploadExternal", "not_in_channel")

    settled = approved(fake_openai, rpc)

    assert outcome(settled) == (
        "failed",
        "You aren't in that Slack channel, so Atlas can't post in it.",
    )


def test_uncertain_file_share_pauses_without_uploading_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.drop("files.completeUploadExternal")
    # Nor can Slack then say whether it went: one Atlas finds by its words shows sent
    # (`tests/api/test_checked_slack_sends.py`).
    fake_slack.fail("conversations.history", "internal_error")
    session, _ = propose(fake_openai, rpc, WITH_THE_DECK)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] == "reconciliation"
    assert task["steps"][0]["status"] == "uncertain"
    assert rpc.call("task.continue", {"task_id": task["id"]})["accepted"] is False
    assert len(fake_slack.calls("files.completeUploadExternal")) == 1
    assert len(fake_slack.calls("files.getUploadURLExternal")) == 1


@pytest.mark.parametrize(
    ("answered", "listed", "link"),
    [
        (False, True, "https://esoteria.slack.com/archives/C0DEALS/p1791558000000001"),
        (False, False, "https://esoteria.slack.com/files/U0ROWAN/F0UP1/Acme proposal.pdf"),
    ],
)
def test_when_slack_is_slow_to_say_where_the_files_went_the_card_still_links_to_them(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    answered: bool,
    listed: bool,
    link: str,
) -> None:
    fake_slack.uploads.shares_answered = answered

    fake_slack.uploads.shares_listed = listed

    settled = approved(fake_openai, rpc)

    assert (settled["status"], settled["link"]) == ("sent", link)
