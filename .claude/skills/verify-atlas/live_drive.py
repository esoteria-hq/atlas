"""The shared Google document of the live and productivity fixtures (features/proactivity-live.md,
A shared document; features/proactivity.md, A comment on a shared document). `doc-watch` puts
Dana's "Northwind pilot proposal", shared with the user, in their Drive (with `{"comments": N}`, N
older open comments by Sam on it first) and has Atlas told of Drive's changes from then on, as a
connected account's Drive channel does: Drive's first read only learns where its change feed
stands. Each change takes `{"fail_once": true}`, which has Drive answer the document's next
comments list with a 500. `doc-comment` adds Dana's comment on the
pricing line, @-mentioning the user, and leaves the document's text, modifiedTime and version as
they were; `doc-ask-in-text` puts the same ask in the document's text instead; `doc-typo` fixes a
word. Each lists the document on Drive's change feed and tells Atlas, as Google's channel notice
does (`source_wakes.wake`). Whether Drive's feed lists a file for a comment alone is not documented
(docs/adr/2026-11-19-atlas-reads-a-documents-comments-with-its-changes.md); here it does, and
Atlas reads the comment with the change (`api.drive_comments`)."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from atlas import paths
from atlas.api.google_observers import position_key
from atlas.integrations.google_event_bindings import WHOLE_DRIVE
from atlas.integrations.tokens import write_private
from atlas.store import connections, source_wakes
from atlas.store.db import connect
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_comments import DriveComment
from tests.fakes.google_data import GOOGLE_DOC, DriveFile

# The route the synthetic Drive's change notices come by.
DRIVE_ROUTE = "e" * 32
DOCUMENT = "northwind-pilot-proposal"
NAME = "Northwind pilot proposal"
DANA = "dana@northwind.io"
ASK = "Can you approve the pricing section by Thursday so legal can sign off?"
TYPO, FIXED = "recieve", "receive"
PRICE = "$18,000 for the 90-day pilot"
PRICING = (
    "## Pricing\n\n"
    "$18,000 for the 90-day pilot, billed when the order form is signed. If Northwind moves to "
    "an annual plan within 30 days of the pilot's end, the pilot fee is credited in full.\n"
)
PROPOSAL = (
    f"# {NAME}\n\n"
    "Owner: Dana Reyes, Northwind. Shared with the Atlas account team.\n\n"
    "## Scope\n\n"
    f"A 90-day pilot for Northwind's sales team of 12. The team will {TYPO} onboarding in the "
    "first two weeks and a weekly check-in after that.\n\n"
    f"{PRICING}\n"
    "## Next steps\n\n"
    "Northwind legal reviews the order form once both teams agree on pricing.\n"
)
# The changes to the document's text, by control.
CHANGES = {
    "doc-ask-in-text": lambda text: text.replace(
        PRICING, PRICING + f"\nComment from Dana Reyes ({DANA}): {ASK}\n"
    ),
    "doc-typo": lambda text: text.replace(TYPO, FIXED),
}
COMMENT = "doc-comment"


@dataclass
class SharedDocument:
    """Dana's proposal in `address`'s Drive and Drive's change feed for it: `token` is the feed's
    page Atlas reads next."""

    google: FakeGoogle
    address: str
    token: int = 1

    def watch(self, connection_id: str, now: datetime, *, comments: int = 0) -> dict[str, object]:
        """`comments` open comments by Sam Lee are on the document already, a minute apart and the
        newest a minute before `now`; Drive lists them before Dana's, a page of 100 at a time."""
        earlier = [
            DriveComment(
                f"sam-{at}",
                "Sam Lee",
                f"Note {at} on the scope.",
                _drive_time(now - timedelta(minutes=comments - at)),
            )
            for at in range(comments)
        ]
        self.google.drive(self.address).add(
            DriveFile(
                DOCUMENT,
                NAME,
                GOOGLE_DOC,
                text=PROPOSAL,
                modified=_drive_time(now),
                owner=DANA,
                comments=earlier,
            )
        )
        self.google.answer(
            "GET",
            "www.googleapis.com",
            "/drive/v3/changes/startPageToken",
            {"startPageToken": str(self.token)},
        )
        self._page(self.token, [])
        write_private(
            paths.credentials_dir() / ("google-event-" + DRIVE_ROUTE + ".json"),
            {
                "connection_id": connection_id,
                "product": "drive",
                "resources": [WHOLE_DRIVE],
                "revision": 1,
            },
        )
        _tell(connection_id, now)
        return {"document": NAME, "owner": DANA, "watching": "drive", "comments": comments}

    def change(
        self, name: str, connection_id: str, now: datetime, *, fail_once: bool = False
    ) -> dict[str, object]:
        """With `fail_once`, Drive answers the document's next comments list with a 500."""
        if name not in (COMMENT, *CHANGES):
            raise ValueError("Choose doc-watch, " + ", ".join([COMMENT, *CHANGES]) + ".")
        found = self.google.drive(self.address).find(DOCUMENT)
        if found is None:
            raise ValueError("Run doc-watch first: the document isn't in the Drive yet.")
        if fail_once:
            found.comments_failing.append(500)
        if name == COMMENT:
            if any(each.comment_id == "dana-pricing" for each in found.comments):
                raise ValueError(f"{name} changes nothing: Dana has commented already.")
            found.comments.append(
                DriveComment(
                    "dana-pricing",
                    "Dana Reyes",
                    ASK,
                    _drive_time(now),
                    quoted=PRICE,
                    mentions=[self.address],
                )
            )
        else:
            changed = CHANGES[name](found.text)
            if changed == found.text:
                raise ValueError(f"{name} changes nothing: the document has had it already.")
            found.text, found.modified = changed, _drive_time(now)
            found.revision += 1
        file = {
            "id": DOCUMENT,
            "name": NAME,
            "mimeType": GOOGLE_DOC,
            "modifiedTime": found.modified,
            "version": str(found.revision),
            "trashed": False,
        }
        listed = {
            "changeType": "file",
            "fileId": DOCUMENT,
            "removed": False,
            "time": found.modified,
            "file": file,
        }
        self._page(self.token, [listed], following=self.token + 1)
        self.token += 1
        self._page(self.token, [])
        _tell(connection_id, now)
        return {
            "document": NAME,
            "change": name,
            "modified": found.modified,
            "comments_failing": list(found.comments_failing),
        }

    def _page(self, token: int, changes: list[dict[str, object]], *, following: int = 0) -> None:
        self.google.answer_page(
            "GET",
            "www.googleapis.com",
            "/drive/v3/changes",
            str(token),
            {"newStartPageToken": str(following or token), "changes": changes},
        )


def controls(
    document: SharedDocument, now: Callable[[], datetime]
) -> dict[str, Callable[[object, dict[str, Any]], dict[str, object]]]:
    """The document's controls as a fixture's `/verification/scenario` takes them, by name: each
    called with the fixture and the posted body, on the engine's clock `now`."""

    def watch(_fixture: object, given: dict[str, Any]) -> dict[str, object]:
        account = _account(document.address)
        return document.watch(account, now(), comments=int(given.get("comments") or 0))

    def change(name: str, _fixture: object, given: dict[str, Any]) -> dict[str, object]:
        account = _account(document.address)
        return document.change(name, account, now(), fail_once=bool(given.get("fail_once")))

    return {"doc-watch": watch, **{name: partial(change, name) for name in (COMMENT, *CHANGES)}}


def _account(address: str) -> str:
    """The connected Google account of `address`, which `fixture connect` signed in."""
    with closing(connect()) as database:
        found = [
            account.id
            for account in connections.list_connections(database)
            if account.provider == "google" and account.address == address
        ]
    if not found:
        raise ValueError("Run fixture connect first: no Google account is connected.")
    return found[0]


def _tell(connection_id: str, now: datetime) -> None:
    """Google's Drive notice as its route hands it on (`google_callbacks.receive`)."""
    with closing(connect()) as database:
        source_wakes.wake(
            database, connection_id, position_key(DRIVE_ROUTE, WHOLE_DRIVE), now.timestamp()
        )


def _drive_time(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
