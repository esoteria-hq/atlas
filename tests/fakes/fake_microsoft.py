"""Scripted fake of Microsoft's sign-in and Graph, served to the engine's HTTP client in-process.

    fake.accept_code("code-1", "priya@acme.com", name="Priya Rao")   # the consent page's code
    fake.mailbox("priya@acme.com").add(OutlookMail("m1", "conv-1", ...))

The calendar is `tests.fakes.outlook_calendar` (its events, their occurrences, the calendar view,
its delta links, free/busy and the engine's changes). Mail reading answers as Graph does
(`tests.fakes.outlook_reading`): Inbox and Sent Items listed by time,
their changes through delta links (`mailbox.forget_delta()` makes old links 410), one message by
id, each with only the fields `$select` names; `fake.listings(address)` is each window listed.
A sent draft lands in Sent Items, dated by the clock (`FakeMicrosoft(clock)`), under the draft's
id when the draft was made asking for immutable ids, else under a new one, as Graph does, with
the extended properties the draft was given, which a `$filter` on Sent Items finds it by
(`tests.fakes.graph_properties`); with `fake.lose_send_response` set it goes but Graph's answer
is lost, with `fake.lose_event_response` set a calendar change (a new event, an update, a cancel,
an answer) is made but its answer is lost, and with `fake.drop_event_changes` set it times out
before Graph made it.

Each refresh answers a new refresh token too, as Microsoft rotates them; an old one then stops
working. With `fake.refresh_hold` set, a refresh waits there until the test releases it. Mail
search doesn't filter: it answers the mailbox's messages newest first and records the `$search`
sent (`fake.searches(address)`), refusing one Graph can't read (an inner quote not escaped).
Sending records the message as the engine built it (drafts made, patched, given attachments, then
sent); each change to a draft, the engine's or the user's (`fake.reword_draft`), gives it a new
`changeKey`, as Graph does. An attachment over 3 MB goes up through an upload session as Graph's
does: in order, in pieces under 4 MB, to an upload URL on outlook.office.com that refuses a bearer
token. OneDrive is `tests.fakes.onedrive_files` (`fake.drive(address)`: its files and folders).
"""

import base64
import email.utils
import itertools
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.microsoft import MICROSOFT_SCOPES, microsoft_app
from atlas.integrations.providers import Provider
from atlas.integrations.tokens import Tokens
from tests.fakes import (
    graph_properties,
    outlook_calendar,
    outlook_profile,
    outlook_reading,
    raw_mail,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import Hold
from tests.fakes.onedrive_files import OneDriveBox, files_answer
from tests.fakes.onedrive_files import OneDriveFile as OneDriveFile
from tests.fakes.outlook_calendar import OutlookCalendar, Spans

type Json = dict[str, Any]

CLIENT_ID = "microsoft-client-id"
CLIENT_SECRET = "microsoft-client-secret"
_GRAPH = "/v1.0"


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json | None = None


@dataclass
class OutlookMail:
    message_id: str
    conversation_id: str
    sender: str
    subject: str
    text: str = ""
    to: list[str] = field(default_factory=lambda: ["rowan@example.com"])
    cc: list[str] = field(default_factory=list[str])
    received: str = "2026-10-09T13:30:00Z"
    unread: bool = False
    # Each attachment's name and bytes.
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])
    bcc: list[str] = field(default_factory=list[str])
    # The well-known folder it is in: inbox, sentitems or drafts (the user's unsent draft).
    folder: str = "inbox"
    # Its internetMessageId; "<message_id@outlook.example>" when left out.
    rfc_id: str = ""
    # Its internet message headers, by name.
    headers: dict[str, str] = field(default_factory=dict[str, str])
    # Its single-value extended properties, by id (`tests.fakes.graph_properties`).
    properties: dict[str, str] = field(default_factory=dict[str, str])
    # The whole email as sent (RFC 822); when given, Graph serves its body and files from it, and
    # `text`, `sender` and the rest only find it.
    raw: bytes = b""

    @classmethod
    def from_raw(
        cls,
        message_id: str,
        conversation_id: str,
        raw: bytes,
        *,
        folder: str = "inbox",
        unread: bool = False,
    ) -> "OutlookMail":
        read = raw_mail.read(raw)
        sent = email.utils.parsedate_to_datetime(read.date) if read.date else None
        return cls(
            message_id,
            conversation_id,
            read.sender,
            read.subject,
            text=read.plain,
            to=[address for _, address in email.utils.getaddresses([read.to])],
            cc=[address for _, address in email.utils.getaddresses([read.cc])] if read.cc else [],
            received=(sent.astimezone(UTC) if sent else datetime.now(UTC)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            unread=unread,
            folder=folder,
            rfc_id=read.rfc_id,
            raw=raw,
        )


@dataclass
class Draft:
    """A message the engine made in the mailbox: as patched, with its attachments; `sent` once
    the engine sent it, and `reply_to` the message it answers, when it is a reply."""

    draft_id: str
    body: Json
    reply_to: str | None = None
    attachments: list[Json] = field(default_factory=list[Json])
    sent: bool = False
    # Made asking for immutable ids, so it keeps its id once sent.
    immutable: bool = False
    # How many times it changed since it was made: its changeKey.
    changes: int = 0


@dataclass
class _Upload:
    """An attachment going up through an upload session, and what has arrived of it."""

    draft: Draft
    name: str
    content_type: str
    size: int
    received: bytes = b""


class OutlookBox:
    def __init__(self) -> None:
        self.mail: list[OutlookMail] = []
        self.drafts: dict[str, Draft] = {}
        # The account's other addresses as Graph's proxyAddresses lists them ("smtp:...").
        self.proxy_addresses: list[str] = []
        # When each message arrived in the mailbox, in order, for delta links.
        self.arrived: dict[str, int] = {}
        # Delta links from before the last `forget_delta` are gone (410).
        self.delta_era = 0

    def add(self, *mail: OutlookMail) -> None:
        self.mail.extend(mail)
        for each in mail:
            self.arrived[each.message_id] = len(self.arrived) + 1

    def forget_delta(self) -> None:
        """Graph no longer honours the delta links handed out so far."""
        self.delta_era += 1

    def find(self, message_id: str) -> OutlookMail | None:
        return next((m for m in self.mail if m.message_id == message_id), None)

    @property
    def sent(self) -> list[Draft]:
        return [draft for draft in self.drafts.values() if draft.sent]

    @property
    def saved(self) -> list[Draft]:
        return [draft for draft in self.drafts.values() if not draft.sent]


@dataclass(frozen=True)
class MsPerson:
    name: str
    emails: list[str] = field(default_factory=list[str])
    phones: list[str] = field(default_factory=list[str])
    company: str = ""
    title: str = ""
    # PersonalContact, OrganizationUser, or anything else for someone the rep wrote to.
    subclass: str = "PersonalContact"


@dataclass(frozen=True)
class _Grant:
    address: str
    name: str
    scopes: tuple[str, ...]


class FakeMicrosoft(httpx.AsyncBaseTransport):
    """Microsoft's token endpoint and Graph's /me and mail."""

    def __init__(self, clock: MovableClock | None = None) -> None:
        self._clock = clock
        self.requests: list[Recorded] = []
        self._codes: dict[str, _Grant] = {}
        self._tokens: dict[str, _Grant] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._boxes: dict[str, OutlookBox] = {}
        self._calendars: dict[str, OutlookCalendar] = {}
        self._drives: dict[str, OneDriveBox] = {}
        self._people: dict[str, list[MsPerson]] = {}
        self._others_busy: dict[str, Spans] = {}
        self._schedule_failures: dict[str, int] = {}
        self._answers: dict[tuple[str, str], tuple[int, Json]] = {}
        self._text_answers: dict[str, str] = {}
        self._page_answers: dict[tuple[str, str], tuple[int, Json]] = {}
        self._throttled: list[int | None] = [0, 429, None]
        self._throttled_only = ""
        self._uploads: dict[str, _Upload] = {}
        # Where upload sessions send an attachment's pieces; a test may point it elsewhere.
        self.upload_host = "outlook.office.com"
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self.refresh_hold: Hold | None = None
        # Set, a draft asked to send goes, but Graph's answer is lost.
        self.lose_send_response = False
        # Set, a sent email waits in the Outbox, not yet in Sent Items, until a test moves it.
        self.holds_in_outbox = False
        # Set, Graph refuses a draft asked to send (400), and nothing goes.
        self.refuse_sends = False
        # Set, a calendar change is made, but Graph's answer is lost.
        self.lose_event_response = False
        # Set, a calendar change times out before Graph made it: nothing changes.
        self.drop_event_changes = False

    def provider(self) -> Provider:
        return Provider(microsoft_app(CLIENT_ID, CLIENT_SECRET), httpx.AsyncClient(transport=self))

    def signed_in(self, address: str) -> Tokens:
        """Tokens Microsoft gave `address` for every scope Atlas asks for, as a finished sign-in
        stores them; the access token lasts until 2100."""
        grant = _Grant(address, "", MICROSOFT_SCOPES)
        with self._lock:
            serial = next(self._ids)
            access, refresh = f"ms-access-{serial}", f"ms-refresh-{serial}"
            self._tokens[access] = self._refresh_tokens[refresh] = grant
        return Tokens(access, refresh, expires_at=4_102_444_800.0, scopes=MICROSOFT_SCOPES)

    def accept_code(
        self, code: str, address: str, *, name: str = "", scopes: list[str] | None = None
    ) -> None:
        granted = tuple(scopes if scopes is not None else MICROSOFT_SCOPES)
        with self._lock:
            self._codes[code] = _Grant(address, name, granted)

    def mailbox(self, address: str) -> OutlookBox:
        return self._boxes.setdefault(address.lower(), OutlookBox())

    def reword_draft(self, address: str, draft_id: str, text: str) -> None:
        """The user rewrote the words of a draft in `address`'s mailbox in Outlook."""
        draft = self.mailbox(address).drafts[draft_id]
        draft.body["body"] = {"contentType": "Text", "content": text}
        draft.changes += 1

    def calendar(self, address: str) -> OutlookCalendar:
        return self._calendars.setdefault(address.lower(), OutlookCalendar())

    def drive(self, address: str) -> OneDriveBox:
        return self._drives.setdefault(address.lower(), OneDriveBox())

    def people(self, address: str) -> list[MsPerson]:
        return self._people.setdefault(address.lower(), [])

    def busy(
        self, email: str, times: list[tuple[datetime, datetime]], *, status: str = "busy"
    ) -> None:
        """Someone else's times shown as `status` (Graph's word: busy, tentative, oof,
        workingElsewhere), which getSchedule shows; anyone never given here is hidden."""
        shown = self._others_busy.setdefault(email.lower(), [])
        shown += [(start, end, status) for start, end in times]

    def schedule_fails(self, email: str, *, times: int) -> None:
        """The next `times` getSchedule asks naming `email` (the rep's own address too) answer
        their schedule with an error inside the 200, as Graph does for one schedule it couldn't
        read, while the others in the ask answer."""
        self._schedule_failures[email.lower()] = times

    def throttle(
        self, times: int, *, status: int = 429, retry_after: int | None = None, only: str = ""
    ) -> None:
        """Graph answers the next `times` requests (only those whose path holds `only`, when
        given) with `status` (429 or 503), Retry-After when given, then answers again."""
        self._throttled = [times, status, retry_after]
        self._throttled_only = only

    def answer(self, method: str, path: str, body: Json, status: int = 200) -> None:
        """What a Graph request to `path` (after /v1.0) answers, for one the fake doesn't model."""
        self._answers[(method, path)] = (status, body)

    def answer_page(self, path: str, cursor: str, body: Json, status: int = 200) -> None:
        """A Graph collection continuation returns the page for its opaque skiptoken."""
        self._page_answers[(path, cursor)] = (status, body)

    def answer_text(self, path: str, text: str) -> None:
        """A Graph transcript content endpoint answers VTT rather than JSON."""
        self._text_answers[path] = text

    def calls(self, path: str) -> list[Recorded]:
        """Every request the engine made to Graph `path` (after /v1.0), in order."""
        return [r for r in self.requests if r.url.path == f"{_GRAPH}{path}"]

    def listings(self, address: str) -> list[tuple[str, datetime, datetime | None]]:
        """Each window of a folder's messages reading listed for `address`, in order: the folder,
        and from when to before when (None: no end)."""
        return [
            outlook_reading.window(r.url)
            for r in self.requests
            if outlook_reading.is_listing(r.url) and self._account_of(r.headers) == address.lower()
        ]

    def calendar_views(self, address: str) -> list[tuple[datetime, datetime]]:
        """Each window of the calendar view reading listed for `address`, in order."""
        return [
            outlook_calendar.window(r.url)
            for r in self.requests
            if outlook_calendar.is_view(r.url) and self._account_of(r.headers) == address.lower()
        ]

    def searches(self, address: str) -> list[str]:
        return [
            r.url.params.get("$search", "")
            for r in self.requests
            if r.url.path == f"{_GRAPH}/me/messages"
            and r.method == "GET"
            and self._account_of(r.headers) == address.lower()
            and "$search" in r.url.params
        ]

    def expire_access(self, address: str) -> None:
        with self._lock:
            self._dead |= {t for t, g in self._tokens.items() if g.address == address.lower()}

    @property
    def refreshes(self) -> list[Recorded]:
        return [r for r in self.requests if r.form.get("grant_type") == "refresh_token"]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body = httpx.Response(200, content=content).json() if "json" in kind and content else None
        recorded = Recorded(request.method, request.url, request.headers, form, body)
        self.requests.append(recorded)
        host, path = request.url.host, request.url.path
        if host == "login.microsoftonline.com" and path.endswith("/oauth2/v2.0/token"):
            if form.get("grant_type") == "refresh_token" and self.refresh_hold is not None:
                await self.refresh_hold.reach()
            return self._token(form)
        if host == "outlook.office.com" and request.method == "PUT":
            return self._throttle(path) or self._upload(request, content)
        if host != "graph.microsoft.com" or not path.startswith(_GRAPH):
            return _error(404, "NotFound", f"The fake has no {request.method} {request.url}.")
        address = self._account_of(request.headers)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if address is None or token in self._dead:
            return _error(401, "InvalidAuthenticationToken", "Access token has expired.")
        throttled = self._throttle(path)
        if throttled is not None:
            return throttled
        if self.refuse_sends and request.method == "POST" and path.endswith("/send"):
            return _error(400, "ErrorInvalidRecipients", "At least one recipient isn't valid.")
        if request.method == "GET" and path.removeprefix(_GRAPH) in self._text_answers:
            return httpx.Response(
                200,
                text=self._text_answers[path.removeprefix(_GRAPH)],
                headers={"content-type": "text/vtt"},
            )
        page = self._page_answers.get(
            (path.removeprefix(_GRAPH), request.url.params.get("$skiptoken", ""))
        )
        if request.method == "GET" and page is not None:
            return httpx.Response(page[0], json=page[1])
        scripted = self._answers.get((request.method, path.removeprefix(_GRAPH)))
        if scripted is not None:
            return httpx.Response(scripted[0], json=scripted[1])
        return self._graph(request, recorded, address, path.removeprefix(_GRAPH))

    def _throttle(self, path: str) -> httpx.Response | None:
        if not self._throttled[0] or self._throttled_only not in path:
            return None
        self._throttled[0] = int(self._throttled[0]) - 1
        status, wait = int(self._throttled[1] or 429), self._throttled[2]
        headers = {"Retry-After": str(wait)} if wait is not None else {}
        return httpx.Response(
            status,
            json={"error": {"code": "TooManyRequests", "message": "Please retry later."}},
            headers=headers,
        )

    def _upload(self, request: httpx.Request, content: bytes) -> httpx.Response:
        """One piece of an attachment arriving at its upload session's URL."""
        if "authorization" in request.headers:
            return _error(401, "InvalidAuthenticationToken", "An upload URL takes no bearer token.")
        key = request.url.params.get("authtoken", "")
        upload = self._uploads.get(key)
        if upload is None:
            return _error(404, "ErrorItemNotFound", "The upload session doesn't exist.")
        found = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", request.headers.get("content-range", ""))
        start, end, total = (int(n) for n in found.groups()) if found else (-1, -1, -1)
        if (start, total) != (len(upload.received), upload.size) or end - start + 1 != len(content):
            return _error(416, "InvalidRange", "The piece doesn't follow the last one.")
        if len(content) >= 4 * 1024 * 1024:
            return _error(413, "RequestEntityTooLarge", "A piece must be under 4 MB.")
        upload.received += content
        if len(upload.received) < upload.size:
            return httpx.Response(200, json={"nextExpectedRanges": [f"{len(upload.received)}-"]})
        del self._uploads[key]
        upload.draft.attachments.append(
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": upload.name,
                "contentType": upload.content_type,
                "contentBytes": base64.b64encode(upload.received).decode(),
            }
        )
        return httpx.Response(201, headers={"Location": f"https://outlook.office.com/a/{key}"})

    def _account_of(self, headers: httpx.Headers) -> str | None:
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            grant = self._tokens.get(token)
        return grant.address.lower() if grant else None

    def _token(self, form: dict[str, str]) -> httpx.Response:
        with self._lock:
            match form.get("grant_type"):
                case "authorization_code":
                    grant = self._codes.pop(form.get("code", ""), None)
                case "refresh_token":
                    old = form.get("refresh_token", "")
                    grant = None if old in self._dead else self._refresh_tokens.get(old)
                    self._dead.add(old)
                case _:
                    grant = None
            if grant is None:
                return httpx.Response(
                    400,
                    json={"error": "invalid_grant", "error_description": "AADSTS70000: bad grant"},
                )
            serial = next(self._ids)
            access, refresh = f"ms-access-{serial}", f"ms-refresh-{serial}"
            self._tokens[access] = grant
            self._refresh_tokens[refresh] = grant
        return httpx.Response(
            200,
            json={
                "token_type": "Bearer",
                "scope": " ".join(
                    f"https://graph.microsoft.com/{s}" if "." in s and s[0].isupper() else s
                    for s in grant.scopes
                ),
                "expires_in": 3600,
                "access_token": access,
                "refresh_token": refresh,
            },
        )

    def _graph(
        self, request: httpx.Request, recorded: Recorded, address: str, path: str
    ) -> httpx.Response:
        with self._lock:
            grant = next(g for g in self._tokens.values() if g.address.lower() == address)
        box = self.mailbox(address)
        method = request.method
        if method == "GET" and path == "/me/mailFolders/sentitems/messages":
            asked = graph_properties.wanted(request.url.params.get("$filter", ""))
            if asked is not None:
                return _carrying(box, *asked, top=int(request.url.params.get("$top", "10")))
        changes_event = method != "GET" and path.startswith("/me/events")
        if changes_event and self.drop_event_changes:
            raise httpx.ReadTimeout("Graph never took the change", request=request)
        answered = outlook_calendar.answer(
            self.calendar(address),
            request,
            recorded.body,
            address,
            new_id=lambda: f"ev-{next(self._ids)}",
            busy=lambda who: self._busy(address, who),
        ) or files_answer(self.drive(address), request, recorded.body, path)
        if answered is not None and self.lose_event_response and changes_event:
            raise httpx.ReadTimeout("Graph made the change; its reply was lost", request=request)
        if answered is not None:
            return answered
        if path == "/me/people" and method == "GET":
            return self._people_search(request, address)
        if path == "/me" and method == "GET":
            return outlook_profile.answer(grant.address, grant.name, box.proxy_addresses)
        draft = box.drafts.get(path.removeprefix("/me/messages/"))
        # A sent draft is a message in Sent Items now, read as any other.
        if method == "GET" and draft is not None and not draft.sent:
            changed = {"changeKey": f"ck-{draft.changes}", "isDraft": True}
            return httpx.Response(200, json={"id": draft.draft_id, **changed})
        read = outlook_reading.answer(box, request, path, lambda m: _message(m, text=False))
        if read is not None:
            return read
        if path == "/me/messages" and method == "GET":
            return self._list(box, request)
        immutable = "ImmutableId" in request.headers.get("prefer", "")
        if path == "/me/messages" and method == "POST":
            return self._new_draft(box, recorded.body or {}, immutable=immutable)
        parts = path.removeprefix("/me/messages/").split("/")
        message_id, rest = parts[0], parts[1:]
        draft = box.drafts.get(message_id)
        match method, rest:
            case "POST", ["createReply"]:
                original = box.find(message_id)
                if original is None:
                    return _error(404, "ErrorItemNotFound", "The specified object was not found.")
                created = self._new_draft(
                    box,
                    {"subject": f"RE: {original.subject}"},
                    reply_to=message_id,
                    immutable=immutable,
                )
                return created
            case "DELETE", [] if draft is not None and not draft.sent:
                # Deleting a draft moves it to Deleted Items: it is no draft any more.
                del box.drafts[message_id]
                return httpx.Response(204)
            case "PATCH", [] if draft is not None:
                draft.body.update(recorded.body or {})
                draft.changes += 1
                return httpx.Response(200, json={"id": draft.draft_id, **draft.body})
            case "POST", ["attachments"] if draft is not None:
                draft.attachments.append(recorded.body or {})
                draft.changes += 1
                return httpx.Response(201, json={"id": f"att-{len(draft.attachments)}"})
            case "POST", ["attachments", "createUploadSession"] if draft is not None:
                item: Json = (recorded.body or {}).get("AttachmentItem", {})
                key = f"upload-{next(self._ids)}"
                self._uploads[key] = _Upload(
                    draft, str(item["name"]), str(item.get("contentType", "")), int(item["size"])
                )
                url = (
                    f"https://{self.upload_host}/api/v2.0/Users('{address}')/Messages"
                    f"('{draft.draft_id}')/AttachmentSessions('{key}')?authtoken={key}"
                )
                return httpx.Response(201, json={"uploadUrl": url, "nextExpectedRanges": ["0-"]})
            case "POST", ["send"] if draft is not None:
                draft.sent = True
                box.add(self._sent(address, draft))
                if self.lose_send_response:
                    raise httpx.ReadTimeout("Graph sent it; its reply was lost", request=request)
                return httpx.Response(202)
            case "GET", ["attachments"] if (found := box.find(message_id)) and found.raw:
                return httpx.Response(
                    200, json={"value": raw_mail.graph_attachments(found.raw, data=False)}
                )
            case "GET", ["attachments", attachment_id] if (
                found := box.find(message_id)
            ) and found.raw:
                listed = raw_mail.graph_attachments(found.raw, data=True)
                wanted = next((a for a in listed if a["id"] == attachment_id), None)
                if wanted is None:
                    return _error(404, "ErrorItemNotFound", "The specified object was not found.")
                return httpx.Response(200, json=wanted)
            case "GET", ["attachments"]:
                found = box.find(message_id)
                files = found.files if found else {}
                items = [
                    {
                        "id": f"att-{name}",
                        "name": name,
                        "size": len(data),
                        "contentType": "application/pdf",
                    }
                    for name, data in files.items()
                ]
                return httpx.Response(200, json={"value": items})
            case "GET", ["attachments", attachment_id]:
                found = box.find(message_id)
                name = attachment_id.removeprefix("att-")
                if found is None or name not in found.files:
                    return _error(404, "ErrorItemNotFound", "The specified object was not found.")
                data = found.files[name]
                return httpx.Response(
                    200,
                    json={
                        "id": attachment_id,
                        "name": name,
                        "size": len(data),
                        "contentType": "application/pdf",
                        "contentBytes": base64.b64encode(data).decode(),
                    },
                )
            case _:
                return _error(404, "ErrorItemNotFound", f"The fake has no {method} {path}.")

    def _busy(self, address: str, who: str) -> Spans | None:
        """Someone's busy times as getSchedule shows them; None for one the rep can't see, or
        whose schedule fails this time."""
        if self._schedule_failures.get(who, 0) > 0:
            self._schedule_failures[who] -= 1
            return None
        if who == address:
            return [(e.start, e.end, "busy") for e in self.calendar(address).events]
        return self._others_busy.get(who)

    def _people_search(self, request: httpx.Request, address: str) -> httpx.Response:
        query = request.url.params.get("$search", "").strip('"').lower()
        found = [
            {
                "displayName": p.name,
                "scoredEmailAddresses": [{"address": e} for e in p.emails],
                "phones": [{"number": n} for n in p.phones],
                "companyName": p.company,
                "jobTitle": p.title,
                "personType": {"class": "Person", "subclass": p.subclass},
            }
            for p in self.people(address)
            if query in p.name.lower() or any(query in e.lower() for e in p.emails)
        ]
        return httpx.Response(200, json={"value": found})

    def _list(self, box: OutlookBox, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "$search" in params and _search_clause(params["$search"]) is None:
            return _error(400, "BadRequest", f"Syntax error in '{params['$search']}'.")
        found = sorted(box.mail, key=lambda m: m.received, reverse=True)
        clauses = [c for c in params.get("$filter", "").split(" and ") if c]
        ordered = params.get("$orderby", "").split(" ")[0]
        # Graph: a property in $orderby must also come first in $filter, or the request fails
        # (learn.microsoft.com/en-us/graph/api/user-list-messages).
        if ordered and clauses and not clauses[0].startswith(f"{ordered} "):
            return _error(400, "InefficientFilter", "The restriction or sort order is too complex.")
        for clause in clauses:
            kept = _kept_by(clause)
            if kept is None:
                return _error(400, "BadRequest", f"The fake can't filter by {clause}.")
            found = [m for m in found if kept(m)]
        top = int(params.get("$top", "50"))
        prefer_text = "text" in request.headers.get("prefer", "")
        return httpx.Response(
            200, json={"value": [_message(m, text=prefer_text) for m in found[:top]]}
        )

    def _new_draft(
        self, box: OutlookBox, body: Json, *, reply_to: str | None = None, immutable: bool
    ) -> httpx.Response:
        draft = Draft(
            f"draft-{next(self._ids)}", dict(body), reply_to=reply_to, immutable=immutable
        )
        box.drafts[draft.draft_id] = draft
        return httpx.Response(201, json={"id": draft.draft_id, **draft.body})

    def _sent(self, address: str, draft: Draft) -> OutlookMail:
        """The draft as Sent Items holds it once sent: under a new id unless it was made with
        immutable ids, dated now."""
        serial = next(self._ids)
        sent_id = draft.draft_id if draft.immutable else f"sent-{serial}"
        when = self._clock.now if self._clock is not None else datetime.now(UTC)

        def people(field: str) -> list[str]:
            recipients: list[Json] = draft.body.get(field) or []
            named = [
                (r["emailAddress"].get("name"), r["emailAddress"]["address"]) for r in recipients
            ]
            return [f"{name} <{address}>" if name else address for name, address in named]

        return OutlookMail(
            sent_id,
            f"conv-{draft.draft_id}",
            address,
            str(draft.body.get("subject", "")),
            to=people("toRecipients"),
            cc=people("ccRecipients"),
            bcc=people("bccRecipients"),
            received=when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            folder="outbox" if self.holds_in_outbox else "sentitems",
            rfc_id=f"<sent-{serial}@northwind.outlook.com>",
            properties=graph_properties.properties_of(draft.body),
        )


def _carrying(box: OutlookBox, property_id: str, value: str, *, top: int) -> httpx.Response:
    """Sent Items' messages whose extended property `property_id` holds `value`."""
    found = [
        {"id": mail.message_id}
        for mail in box.mail
        if mail.folder == "sentitems" and mail.properties.get(property_id) == value
    ]
    return httpx.Response(200, json={"value": found[:top]})


def _checked(mail: "OutlookMail") -> list[Json]:
    """Exchange's own sender checks, at the top as it stamps mail it received: passing for the
    From address's domain unless the mail carries its own Authentication-Results; none on mail
    the user sent or drafted."""
    if mail.folder != "inbox" or any(n.lower() == "authentication-results" for n in mail.headers):
        return []
    domain = mail.sender.rstrip(">").rpartition("@")[2]
    return [
        {
            "name": "Authentication-Results",
            "value": f"spf=pass (sender IP is 192.0.2.1) smtp.mailfrom={domain}; "
            f"dkim=pass header.d={domain}; dmarc=pass action=none header.from={domain}; "
            "compauth=pass reason=100",
        }
    ]


def _message(mail: OutlookMail, *, text: bool) -> Json:
    def who(address: str) -> Json:
        name, _, rest = address.partition(" <")
        email = rest.rstrip(">") if rest else address
        return {"emailAddress": {"name": name if rest else "", "address": email}}

    found = raw_mail.graph_body(mail.raw, text=text) if mail.raw else None
    return {
        "id": mail.message_id,
        "conversationId": mail.conversation_id,
        "subject": mail.subject,
        "from": who(mail.sender),
        "toRecipients": [who(a) for a in mail.to],
        "ccRecipients": [who(a) for a in mail.cc],
        "bccRecipients": [who(a) for a in mail.bcc],
        "parentFolderId": mail.folder,
        "isDraft": mail.folder == "drafts",
        "internetMessageHeaders": [
            *_checked(mail),
            *({"name": n, "value": v} for n, v in mail.headers.items()),
        ],
        "receivedDateTime": mail.received,
        "isRead": not mail.unread,
        "hasAttachments": found["hasAttachments"] if found else bool(mail.files),
        "bodyPreview": " ".join(mail.text.split())[:255] if found else mail.text[:100],
        "body": found["body"]
        if found
        else {
            "contentType": "text" if text else "html",
            "content": mail.text if text else f"<p>{mail.text}</p>",
        },
        "internetMessageId": mail.rfc_id or f"<{mail.message_id}@outlook.example>",
        "webLink": f"https://outlook.office365.com/owa/?ItemID={mail.message_id}&exvsurl=1",
    }


def _kept_by(clause: str) -> Callable[[OutlookMail], bool] | None:
    """Which messages one `$filter` clause keeps; None for one the fake doesn't read."""
    name, _, value = clause.partition(" ")
    match name, value.partition(" ")[0], value.partition(" ")[2].strip("'"):
        case "conversationId", "eq", wanted:
            return lambda m: m.conversation_id == wanted
        case "isRead", "eq", ("true" | "false") as read:
            return lambda m: m.unread == (read == "false")
        case "receivedDateTime", "ge", since:
            return lambda m: m.received >= since
        case "receivedDateTime", "lt", until:
            return lambda m: m.received < until
        case _:
            return None


def _search_clause(searched: str) -> str | None:
    """The clause inside `$search` as Graph reads it, None when it can't: "The whole clause must
    be enclosed in double quotes. If it contains double quotes or backslash, escape it with a
    backslash." (learn.microsoft.com/en-us/graph/search-query-parameter)"""
    if len(searched) < 2 or searched[0] != '"' or searched[-1] != '"':
        return None
    clause, escaped = "", False
    for character in searched[1:-1]:
        if escaped:
            clause, escaped = clause + character, False
        elif character == "\\":
            escaped = True
        elif character == '"':
            return None
        else:
            clause += character
    return None if escaped else clause


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})
