"""What the Google and GitHub source proof suites share
(tests/api/test_proactive_cases_sources_github.py, _gmail_push.py, _gmail_polled.py,
_google_calendar.py): each source's rows, how a delivery is signed and sent, and the rows and
Wake-ups it leaves (docs/specs/2026-10-15-atlas-event-workflows.md)."""

from dataclasses import dataclass, field
from typing import Any

import pytest

from tests.api.proactive_cases_sources import (
    Heard,
    Outcome,
)
from tests.fakes.google_data import Mail

type Json = dict[str, Any]


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


# GitHub: the GitHub App's one webhook, routed to the profile's own route
# (atlas/api/github_events.py): signed by the App's secret, kept as a receipt for the picked
# Repositories only; with no coding job of Atlas's on the pull request, nothing wakes.

GITHUB_SECRET = "github-app-webhook-secret-0123"
GITHUB_APP = "Iv1.atlas-app"


def github_base(repository: int = 1, name: str = "acme/private", installation: int = 7) -> Json:
    return {
        "repository": {"id": repository, "full_name": name},
        "installation": {"id": installation},
        "sender": {"login": "octocat", "type": "User"},
    }


def check_run(conclusion: str = "failure", **base: Any) -> Json:
    return {
        "action": "completed",
        "check_run": {
            "id": 5,
            "name": "test",
            "head_sha": "abc1234",
            "status": "completed",
            "conclusion": conclusion,
            "html_url": "https://github.com/acme/private/runs/5",
            "output": {"title": "1 test failed", "summary": "expected 302, got 200"},
            "check_suite": {"id": 11},
            "pull_requests": [{"number": 12, "head": {"ref": "feature", "sha": "abc1234"}}],
        },
        **github_base(**base),
    }


def comment_of(**comment: Any) -> Json:
    return {
        "action": "created",
        "issue": {"number": 12, "pull_request": {"url": "https://api.github.com/pulls/12"}},
        "comment": {
            "id": 80,
            "body": "Can you add a test?",
            "user": {"login": "dana"},
            "html_url": "https://github.com/acme/private/pull/12#issuecomment-80",
            **comment,
        },
        **github_base(),
    }


@dataclass(frozen=True)
class Hub:
    event: str = "check_run"
    body: Json = field(default_factory=check_run)
    delivery: str = "d-1"
    signature: str | None = None
    route: str | None = None
    oversized: bool = False


KEPT = Heard(200, accepted=True, duplicate=False)
KEPT_AGAIN = Heard(200, accepted=True, duplicate=True)
DROPPED = Heard(200, accepted=False, duplicate=False)
REVIEW = {
    "action": "submitted",
    "review": {
        "id": 70,
        "state": "changes_requested",
        "body": "Keep the cookie.",
        "user": {"login": "dana"},
        "html_url": "https://github.com/acme/private/pull/12#pullrequestreview-70",
    },
    "pull_request": {"number": 12},
    **github_base(),
}

GITHUB: list[Any] = [
    ("a-signed-delivery-is-kept", (Hub(),), KEPT),
    ("the-same-delivery-again-is-a-duplicate", (Hub(), Hub()), KEPT_AGAIN),
    ("a-new-delivery-id-is-kept-again", (Hub(), Hub(delivery="d-2")), KEPT),
    ("unsigned-is-refused", (Hub(signature=""),), Heard(401)),
    ("wrongly-signed-is-refused", (Hub(signature="sha256=" + "0" * 64),), Heard(401)),
    ("signed-with-sha1-only-is-refused", (Hub(signature="sha1=" + "0" * 40),), Heard(401)),
    ("an-unknown-route-is-not-found", (Hub(route="b" * 32),), Heard(404)),
    ("too-large-is-refused", (Hub(oversized=True),), Heard(413)),
    (
        "a-repository-not-picked-is-dropped",
        (Hub(body=check_run(repository=2, name="acme/other")),),
        DROPPED,
    ),
    ("another-installation-is-dropped", (Hub(body=check_run(installation=8)),), DROPPED),
    (
        "a-ping-is-dropped",
        (Hub(event="ping", body={"zen": "Keep it simple.", "hook_id": 1}),),
        DROPPED,
    ),
    ("a-review-on-a-pull-request-with-no-job-is-kept", (Hub("pull_request_review", REVIEW),), KEPT),
    (
        "a-comment-on-a-pull-request-with-no-job-is-kept",
        (Hub("issue_comment", comment_of()),),
        KEPT,
    ),
    (
        "atlass-own-comment-is-kept",
        (
            Hub(
                "issue_comment",
                comment_of(
                    performed_via_github_app={"id": 1, "client_id": GITHUB_APP, "slug": "atlas"}
                ),
            ),
        ),
        KEPT,
    ),
    ("a-passed-check-is-kept", (Hub(body=check_run("success")),), KEPT),
]


# Google push: Gmail's Pub/Sub door, authenticated by Google's signed token for the push's
# service account and audience, for the bound mailbox only (atlas/api/google_events.py). The
# notice wakes a read of the mailbox's history; the mail it finds is the change.


@dataclass(frozen=True)
class Push:
    message_id: str = "notice-1"
    email: str = "rep@acme.com"  # allow-word: rep (the address test_google_events binds)
    sender: str | None = None
    audience: str | None = None
    token: bool = True
    data: str | None = None
    route: str | None = None
    oversized: bool = False
    issued_ahead: int = 0


PUSH_OK = Heard(202, duplicate=False)
SIGNED_PO = ("mail.changed", "The PO has been signed")

GMAIL_PUSH: list[Any] = [
    (
        "an-authenticated-push-wakes",
        (Push(),),
        "",
        Outcome((PUSH_OK,), 1, ("admitted",), 1, SIGNED_PO),
    ),
    (
        "google-ahead-by-five-seconds-is-accepted",
        (Push(issued_ahead=5),),
        "",
        Outcome((PUSH_OK,), 1, None, 1),
    ),
    (
        "the-same-message-again-is-a-duplicate",
        (Push(), Push()),
        "",
        Outcome((PUSH_OK, Heard(202, duplicate=True)), 1, None, 1),
    ),
    (
        "a-second-notice-with-no-new-mail-adds-no-row",
        (Push(), Push(message_id="notice-2")),
        "",
        Outcome((PUSH_OK, PUSH_OK), 1, None, 1),
    ),
    (
        "another-service-account-is-refused",
        (Push(sender="other@atlas-project.iam.gserviceaccount.com"),),
        "",
        Outcome((Heard(401),)),
    ),
    (
        "another-audience-is-refused",
        (Push(audience="https://elsewhere.example/events"),),
        "",
        Outcome((Heard(401),)),
    ),
    ("no-token-is-refused", (Push(token=False),), "", Outcome((Heard(401),))),
    ("another-mailbox-is-forbidden", (Push(email="someone@else.com"),), "", Outcome((Heard(403),))),
    ("an-unreadable-notice-is-bad", (Push(data="not base64 at all!"),), "", Outcome((Heard(400),))),
    ("too-large-is-refused", (Push(oversized=True),), "", Outcome((Heard(413),))),
    ("an-unknown-route-is-not-found", (Push(route="e" * 32),), "", Outcome((Heard(404),))),
    ("a-removed-account-is-refused", (Push(),), "removed", Outcome((Heard(404),))),
    ("proactivity-off-reads-no-mail", (Push(),), "off", Outcome((PUSH_OK,))),
    (
        "proactivity-back-on-reads-the-mail-the-notice-named",
        (Push(),),
        "off-then-on",
        Outcome((PUSH_OK,), 1, ("admitted",), 1, SIGNED_PO),
    ),
]


# Polled mail: Gmail read on a notice of its own (`source_wakes`), as a poll or a push hands it
# on: each new message is a change; a read with nothing new adds nothing; mail already there when
# the account was connected is covered, not new; a message Atlas sent never wakes it; an expired
# history catches up once.

PO = Mail(
    "po",
    sender="Buyer <buyer@customer.com>",
    subject="Pilot PO",
    text="The pilot PO is attached. Please prepare the invoice.",
)
RENEWAL = Mail(
    "renewal",
    sender="Raj <raj@globex.com>",
    subject="Renewal",
    text="Can we talk renewal terms this week?",
)
PO_AGAIN = Mail(
    "po",
    sender="Buyer <buyer@customer.com>",
    subject="Re: Pilot PO",
    text="Also, the PO number is 4471.",
)
ECHO = Mail(
    "echo-thread",
    sender="sam@acme.com",
    subject="Pilot terms",
    text="Atlas sent these pilot terms for the user.",
    labels=("SENT",),
)

type Step = Mail | str

POLLED: list[Any] = [
    (
        "a-new-email-wakes",
        (PO, "read"),
        "",
        Outcome((), 1, ("admitted",), 1, ("mail.changed", "Please prepare the invoice")),
    ),
    (
        "a-second-read-with-nothing-new-adds-nothing",
        (PO, "read", "settle", "read"),
        "",
        Outcome((), 1, None, 1),
    ),
    (
        "two-emails-on-two-threads-wake-twice",
        (PO, RENEWAL, "read"),
        "",
        Outcome((), 2, ("admitted", "admitted"), 2),
    ),
    (
        "a-later-reply-on-the-thread-wakes-again",
        (PO, "read", "settle", PO_AGAIN, "read"),
        "",
        Outcome((), 2, ("admitted", "admitted"), 2),
    ),
    (
        "two-messages-on-one-thread-in-one-read-are-two-changes-sharing-a-wake-up",
        (PO, PO_AGAIN, "read"),
        "",
        Outcome((), 2, ("admitted", "admitted"), 1),
    ),
    ("mail-there-before-connecting-is-covered-not-new", ("read",), "mail-before", Outcome(())),
    (
        "an-expired-history-catches-up-once",
        ("forget", PO, "read", "settle", "read"),
        "",
        Outcome((), 1, None, 1, ("Please prepare the invoice",)),
    ),
    (
        "a-message-atlas-sent-never-wakes",
        (ECHO, PO, "read"),
        "atlas-sent",
        Outcome((), 1, None, 1, ("Please prepare the invoice",)),
    ),
]


# Google Calendar's push channel: a notice is real only with its channel's id, token and
# resource id, a message number and a state; it wakes a read of the calendar, and the moved
# meeting is the change (atlas/api/google_events.py).


@dataclass(frozen=True)
class Channel:
    number: str = "2"
    state: str = "exists"
    token: str | None = None
    resource_id: str = "calendar-resource"
    channel: str | None = None
    move: bool = True


CHANNEL_OK = Heard(202, duplicate=False)

CALENDAR: list[Any] = [
    (
        "a-channel-notice-wakes-on-the-moved-meeting",
        (Channel(),),
        "",
        Outcome((CHANNEL_OK,), 1, None, 1, ("google.calendar",)),
    ),
    (
        "the-same-message-number-again-is-a-duplicate",
        (Channel(), Channel(move=False)),
        "",
        Outcome((CHANNEL_OK, Heard(202, duplicate=True)), 1, None, 1),
    ),
    (
        "a-state-googles-tables-dont-list-still-reads",
        (Channel(state="changed"),),
        "",
        Outcome((CHANNEL_OK,), 1, None, 1),
    ),
    (
        "a-notice-with-nothing-changed-adds-no-row",
        (Channel(move=False),),
        "",
        Outcome((CHANNEL_OK,)),
    ),
    ("a-wrong-resource-id-is-refused", (Channel(resource_id="wrong"),), "", Outcome((Heard(401),))),
    ("a-wrong-token-is-refused", (Channel(token="not-the-token"),), "", Outcome((Heard(401),))),
    (
        "an-unknown-channel-is-refused",
        (Channel(channel="no-such-channel"),),
        "",
        Outcome((Heard(401),)),
    ),
    ("no-message-number-is-bad", (Channel(number=""),), "", Outcome((Heard(400),))),
    ("no-resource-state-is-bad", (Channel(state=""),), "", Outcome((Heard(400),))),
    ("a-removed-account-is-not-found", (Channel(move=False),), "removed", Outcome((Heard(404),))),
]
