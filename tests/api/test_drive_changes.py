"""A shared Google document Atlas has read before reaches the Decision model as what changed since
that read, with who changed it, so a typo fixed reads as one word changed rather than the whole
document again; a document Atlas never read reaches it whole (ESO-242). Its comments new since
Atlas last read them come with it, a comment that changes nothing else included, and its open
comments the first time; a list of comments Drive refuses leaves the change as it was (ESO-243).
A comment past Drive's first page of a hundred reaches it, and so does one whose list Drive failed
on, once, when the change is read again (ESO-286)."""

import json
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.google_observers import position_key
from atlas.integrations.google_event_bindings import WHOLE_DRIVE
from atlas.store import source_wakes
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_automated_mail import ME, connected, decided
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_comments import DriveComment, DriveReply
from tests.fakes.google_data import GOOGLE_DOC, DriveFile
from tests.waits import HANG_GUARD

ROUTE = "e" * 32
DOCUMENT = "northwind-pilot-proposal"
DANA = "dana@northwind.io"
ASK = "Can you approve the pricing section by Thursday so legal can sign off?"
PROPOSAL = (
    "# Northwind pilot proposal\n\n"
    "Owner: Dana Reyes, Northwind. Shared with the Atlas account team.\n\n"
    "## Scope\n\n"
    "A 90-day pilot for Northwind's sales team of 12. The team will recieve onboarding in the "
    "first two weeks and a weekly check-in after that.\n\n"
    "## Pricing\n\n"
    "$18,000 for the 90-day pilot, billed when the order form is signed. If Northwind moves to "
    "an annual plan within 30 days of the pilot's end, the pilot fee is credited in full.\n\n"
    "## Next steps\n\n"
    "Northwind legal reviews the order form once both teams agree on pricing.\n"
)
WITH_ASK = PROPOSAL.replace(
    "credited in full.\n", f"credited in full.\n\nComment from Dana Reyes ({DANA}): {ASK}\n"
)
FIXED = PROPOSAL.replace("recieve", "receive")
DANAS_COMMENT = DriveComment(
    "c1",
    "Dana Reyes",
    ASK,
    "2026-11-19T09:00:00.000Z",
    quoted="$18,000 for the 90-day pilot",
    mentions=[ME],
)
DANA_COMMENTED = f'Dana Reyes commented on "$18,000 for the 90-day pilot": "{ASK}" (mentions you)'


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


@dataclass
class SharedDocument:
    """Dana's proposal in the user's Drive, and Drive's change feed for it: `token` is the feed's
    page Atlas reads next."""

    google: FakeGoogle
    account: str
    clock: MovableClock
    token: int = 1

    def watch(self, text: str, *comments: DriveComment) -> None:
        self.google.drive(ME).add(
            DriveFile(
                DOCUMENT,
                "Northwind pilot proposal",
                GOOGLE_DOC,
                text=text,
                owner=DANA,
                comments=list(comments),
            )
        )
        self.google.answer(
            "GET",
            "www.googleapis.com",
            "/drive/v3/changes/startPageToken",
            {"startPageToken": str(self.token)},
        )
        self._page(self.token, [])
        paths.credentials_dir().mkdir(parents=True, exist_ok=True)
        (paths.credentials_dir() / ("google-event-" + ROUTE + ".json")).write_text(
            json.dumps(
                {
                    "connection_id": self.account,
                    "product": "drive",
                    "resources": [WHOLE_DRIVE],
                    "revision": 1,
                }
            )
        )
        self._tell()
        deadline = time.monotonic() + HANG_GUARD
        while not any(
            call.url.path == "/drive/v3/changes" for call in self.google.calls("www.googleapis.com")
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)

    def edit(self, text: str, *, by: str) -> None:
        found = self.google.drive(ME).find(DOCUMENT)
        assert found is not None
        found.text, found.modified_by = text, by
        found.modified, found.revision = self.now(), found.revision + 1
        self._list()

    def comment(self, comment: DriveComment) -> None:
        """Someone comments on the document, its text, modifiedTime and version as they were."""
        found = self.google.drive(ME).find(DOCUMENT)
        assert found is not None
        found.comments.append(comment)
        self._list()

    def reply(self, reply: DriveReply) -> None:
        found = self.google.drive(ME).find(DOCUMENT)
        assert found is not None
        found.comments[-1].replies.append(reply)
        self._list()

    def now(self) -> str:
        return self.clock().strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def _list(self) -> None:
        listed: dict[str, object] = {"changeType": "file", "fileId": DOCUMENT, "removed": False}
        self._page(self.token, [listed], following=self.token + 1)
        self.token += 1
        self._page(self.token, [])
        self._tell()

    def _page(self, token: int, changes: list[dict[str, object]], *, following: int = 0) -> None:
        self.google.answer_page(
            "GET",
            "www.googleapis.com",
            "/drive/v3/changes",
            str(token),
            {"newStartPageToken": str(following or token), "changes": changes},
        )

    def _tell(self) -> None:
        with closing(connect()) as database:
            source_wakes.wake(
                database,
                self.account,
                position_key(ROUTE, WHOLE_DRIVE),
                self.clock().timestamp(),
            )


@pytest.fixture
def document(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> SharedDocument:
    return SharedDocument(fake_google, connected(rpc, browser, fake_google, fake_openai), clock)


def the_change(state: str) -> str:
    """The change as the Decision model's state gives it, without the open items, rules and
    standing checks after it."""
    return state.split("\n\nThe user's open items:")[0]


def test_a_document_atlas_never_read_reaches_the_decision_model_whole(
    document: SharedDocument, decision_model: FakeTypeSafe
) -> None:
    document.watch(PROPOSAL)
    document.edit(WITH_ASK, by=DANA)
    decided(decision_model, 1)
    change = the_change(decision_model.states[-1])
    assert ASK in change
    assert "$18,000 for the 90-day pilot" in change
    assert "recieve onboarding" in change


def test_a_typo_fixed_in_a_document_atlas_read_reaches_the_decision_model_as_that_word(
    document: SharedDocument, decision_model: FakeTypeSafe
) -> None:
    document.watch(PROPOSAL)
    document.edit(WITH_ASK, by=DANA)
    decided(decision_model, 1)
    document.edit(WITH_ASK.replace("recieve", "receive"), by=DANA)
    decided(decision_model, 2)
    change = the_change(decision_model.states[-1])
    assert "recieve" in change and "receive" in change, change
    assert DANA in change, "who last changed it"
    assert ASK not in change, "the rest of the document, unchanged since Atlas read it"
    assert "$18,000" not in change, "the rest of the document, unchanged since Atlas read it"


@pytest.mark.parametrize(
    ("before", "after", "said", "left_out"),
    [
        (PROPOSAL, WITH_ASK, [ASK], ["recieve onboarding"]),
        (
            WITH_ASK,
            WITH_ASK.replace("$18,000 for", "$21,000 for"),
            ["$18,000", "$21,000"],
            [ASK, "recieve onboarding"],
        ),
    ],
    ids=["a new ask", "a new price"],
)
def test_a_real_change_to_a_document_atlas_read_reaches_the_decision_model_as_what_changed(
    document: SharedDocument,
    decision_model: FakeTypeSafe,
    before: str,
    after: str,
    said: list[str],
    left_out: list[str],
) -> None:
    document.watch(PROPOSAL)
    document.edit(before, by=DANA)
    decided(decision_model, 1)
    document.edit(after, by=DANA)
    decided(decision_model, 2)
    change = the_change(decision_model.states[-1])
    for words in said:
        assert words in change, change
    for words in left_out:
        assert words not in change, change


def test_a_comment_that_changes_nothing_else_reaches_the_decision_model_as_its_words(
    document: SharedDocument, decision_model: FakeTypeSafe
) -> None:
    document.watch(PROPOSAL)
    document.edit(FIXED, by=DANA)
    decided(decision_model, 1)
    document.comment(DANAS_COMMENT)
    decided(decision_model, 2)
    change = the_change(decision_model.states[-1])
    assert DANA_COMMENTED in change, change
    assert "Its text is the same as it was then." in change, change
    assert "$18,000 for the 90-day pilot, billed" not in change, "the document Atlas read before"


def test_a_reply_reaches_the_decision_model_without_the_comment_atlas_read_before(
    document: SharedDocument, decision_model: FakeTypeSafe
) -> None:
    document.watch(PROPOSAL, DANAS_COMMENT)
    document.edit(FIXED, by=DANA)
    decided(decision_model, 1)
    document.reply(
        DriveReply("Sam Lee", "Legal needs it by Wednesday.", "2026-11-19T10:00:00.000Z")
    )
    decided(decision_model, 2)
    change = the_change(decision_model.states[-1])
    assert "Sam Lee replied to Dana Reyes's comment" in change, change
    assert '"Legal needs it by Wednesday."' in change, change
    assert DANA_COMMENTED not in change, "the comment Atlas read before"


def test_a_document_atlas_never_read_reaches_the_decision_model_with_its_open_comments(
    document: SharedDocument, decision_model: FakeTypeSafe
) -> None:
    resolved = DriveComment(
        "c0", "Sam Lee", "Typo in Scope.", "2026-11-18T09:00:00.000Z", resolved=True
    )
    document.watch(PROPOSAL, resolved, DANAS_COMMENT)
    document.edit(FIXED, by=DANA)
    decided(decision_model, 1)
    change = the_change(decision_model.states[-1])
    assert DANA_COMMENTED in change, change
    assert "Typo in Scope." not in change, "a comment already resolved"


def test_a_change_reaches_the_decision_model_as_it_was_when_drive_wont_list_its_comments(
    document: SharedDocument, decision_model: FakeTypeSafe, fake_google: FakeGoogle
) -> None:
    fake_google.answer(
        "GET",
        "www.googleapis.com",
        f"/drive/v3/files/{DOCUMENT}/comments",
        {"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}},
        status=403,
    )
    document.watch(PROPOSAL, DANAS_COMMENT)
    document.edit(WITH_ASK, by=DANA)
    decided(decision_model, 1)
    assert "$18,000 for the 90-day pilot" in the_change(decision_model.states[-1])
    document.edit(WITH_ASK.replace("recieve", "receive"), by=DANA)
    decided(decision_model, 2)
    change = the_change(decision_model.states[-1])
    assert "recieve" in change and "receive" in change, change
    assert DANA_COMMENTED not in change, change


def older_comments(count: int) -> list[DriveComment]:
    """`count` open comments written the day before Dana's, oldest first."""
    return [
        DriveComment(
            f"old{at}",
            "Sam Lee",
            f"Note {at} on the scope.",
            f"2026-11-18T{at // 60:02d}:{at % 60:02d}:00.000Z",
        )
        for at in range(count)
    ]


@pytest.mark.parametrize("read_before", [False, True], ids=["first read", "read before"])
def test_a_comment_past_drives_first_page_of_a_hundred_reaches_the_decision_model(
    document: SharedDocument, decision_model: FakeTypeSafe, read_before: bool
) -> None:
    if read_before:
        document.watch(PROPOSAL)
        document.edit(FIXED, by=DANA)
        decided(decision_model, 1)
        found = document.google.drive(ME).find(DOCUMENT)
        assert found is not None
        found.comments += older_comments(110)
        document.comment(DANAS_COMMENT)
    else:
        document.watch(PROPOSAL, *older_comments(110), DANAS_COMMENT)
        document.edit(FIXED, by=DANA)
    decided(decision_model, 2 if read_before else 1)
    change = the_change(decision_model.states[-1])
    assert DANA_COMMENTED in change, change


def test_a_comment_whose_list_failed_once_reaches_the_decision_model_once_when_read_again(
    document: SharedDocument, decision_model: FakeTypeSafe
) -> None:
    document.watch(PROPOSAL)
    document.edit(FIXED, by=DANA)
    decided(decision_model, 1)
    found = document.google.drive(ME).find(DOCUMENT)
    assert found is not None
    found.comments_failing.append(500)
    document.comment(DANAS_COMMENT)
    decided(decision_model, 2)
    change = the_change(decision_model.states[-1])
    assert DANA_COMMENTED in change, change
    assert not found.comments_failing, "Drive was asked again after it failed"
    document.edit(FIXED.replace("Next steps", "Next step"), by=DANA)
    decided(decision_model, 3)
    assert DANA_COMMENTED not in the_change(decision_model.states[-1]), "read once"
