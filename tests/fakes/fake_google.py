"""Scripted fake of Google's sign-in and APIs, served to the engine's HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Google provider
is built on it (`fake.provider()`), and `fake.requests` records every request in order. Given the
engine's clock (`FakeGoogle(clock)`), it dates what Atlas sends by it.

    fake.accept_code("code-1", "priya@acme.com", name="Priya Rao")    # the consent page's code
    fake.accept_code("code-2", "priya@acme.com", scopes=["…gmail.modify"])  # products unticked
    fake.requests[-1].form["grant_type"]                              # what the engine sent

A code the test didn't accept gets Google's `invalid_grant`. Each accepted code is good once, as
Google's are. Every access token the fake issues opens userinfo and Gmail for its account:

    fake.mailbox("priya@acme.com").add(Mail("t1", sender="Priya Rao <priya@acme.com>",
        subject="Contract", text="Signed copy attached.", attachments=[("contract.pdf", 52_000)]))
    fake.searches("priya@acme.com")                                   # every Gmail `q` sent

Gmail's search filters here only by time: a thread search answers every thread in the mailbox,
newest first, holding a message within the query's `after:` and `before:` (Unix seconds, or a
YYYY/MM/DD date read as midnight Pacific time, as Gmail reads it), so a test asserts the query the
engine sent rather than Gmail's matching of words. Listing
messages (reading's way in) does honour `after:` and `before:` in Unix seconds and pages by
`maxResults`; a metadata read answers only the headers it names, as Gmail does. The mailbox's
`send_as`, `signatures` and `history_id` answer `settings/sendAs` and `profile`; each message
added moves the history id on by one, and `history.list` answers the messages added since an id,
unless `mailbox.forget_history()` made Gmail refuse the ids it gave before (404), as it does past
the week or so it keeps; `mailbox.delete(message_id)` makes reading a message 404 while the history
still names it. A test that has no app to sign in through takes tokens straight from
`fake.signed_in(address)`, `fake.fail_gmail_after(address, requests, status)` breaks Gmail partway
through a read, and on a fake clock `fake.gmail_takes(seconds)` makes every Gmail request move
it on, and `fake.gmail_quota = GmailQuota()` keeps Gmail's per-user quota
(`tests.fakes.gmail_quota`).

Sending records the email Gmail would send, parsed (`fake.sent(address)`, `fake.drafts(address)`),
and puts it in the sender's mailbox as Gmail does (labelled SENT, dated by the fake clock, with its
X- headers and its own Message-ID, or one Gmail made, `<sent-N@mail.gmail.com>`, when it has none
or `fake.gmail_makes_message_ids` is set, as Gmail is reported to); with `fake.send_hold` set, a
send waits there until the test releases it, with `fake.lose_send_response` set it goes but its
answer is lost, and with `fake.drop_sends` set it times out before Gmail took it. Listing messages
finds one by its `rfc822msgid:` too (`tests.fakes.gmail_listing`). Drafts keep their id as their
message changes (`tests.fakes.google_drafts`); `fake.reword_draft` is the user rewording one in
Gmail.

Calendar keeps each account's events (`fake.calendar(address).add(Event(...))`), lists them as
Google does (by window or since a sync token; `tests.fakes.google_calendar`), answers free/busy from
them, and from `fake.busy(email, [(start, end)])` for other people; every change the engine makes is
recorded with whether guests were told (`fake.calendar(address).changes`), with
`fake.calendar(address).refuse_inserts` set every new event is refused with that status, with
`fake.calendar_hold` (`calendar_list_hold`) set each new event (listing) waits there until the test
releases it, with `fake.lose_event_response` set each change (a new event, an update, a cancel, an
answer) is made but its answer is lost, with `fake.drop_event_changes` set each times out before
Calendar made it, with `fake.calendar(address).refuse_reads` set every read of one event is refused
with that status, and `fake.calendar_reads(address)` is every listing of the account's events.

Drive keeps each account's files (`fake.drive(address).add(DriveFile(...))`): Google Docs, Sheets
and Slides export as text, PDF and the Office file (`tests.fakes.google_editors`), Sheets answer
their `sheets` through the Sheets API, other files download their `content`, and a file's `comments`
list as Drive lists them, page by page, failing first with each of its `comments_failing`
(`tests.fakes.google_comments`); a search records its `q` and answers the files its `name
contains` matches from the start of a word of the name, as Drive does (`DriveBox.matching`), at
most its `pageSize`; a file not `given_to_atlas` Drive shows only to a grant of all of Drive, as
`drive.file` works, while Docs, Sheets and Slides read it; uploads and folders made land in it
(`tests.fakes.google_drive_writes`; with `fake.folder_hold` set, making a folder waits there until
the test releases it), an Office file sent as a Google type converted (`fake.drive_writes.losing`
makes conversions lose a chart, formulas or a slide) and each file's `parents` and `trashed` kept as
Drive gives them; Sheets read through their API (`tests.fakes.google_editors`), and Docs, Sheets and
Slides take edits, a Doc's or Slides file's checked against its revision
(`tests.fakes.google_edits`). People search answers the account's `fake.contacts(address)` whose
name or address holds the query, as Google's cache of them holds them (`tests.fakes.google_people`:
warmed up by an empty query).

Any other Google API answers what the test scripts for it, recording each call:

    fake.answer("GET", "meet.googleapis.com", "/v2/conferenceRecords/c1/transcripts", {...})

Tokens age as the test says: `fake.expire_access("priya@acme.com")` makes Google refuse that
account's access tokens (401) until the engine refreshes; `fake.revoke_sign_in(...)` refuses its
refresh token too (`invalid_grant`), as when the user removed Atlas in their Google account. A
refresh answers a new access token and no refresh token, as Google's do; with `fake.refresh_hold`
set, it waits there until the test releases it.

What a test puts in comes from `tests.fakes.google_data` (`Mail`, `DriveFile`, `Person`) and
`tests.fakes.google_calendar` (`Event`, and how Google lists events: windows, repeating events'
occurrences, sync tokens).
"""

import itertools
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.google import GOOGLE_SCOPES, HELD_BACK, google_app
from atlas.integrations.providers import Provider
from atlas.integrations.tokens import Tokens
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import Hold
from tests.fakes.gmail_listing import history_page, in_window, message_page
from tests.fakes.gmail_quota import GmailQuota, rate_limited
from tests.fakes.gmail_send_refusals import SendRefusals
from tests.fakes.google_calendar import (
    CalendarBox,
    calendar_list_page,
    event_answer,
    free_busy,
)
from tests.fakes.google_comments import comments_answer
from tests.fakes.google_data import (
    DriveBox,
    Mail,
    Mailbox,
    Person,
    Sent,
    encoded_bytes,
    file_json,
    message_json,
    parsed_sent,
    send_as_json,
)
from tests.fakes.google_drafts import draft_answer, reword
from tests.fakes.google_drive_writes import DriveWrites
from tests.fakes.google_editors import export_answer, sheets_answer
from tests.fakes.google_edits import edit_answer
from tests.fakes.google_people import PeopleBox, people_answer

type Json = dict[str, Any]

CLIENT_ID = "google-client-id.apps.googleusercontent.com"
CLIENT_SECRET = "google-client-secret"
# What an account connected before Connect Google held back Contacts, Tasks, Meet and Forms granted.
EARLIER_SCOPES = [*GOOGLE_SCOPES, *sorted(HELD_BACK)]


@dataclass(frozen=True)
class Recorded:
    """One request the engine made: its method, URL, headers and form or JSON body."""

    method: str
    url: httpx.URL
    headers: httpx.Headers
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json | None = None


@dataclass(frozen=True)
class _Grant:
    address: str
    name: str
    scopes: tuple[str, ...]


class FakeGoogle(httpx.AsyncBaseTransport):
    """Google's token, userinfo and revoke endpoints. `requests` holds every request made."""

    def __init__(self, clock: MovableClock | None = None) -> None:
        self._clock = clock
        # How long each Gmail request takes on the clock.
        self._gmail_takes = timedelta(0)
        self.requests: list[Recorded] = []
        self.drive_writes = DriveWrites(self.drive, self._lost_upload_response)
        self._codes: dict[str, _Grant] = {}
        self._tokens: dict[str, _Grant] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._mailboxes: dict[str, Mailbox] = {}
        self._calendars: dict[str, CalendarBox] = {}
        self._drives: dict[str, DriveBox] = {}
        self._answers: dict[tuple[str, str, str], tuple[int, Json]] = {}
        self._people: dict[str, PeopleBox] = {}
        self._others_busy: dict[str, list[tuple[datetime, datetime]]] = {}
        self._gmail_refusals: dict[str, int] = {}
        self._gmail_fail_after: dict[str, tuple[int, int]] = {}
        self._gmail_busy: dict[str, list[int | None]] = {}
        self._gmail_sends_busy: dict[str, list[int | None]] = {}
        self.send_refusals = SendRefusals()
        self._gmail_timeouts: set[str] = set()
        self._gmail_hold: Hold | None = None
        self.gmail_quota: GmailQuota | None = None
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self.refresh_hold: Hold | None = None
        self._refresh_failure: int | None = None
        self.send_hold: Hold | None = None
        # Set, each event made (each listing of events) waits there until the test releases it.
        self.calendar_hold: Hold | None = None
        self.calendar_list_hold: Hold | None = None
        # Set, each folder Drive is asked to make waits there until the test releases it.
        self.folder_hold: Hold | None = None
        self.lose_send_response = False
        # Set, each send times out before Gmail took it: nothing goes.
        self.drop_sends = False
        # Set, Gmail gives each sent email a Message-ID of its own, as it is reported to.
        self.gmail_makes_message_ids = False
        # Set, Calendar makes each change (a new event, an update, a cancel, an answer) but its
        # answer is lost.
        self.lose_event_response = False
        # Set, each change times out before Calendar made it: nothing changes.
        self.drop_event_changes = False
        self.lose_upload_response = False

    def provider(self) -> Provider:
        """The engine's Google provider: the fake's OAuth client, on this transport."""
        return Provider(google_app(CLIENT_ID, CLIENT_SECRET), httpx.AsyncClient(transport=self))

    def accept_code(
        self, code: str, address: str, *, name: str = "", scopes: list[str] | None = None
    ) -> None:
        """Script the code Google's consent page returns for `address`, which granted `scopes`
        (every scope Atlas asks for when left out)."""
        granted = tuple(scopes if scopes is not None else GOOGLE_SCOPES)
        with self._lock:
            self._codes[code] = _Grant(address, name, granted)

    def keep_signed_in(self, refresh: str, address: str, *, name: str = "") -> None:
        """Accept `refresh`, a refresh token an earlier FakeGoogle issued for `address` with every
        scope Atlas asks for, as that one would: a profile kept from an earlier run stays signed
        in."""
        with self._lock:
            self._refresh_tokens[refresh] = _Grant(address, name, tuple(GOOGLE_SCOPES))

    def mailbox(self, address: str) -> Mailbox:
        """The Gmail of `address`, empty until the test adds mail."""
        return self._mailboxes.setdefault(address.lower(), Mailbox())

    def calendar(self, address: str) -> CalendarBox:
        """The calendar of `address`, empty until the test adds events."""
        return self._calendars.setdefault(address.lower(), CalendarBox(address.lower()))

    def answer(self, method: str, host: str, path: str, body: Json, status: int = 200) -> None:
        """What a request to `host` `path` answers, for an API the fake doesn't model."""
        self._answers[(method, host, path)] = (status, body)

    def answer_page(
        self, method: str, host: str, path: str, cursor: str, body: Json, status: int = 200
    ) -> None:
        """Serve the actual provider page selected by its public pageToken request."""
        self._answers[(method, host, path + "?pageToken=" + cursor)] = (status, body)

    def calls(self, host: str) -> list[Recorded]:
        """Every request the engine made to `host`, in order."""
        return [r for r in self.requests if r.url.host == host]

    def drive(self, address: str) -> DriveBox:
        return self._drives.setdefault(address.lower(), DriveBox())

    def contacts(self, address: str) -> list[Person]:
        return self.people(address).people

    def people(self, address: str) -> PeopleBox:
        """The People API of `address`: its people, Google's cache of them, its refusals."""
        return self._people.setdefault(address.lower(), PeopleBox())

    def busy(self, email: str, times: list[tuple[datetime, datetime]]) -> None:
        """Someone else's busy times, which free/busy shows; anyone not given here is hidden."""
        self._others_busy[email.lower()] = times

    def busy_gmail(self, address: str, times: int, *, retry_after: int | None = None) -> None:
        """Gmail answers `address`'s next `times` requests with its per-user quota error (429,
        with Retry-After when given), then answers again."""
        self._gmail_busy[address.lower()] = [times, retry_after]

    def busy_gmail_sends(self, address: str, times: int, *, retry_after: int | None = None) -> None:
        """Gmail answers `address`'s next `times` sends with its per-user quota error (429, with
        Retry-After when given), sending nothing, then sends again."""
        self._gmail_sends_busy[address.lower()] = [times, retry_after]

    def gmail_takes(self, seconds: float) -> None:
        """Every Gmail request from now on moves the fake clock on `seconds`, as reading a big
        mailbox takes time."""
        assert self._clock is not None, "Gmail takes time only on a fake clock"
        self._gmail_takes = timedelta(seconds=seconds)

    def slow_gmail(self, hold: Hold) -> None:
        """Every Gmail request waits at `hold` until the test releases it."""
        self._gmail_hold = hold

    def time_out_gmail(self, address: str) -> None:
        """Gmail never answers `address`: each request times out."""
        self._gmail_timeouts.add(address.lower())

    def refuse_gmail(self, address: str, status: int) -> None:
        """Every Gmail request for `address` fails with `status` from now on."""
        self._gmail_refusals[address.lower()] = status

    def fail_gmail_after(self, address: str, requests: int, status: int) -> None:
        """Gmail answers `address`'s next `requests` requests, then fails every one with
        `status` until `heal_gmail`."""
        self._gmail_fail_after[address.lower()] = (requests, status)

    def heal_gmail(self, address: str) -> None:
        """Gmail answers `address` again."""
        self._gmail_refusals.pop(address.lower(), None)
        self._gmail_fail_after.pop(address.lower(), None)
        self._gmail_timeouts.discard(address.lower())

    def signed_in(self, address: str, *, scopes: list[str] | None = None) -> Tokens:
        """Tokens Google gave `address` for `scopes` (every scope Atlas asks for when left out),
        as a finished sign-in stores them; the access token lasts until 2100."""
        granted = tuple(scopes if scopes is not None else GOOGLE_SCOPES)
        with self._lock:
            serial = next(self._ids)
            access, refresh = f"google-access-{serial}", f"google-refresh-{serial}"
            self._tokens[access] = self._refresh_tokens[refresh] = _Grant(address, "", granted)
        return Tokens(access, refresh, expires_at=4_102_444_800.0, scopes=granted)

    def gmail_reads(self, address: str) -> list[Recorded]:
        """The engine's Gmail message lists and message reads for `address`, in order."""
        return [
            r
            for r in self.requests
            if r.url.path.startswith(f"{_GMAIL}/messages")
            and self.account_of(r.headers) == address.lower()
        ]

    def calendar_reads(self, address: str) -> list[Recorded]:
        """The engine's listings of the events on `address`'s calendar, in order."""
        return [
            r
            for r in self.requests
            if r.method == "GET"
            and r.url.path.startswith(f"{_CALENDAR}/calendars/")
            and r.url.path.endswith("/events")
            and self.account_of(r.headers) == address.lower()
        ]

    def history_reads(self, address: str) -> list[Recorded]:
        """The engine's Gmail history reads (what changed since a history id) for `address`."""
        return [
            r
            for r in self.requests
            if r.url.path == f"{_GMAIL}/history" and self.account_of(r.headers) == address.lower()
        ]

    def searches(self, address: str) -> list[str]:
        """The Gmail search queries the engine sent for `address`, in order."""
        return [
            r.url.params.get("q", "")
            for r in self.requests
            if r.url.path.endswith("/threads") and self.account_of(r.headers) == address.lower()
        ]

    def sent(self, address: str) -> list[Sent]:
        """What the engine sent from `address`, in order."""
        return self.mailbox(address).sent

    def drafts(self, address: str) -> list[Sent]:
        """What the engine saved to `address`'s drafts, in order."""
        return [draft.sent for draft in self.mailbox(address).drafts]

    def reword_draft(self, address: str, draft_id: str, text: str) -> None:
        """The user rewrote the words of a draft in `address`'s mailbox in Gmail."""
        reword(self.mailbox(address), draft_id, text)

    def expire_access(self, address: str) -> None:
        """Google stops accepting every access token it gave `address` so far."""
        with self._lock:
            self._dead |= {
                t for t, g in self._tokens.items() if g.address.lower() == address.lower()
            }

    def revoke_sign_in(self, address: str) -> None:
        """The user took Atlas's access away in their Google account: no token works any more."""
        self.expire_access(address)
        with self._lock:
            self._dead |= {
                t for t, g in self._refresh_tokens.items() if g.address.lower() == address.lower()
            }

    def fail_refreshes(self, status: int) -> None:
        """Google answers every refresh with `status` (503: down for a moment) from now on."""
        self._refresh_failure = status

    @property
    def refreshes(self) -> int:
        """How many times the engine asked for a fresh access token."""
        return len([r for r in self.requests if r.form.get("grant_type") == "refresh_token"])

    @property
    def revoked(self) -> list[str]:
        """The tokens the engine asked Google to revoke, in order."""
        return [r.form["token"] for r in self.requests if r.url.path == "/revoke"]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        recorded = _record(request, await request.aread())
        self.requests.append(recorded)
        scripted = self._answers.get(
            (
                request.method,
                request.url.host,
                request.url.path + "?pageToken=" + request.url.params.get("pageToken", ""),
            )
        ) or self._answers.get((request.method, request.url.host, request.url.path))
        if scripted is not None:
            public_certs = (
                request.method == "GET"
                and request.url.host == "www.googleapis.com"
                and request.url.path == "/oauth2/v1/certs"
            )
            if not public_certs and self._owner_of(request) is None:
                return _error(401, "authError", "Request had invalid authentication credentials.")
            return httpx.Response(scripted[0], json=scripted[1])
        match (request.method, request.url.host, request.url.path):
            case ("POST", "oauth2.googleapis.com", "/token"):
                return await self._token(recorded.form)
            case ("POST", "oauth2.googleapis.com", "/revoke"):
                return httpx.Response(200, json={})
            case ("GET", "openidconnect.googleapis.com", "/v1/userinfo"):
                return self._userinfo(request)
            case ("GET", "gmail.googleapis.com", path) if path.startswith(_GMAIL):
                if self._gmail_hold is not None:
                    await self._gmail_hold.reach()
                if self._clock is not None and self._gmail_takes:
                    self._clock.now += self._gmail_takes
                return (
                    self._gmail_patience(request)
                    or self._over_quota(request, path)
                    or self._gmail(request, path.removeprefix(_GMAIL))
                )
            case ("POST" | "PUT", "gmail.googleapis.com", path) if path.startswith(_GMAIL):
                return self._over_quota(request, path) or await self._gmail_write(
                    request, recorded, path.removeprefix(_GMAIL)
                )
            case (method, "www.googleapis.com", path) if path.startswith(_CALENDAR):
                if method == "POST" and self.calendar_hold is not None:
                    await self.calendar_hold.reach()
                if method == "GET" and path.endswith("/events") and self.calendar_list_hold:
                    await self.calendar_list_hold.reach()
                if method != "GET" and self.drop_event_changes:
                    raise httpx.ReadTimeout("Calendar never took the change", request=request)
                answered = self._calendar(request, recorded, method, path.removeprefix(_CALENDAR))
                if method != "GET" and self.lose_event_response:
                    raise httpx.ReadTimeout("Calendar made it; its reply was lost", request=request)
                return answered
            case ("GET", "www.googleapis.com", path) if path.startswith(_DRIVE):
                return self._drive(request, path.removeprefix(_DRIVE))
            case ("POST", "www.googleapis.com", "/drive/v3/files"):
                if self.folder_hold is not None:
                    await self.folder_hold.reach()
                return self._write_drive(request, None)
            case ("POST", "www.googleapis.com", "/upload/drive/v3/files"):
                return self._write_drive(request, "")
            case ("PATCH", "www.googleapis.com", path) if path.startswith(_UPLOAD + "/"):
                return self._write_drive(request, path.removeprefix(_UPLOAD + "/"))
            case ("PUT", "www.googleapis.com", "/upload/drive/v3/files"):
                return self.drive_writes.send(request)
            case (
                _,
                "sheets.googleapis.com" | "slides.googleapis.com" | "docs.googleapis.com",
                path,
            ):
                return self._editors(request, recorded, path)
            case ("GET", "people.googleapis.com", path):
                address = self._owner_of(request)
                if address is None:
                    return _error(
                        401, "authError", "Request had invalid authentication credentials."
                    )
                return people_answer(self.people(address), path, request.url.params)
            case _:
                return _error(404, "notFound", f"The fake has no {request.method} {request.url}.")

    async def _token(self, form: dict[str, str]) -> httpx.Response:
        match form.get("grant_type"):
            case "authorization_code":
                return self._exchange(form.get("code", ""))
            case "refresh_token":
                if self.refresh_hold is not None:
                    await self.refresh_hold.reach()
                if self._refresh_failure is not None:
                    return httpx.Response(self._refresh_failure, text="Service Unavailable")
                return self._refresh(form.get("refresh_token", ""))
            case _:
                return _oauth_error("unsupported_grant_type")

    def _exchange(self, code: str) -> httpx.Response:
        with self._lock:
            grant = self._codes.pop(code, None)
            if grant is None:
                return _oauth_error("invalid_grant", "Malformed auth code.")
            serial = next(self._ids)
            access, refresh = f"google-access-{serial}", f"google-refresh-{serial}"
            self._tokens[access] = grant
            self._refresh_tokens[refresh] = grant
        return httpx.Response(
            200,
            json={
                "access_token": access,
                "expires_in": 3599,
                "refresh_token": refresh,
                "scope": " ".join(grant.scopes),
                "token_type": "Bearer",
                "id_token": "unused",
            },
        )

    def _refresh(self, refresh: str) -> httpx.Response:
        with self._lock:
            grant = self._refresh_tokens.get(refresh)
            if grant is None or refresh in self._dead:
                return _oauth_error("invalid_grant", "Token has been expired or revoked.")
            access = f"google-access-{next(self._ids)}"
            self._tokens[access] = grant
        return httpx.Response(
            200,
            json={
                "access_token": access,
                "expires_in": 3599,
                "scope": " ".join(grant.scopes),
                "token_type": "Bearer",
            },
        )

    def _userinfo(self, request: httpx.Request) -> httpx.Response:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            grant = self._tokens.get(token)
        if grant is None:
            return _error(401, "unauthenticated", "Request had invalid authentication credentials.")
        return httpx.Response(
            200, json={"sub": grant.address, "email": grant.address, "name": grant.name}
        )

    def _gmail_patience(self, request: httpx.Request) -> httpx.Response | None:
        address = self.account_of(request.headers) or ""
        if address in self._gmail_timeouts:
            raise httpx.ReadTimeout("The fake Gmail never answered.", request=request)
        return rate_limited(self._gmail_busy.get(address))

    def _over_quota(self, request: httpx.Request, path: str) -> httpx.Response | None:
        if self.gmail_quota is None:
            return None
        assert self._clock is not None, "Gmail's quota is kept on a fake clock"
        address = self.account_of(request.headers) or ""
        within = path.removeprefix(_GMAIL)
        return self.gmail_quota.charge(address, request.method, within, self._clock.now)

    def account_of(self, headers: httpx.Headers) -> str | None:
        grant = self._grant_of(headers)
        return grant.address.lower() if grant else None

    def _grant_of(self, headers: httpx.Headers) -> _Grant | None:
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            return self._tokens.get(token)

    def _gmail(self, request: httpx.Request, path: str) -> httpx.Response:
        address = self.account_of(request.headers)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if address is None or token in self._dead:
            return _error(401, "authError", "Request had invalid authentication credentials.")
        if address in self._gmail_fail_after:
            left, status = self._gmail_fail_after[address]
            self._gmail_fail_after[address] = (left - 1, status)
            if left <= 0:
                self._gmail_refusals[address] = status
        if address in self._gmail_refusals:
            status = self._gmail_refusals[address]
            return _error(status, "backendError", "Backend Error")
        mailbox = self.mailbox(address)
        if path == "/messages":
            return _gmail_masked(
                message_page(mailbox, request.url.params), request.url.params.get("fields")
            )
        if path == "/history":
            return history_page(mailbox, request.url.params)
        if path == "/settings/sendAs":
            return httpx.Response(200, json=send_as_json(address, mailbox))
        if path == "/profile":
            return httpx.Response(
                200, json={"emailAddress": address, "historyId": mailbox.history_id}
            )
        if path == "/threads":
            limit = int(request.url.params.get("maxResults", "100"))
            within = in_window(request.url.params.get("q", ""))
            found = [t for t in mailbox.thread_ids() if any(within(m) for m in mailbox.thread(t))]
            threads = [
                {"id": thread_id, "snippet": mailbox.thread(thread_id)[-1].text[:100]}
                for thread_id in found[:limit]
            ]
            return _gmail_masked(
                {"threads": threads} if threads else {}, request.url.params.get("fields")
            )
        if path.startswith("/messages/") and "/attachments/" in path:
            return self._attachment(mailbox, path)
        if (draft := draft_answer(mailbox, "GET", path, {}, 0)) is not None:
            return draft
        if path.startswith("/messages/"):
            message_id = path.removeprefix("/messages/")
            message = mailbox.message(message_id)
            if message is None:
                return _error(404, "notFound", "Requested entity was not found.")
            if request.url.params.get("format") == "metadata":
                only = request.url.params.get_list("metadataHeaders")
                found = message_json(message, message_id, full=False, only=only)
                return httpx.Response(200, json=found)
            return httpx.Response(200, json=message_json(message, message_id, full=True))
        thread_id = path.removeprefix("/threads/")
        mail = mailbox.thread(thread_id)
        if not mail:
            return _error(404, "notFound", "Requested entity was not found.")
        full = request.url.params.get("format") != "metadata"
        messages = [message_json(m, f"{thread_id}-{i}", full=full) for i, m in enumerate(mail, 1)]
        return httpx.Response(200, json={"id": thread_id, "messages": messages})

    async def _gmail_write(
        self, request: httpx.Request, recorded: Recorded, path: str
    ) -> httpx.Response:
        address = self.account_of(request.headers)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if address is None or token in self._dead:
            return _error(401, "authError", "Request had invalid authentication credentials.")
        if address in self._gmail_refusals:
            return _error(self._gmail_refusals[address], "backendError", "Backend Error")
        body = recorded.body or {}
        serial = next(self._ids)
        if path == "/messages/send":
            if refused := self.send_refusals.refused(body):
                return _error(refused, "invalidArgument", "Invalid To header")
            if self.send_hold is not None:
                await self.send_hold.reach()
            if limited := rate_limited(self._gmail_sends_busy.get(address)):
                return limited
            if self.drop_sends:
                raise httpx.ReadTimeout("Gmail never took the send", request=request)
            sent = parsed_sent(body)
            mailbox = self.mailbox(address)
            mailbox.sent.append(sent)
            thread_id = sent.thread_id or f"thread-{serial}"
            mailbox.add(self._as_sent(sent, thread_id, serial))
            message_id = f"{thread_id}-{len(mailbox.thread(thread_id))}"
            if self.lose_send_response:
                raise httpx.ReadTimeout(
                    "Gmail accepted the send but its reply was lost", request=request
                )
            return httpx.Response(
                200, json={"id": message_id, "threadId": thread_id, "labelIds": ["SENT"]}
            )
        mailbox = self.mailbox(address)
        answered = draft_answer(mailbox, request.method, path, body, serial)
        if answered is not None:
            return answered
        return _error(404, "notFound", f"The fake has no {request.method} {request.url}.")

    def _as_sent(self, sent: Sent, thread_id: str, serial: int) -> Mail:
        """The email as Gmail keeps it in the sender's mailbox once sent: labelled SENT, dated
        now, with its own Message-ID (one Gmail makes when it has none, or when
        `gmail_makes_message_ids`) and its own X- headers."""
        message = sent.message
        made = f"<sent-{serial}@mail.gmail.com>"
        own = None if self.gmail_makes_message_ids else message["Message-ID"]
        return Mail(
            thread_id,
            sender=str(message["From"]),
            subject=str(message["Subject"] or ""),
            text=sent.body(),
            to=str(message["To"] or ""),
            cc=str(message["Cc"] or ""),
            bcc=str(message["Bcc"] or ""),
            received=int(self._clock().timestamp() * 1000) if self._clock else 0,
            rfc_id=str(own) if own else made,
            headers={k: str(v) for k, v in message.items() if k.lower().startswith("x-")},
            labels=("SENT",),
        )

    def _calendar(
        self, request: httpx.Request, recorded: Recorded, method: str, path: str
    ) -> httpx.Response:
        address = self.account_of(request.headers)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if address is None or token in self._dead:
            return _error(401, "authError", "Request had invalid authentication credentials.")
        box = self.calendar(address)
        if path == "/users/me/calendarList":
            return calendar_list_page(box, request.url.params)
        if path == "/freeBusy":
            return free_busy(box, self.calendar, self._others_busy, recorded.body or {})
        parts = path.split("/")  # ["", "calendars", id, "events", event_id?]
        if len(parts) < 4 or parts[1] != "calendars" or parts[3] != "events":
            return _error(404, "notFound", f"The fake has no calendar path {path}.")
        if parts[2] not in ("primary", address):
            other = box.other(parts[2])
            if other is None:
                return _error(404, "notFound", "Not Found")
            if other.refused is not None:
                return _error(other.refused, "backendError", "Backend Error")
            box = self.calendar(parts[2])
        event_id = parts[4] if len(parts) > 4 else None
        new_id = f"created-{next(self._ids)}"
        return event_answer(box, method, event_id, request.url.params, recorded.body, new_id)

    def _attachment(self, mailbox: Mailbox, path: str) -> httpx.Response:
        # /messages/<thread>-<n>/attachments/att-<name>
        _, _, message_id, _, attachment_id = path.split("/")
        thread_id, _, number = message_id.rpartition("-")
        mail = mailbox.thread(thread_id)
        index = int(number) - 1 if number.isdigit() else -1
        if not 0 <= index < len(mail):
            return _error(404, "notFound", "Requested entity was not found.")
        name = attachment_id.removeprefix("att-")
        content = mail[index].files.get(name, b"")
        return httpx.Response(200, json={"data": encoded_bytes(content), "size": len(content)})

    def _owner_of(self, request: httpx.Request) -> str | None:
        address = self.account_of(request.headers)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        return None if token in self._dead else address

    def _drive(self, request: httpx.Request, path: str) -> httpx.Response:
        address = self._owner_of(request)
        if address is None:
            return _error(401, "authError", "Request had invalid authentication credentials.")
        drive, grant = self.drive(address), self._grant_of(request.headers)
        scopes = grant.scopes if grant else ()
        if path in {"/changes/startPageToken", "/changes"}:
            empty: Json = {"startPageToken": "1", "changes": [], "newStartPageToken": "1"}
            return httpx.Response(200, json=empty)
        if path == "/files":
            query, order = request.url.params.get("q", ""), request.url.params.get("orderBy", "")
            drive.queries.append(query)
            drive.orders.append(order)
            if "fullText contains" in query and order:
                # Drive's own refusal: a search inside files' text comes in its order of relevance.
                return _error(
                    403,
                    "invalid",
                    "Sorting is not supported for queries with fullText terms. Results are always"
                    " in descending relevance order.",
                )
            found = [file_json(f, address) for f in drive.matching(query, scopes)]
            size = request.url.params.get("pageSize")
            return httpx.Response(200, json={"files": found[: int(size)] if size else found})
        file_id, _, rest = path.removeprefix("/files/").partition("/")
        if (found := drive.find(file_id, scopes)) is None:
            return _error(404, "notFound", f"File not found: {file_id}.")
        if rest == "comments":
            return comments_answer(found.comments, request, failing=found.comments_failing)
        if rest == "export":
            return export_answer(found, request.url.params.get("mimeType", ""))
        if request.url.params.get("alt") == "media":
            if found.mime_type.startswith("application/vnd.google-apps"):
                return _error(403, "fileNotDownloadable", "Use Export with Docs Editors files.")
            return httpx.Response(200, content=found.content)
        return httpx.Response(200, json=file_json(found, address))

    def _write_drive(self, request: httpx.Request, upload: str | None) -> httpx.Response:
        if (address := self._owner_of(request)) is None:
            return _error(401, "authError", "Request had invalid authentication credentials.")
        if upload is None:
            return self.drive_writes.create(address, request)
        return self.drive_writes.begin(address, request, upload or None)

    def _lost_upload_response(self) -> bool:
        lost, self.lose_upload_response = self.lose_upload_response, False
        return lost

    def _editors(self, request: httpx.Request, recorded: Recorded, path: str) -> httpx.Response:
        if (address := self._owner_of(request)) is None:
            return _error(401, "authError", "Request had invalid authentication credentials.")
        if "/" in (request.url.params.get("fields") or ""):
            return _error(
                400,
                "INVALID_ARGUMENT",
                "Invalid field selection: Docs, Sheets and Slides use dots, not slashes.",
            )
        if request.method == "GET" and request.url.host == "sheets.googleapis.com":
            return sheets_answer(self.drive(address), request, path)
        return edit_answer(
            self.drive(address), request.method, request.url.host, path, recorded.body
        )


_GMAIL = "/gmail/v1/users/me"
_CALENDAR = "/calendar/v3"
_DRIVE = "/drive/v3"
_UPLOAD = "/upload/drive/v3/files"


def _record(request: httpx.Request, content: bytes) -> Recorded:
    kind = request.headers.get("content-type", "")
    form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
    body = json.loads(content) if "json" in kind and content else None
    return Recorded(request.method, request.url, request.headers, form, body)


def _oauth_error(error: str, description: str = "") -> httpx.Response:
    return httpx.Response(400, json={"error": error, "error_description": description})


def _error(status: int, reason: str, message: str) -> httpx.Response:
    body = {"error": {"code": status, "message": message, "errors": [{"reason": reason}]}}
    return httpx.Response(status, json=body)


def _top_fields(fields: str) -> list[str]:
    names: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(fields):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            names.append(fields[start:index])
            start = index + 1
    names.append(fields[start:])
    return [part.split("(")[0].split("/")[0].strip() for part in names if part.strip()]


def _gmail_masked(payload: Json, fields: str | None) -> httpx.Response:
    if not fields:
        return httpx.Response(200, json=payload)
    requested = set(_top_fields(fields))
    kept = {key: value for key, value in payload.items() if key in requested and value != []}
    if not kept:
        return httpx.Response(200, content=b"")
    return httpx.Response(200, json=kept)
