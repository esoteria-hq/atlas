"""Google's clients for each kind of work: Gmail and Google Calendar (and reading each into the
Rolodex), Drive (with Docs, Sheets and Slides) and People."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from weakref import WeakKeyDictionary

import httpx

from atlas import config, item_links
from atlas.connection_problems import capture_problems, record_problem
from atlas.connections.clients import (
    ATLAS_FOLDER,
    Clients,
    Line,
    OfficeFile,
    OfficeKind,
    Sheets,
)
from atlas.integrations import (
    file_text,
    gmail,
    google_converted,
    google_documents,
    google_drive,
    google_people,
)
from atlas.integrations import google_calendar as gcal
from atlas.integrations import google_calendar_reading as gcal_reading
from atlas.integrations.calendar_types import (
    BusyTimes,
    CalendarChanges,
    CalendarEvent,
    CalendarMeeting,
    EventFields,
    EventListing,
)
from atlas.integrations.contact_types import PeopleFound
from atlas.integrations.errors import ProviderError
from atlas.integrations.file_types import FileItem
from atlas.integrations.google import all_of_drive
from atlas.integrations.mail_types import (
    Attachment,
    DraftInMail,
    MailChanges,
    MailHeaders,
    MailMessage,
    MailPage,
    MailThread,
    Outgoing,
    ReplyTo,
    SearchFields,
    SendAs,
    ThreadSummary,
)
from atlas.integrations.mime import STAMP_HEADER, email_bytes, message_id
from atlas.integrations.office_outline import Outline
from atlas.store.drive_files import DriveFileKind

logger = logging.getLogger(__name__)


class _Gmail:
    # Gmail's search, which `find_sent` reads, may list a fresh send a minute or two late.
    sent_lags_by = timedelta(minutes=2)

    def __init__(self) -> None:
        self._atlas_labels: WeakKeyDictionary[httpx.AsyncClient, dict[str, str]] = (
            WeakKeyDictionary()
        )

    async def search(self, line: Line, fields: SearchFields, *, limit: int) -> list[ThreadSummary]:
        """Newest first; each thread's summary is its own request, so each keeps within Gmail's
        quota."""
        http, zone = line.http, config.rep_timezone() or UTC
        query = gmail.search_query(fields, zone)
        ids = await _paced(
            line,
            gmail.THREAD_UNITS,
            lambda token: gmail.thread_ids(http, token, query, limit=limit),
        )
        if not ids and (fallback := gmail.relaxed_search_query(fields, zone)):
            ids = await _paced(
                line,
                gmail.THREAD_UNITS,
                lambda token: gmail.thread_ids(http, token, fallback, limit=limit),
            )
        return list(
            await asyncio.gather(
                *(
                    _paced(line, gmail.THREAD_UNITS, _summary_of(http, thread_id))
                    for thread_id in ids
                )
            )
        )

    async def search_spam(
        self, line: Line, query: str = "", *, limit: int = 20
    ) -> list[ThreadSummary]:
        """Spam threads matching `query`, newest first, paced within Gmail's quota."""
        http = line.http
        ids = await _paced(
            line,
            gmail.THREAD_UNITS,
            lambda token: gmail.search_spam(http, token, query, limit=limit),
        )
        return list(
            await asyncio.gather(
                *(
                    _paced(line, gmail.THREAD_UNITS, _summary_of(http, thread_id))
                    for thread_id in ids
                )
            )
        )

    async def unspam_message(self, line: Line, message_id: str) -> None:
        """Move a Gmail message out of SPAM and back into INBOX."""
        http = line.http
        await _paced(
            line,
            gmail.MODIFY_UNITS,
            lambda token: gmail.unspam_message(http, token, message_id),
        )

    async def read_thread(self, line: Line, thread_id: str) -> MailThread:
        http = line.http
        return await _paced(
            line, gmail.THREAD_UNITS, lambda token: gmail.read_thread(http, token, thread_id)
        )

    async def read_message(self, line: Line, message_id: str) -> MailMessage:
        http = line.http
        return await _paced(
            line, gmail.MESSAGE_UNITS, lambda token: gmail.read_message(http, token, message_id)
        )

    async def reply_to(self, line: Line, thread_id: str) -> ReplyTo:
        http, account = line.http, line.account
        return await _paced(
            line,
            gmail.THREAD_UNITS,
            lambda token: gmail.reply_to(http, token, thread_id, account=account),
        )

    async def send(self, line: Line, email: Outgoing) -> str:
        http, message, thread = line.http, _mime(email), email.thread_id
        return await _paced(
            line,
            gmail.SEND_UNITS,
            lambda token: gmail.send(http, token, message, thread_id=thread),
        )

    async def find_sent(self, line: Line, stamp: str, *, since: float, until: float) -> str | None:
        http, sent_as = line.http, message_id(stamp, line.account)
        return await _paced(
            line,
            2 * gmail.MESSAGE_UNITS,
            lambda token: gmail.find_sent(
                http,
                token,
                message_id=sent_as,
                stamp=stamp,
                stamp_header=STAMP_HEADER,
                since=since,
                until=until,
            ),
        )

    async def link(self, line: Line, message_id: str) -> str | None:
        # Gmail's API gives no web link; its web app opens a message's thread by the same id.
        return item_links.gmail(line.account, message_id)

    async def save_draft(
        self, line: Line, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail:
        http, message, thread = line.http, _mime(email), email.thread_id
        saved = await _paced(
            line,
            gmail.DRAFT_UNITS,
            lambda token: gmail.save_draft(
                http, token, message, thread_id=thread, replacing=replacing
            ),
        )
        if saved.version:
            await self._label_draft(line, saved.version)
        return saved

    async def _label_draft(self, line: Line, message_id: str) -> None:
        http = line.http
        labels = self._atlas_labels.setdefault(http, {})
        cached = labels.get(line.account)
        with capture_problems():
            try:
                if cached is not None:
                    try:
                        await _paced(
                            line,
                            gmail.MODIFY_UNITS,
                            lambda token: gmail.add_label(http, token, message_id, cached),
                        )
                        return
                    except ProviderError as error:
                        if error.kind != "not_found" and error.status not in (400, 404):
                            raise
                        labels.pop(line.account, None)
                label_id = await _paced(
                    line,
                    gmail.LABEL_CREATE_UNITS,
                    lambda token: gmail.ensure_label(http, token),
                )
                labels[line.account] = label_id
                await _paced(
                    line,
                    gmail.MODIFY_UNITS,
                    lambda token: gmail.add_label(http, token, message_id, label_id),
                )
            except (ProviderError, httpx.HTTPError) as error:
                logger.warning(
                    "Could not apply Atlas label to Gmail draft %s: %s", message_id, error
                )

    async def attachment_info(self, line: Line, message_id: str, attachment_id: str) -> Attachment:
        http = line.http
        return await _paced(
            line,
            gmail.MESSAGE_UNITS,
            lambda token: gmail.attachment_info(http, token, message_id, attachment_id),
        )

    async def attachment(self, line: Line, message_id: str, attachment_id: str) -> bytes:
        http = line.http
        return await _paced(
            line,
            gmail.MESSAGE_UNITS,
            lambda token: gmail.attachment(http, token, message_id, attachment_id),
        )

    async def signature(self, line: Line) -> str:
        http, account = line.http, line.account
        return await _paced(
            line, gmail.SETTINGS_UNITS, lambda token: gmail.signature(http, token, account)
        )

    async def send_as_options(self, line: Line) -> list[SendAs]:
        http = line.http
        return await _paced(
            line, gmail.SETTINGS_UNITS, lambda token: gmail.send_as_options(http, token)
        )


class _GmailReading:
    @property
    def per_minute(self) -> int:
        # Gmail charges 20 quota units a message's headers and allows each user 6,000 a minute
        # (https://developers.google.com/workspace/gmail/api/reference/quota): a page of 100 every
        # half minute leaves a third to the user.
        return 200

    async def own_addresses(self, line: Line) -> list[str]:
        http = line.http
        return await _paced(
            line, gmail.SETTINGS_UNITS, lambda token: gmail.send_as_addresses(http, token)
        )

    async def marker(self, line: Line, *, now: float) -> str:
        http = line.http
        return await _paced(line, gmail.SETTINGS_UNITS, lambda token: gmail.history_id(http, token))

    async def page(
        self, line: Line, *, after: float, before: float | None, cursor: str | None, now: float
    ) -> MailPage:
        http = line.http
        ids, next_cursor = await _paced(
            line,
            gmail.MESSAGE_UNITS,
            lambda token: gmail.message_ids(
                http, token, after=after, before=before, page_token=cursor, size=100
            ),
        )
        return MailPage(await _headers(line, ids), next_cursor)

    async def changes(self, line: Line, marker: str, *, cursor: str | None) -> MailChanges | None:
        """None once Gmail no longer keeps history back to the id. The marker is the history id as
        the first page was read, so what arrives meanwhile is read again next time."""
        http = line.http
        first, _, page_token = cursor.partition(" ") if cursor is not None else ("", "", None)
        added = await _paced(
            line,
            gmail.HISTORY_UNITS,
            lambda token: gmail.added_since(http, token, marker, page_token=page_token, size=100),
        )
        if added is None:
            return None
        history_id = first or added.history_id
        headers = await _headers(line, added.message_ids)
        filed_away = await _filed_away(line, added.quiet)
        if added.page_token is not None:
            return MailChanges(headers, f"{history_id} {added.page_token}", None, filed_away)
        return MailChanges(headers, None, history_id, filed_away)

    async def message(self, line: Line, provider_id: str) -> MailHeaders | None:
        return await _paced(line, gmail.MESSAGE_UNITS, _headers_of(line.http, provider_id))


# Headers read at once: more bursts past Gmail's per-second quota.
_HEADERS_AT_ONCE = 5


async def _headers(line: Line, message_ids: list[str]) -> list[MailHeaders]:
    found: list[MailHeaders | None] = []
    for start in range(0, len(message_ids), _HEADERS_AT_ONCE):
        batch = message_ids[start : start + _HEADERS_AT_ONCE]
        found += await asyncio.gather(
            *(_paced(line, gmail.MESSAGE_UNITS, _headers_of(line.http, each)) for each in batch)
        )
    return [headers for headers in found if headers is not None]


def _summary_of(
    http: httpx.AsyncClient, thread_id: str
) -> Callable[[str], Awaitable[ThreadSummary]]:
    return lambda token: gmail.thread_summary(http, token, thread_id)


async def _paced[T](line: Line, units: int, request: Callable[[str], Awaitable[T]]) -> T:

    async def paced(token: str) -> T:
        await line.keep_within(gmail.LIMITS, gmail.QUOTA, units=units)
        return await request(token)

    return await line.call(paced)


def _headers_of(
    http: httpx.AsyncClient, message_id: str, *, filed_away: bool = False
) -> Callable[[str], Awaitable[MailHeaders | None]]:
    return lambda token: gmail.message_headers(http, token, message_id, filed_away=filed_away)


async def _filed_away(line: Line, quiet: list[tuple[str, str]]) -> list[tuple[MailHeaders, str]]:
    found: list[tuple[MailHeaders, str]] = []
    for start in range(0, len(quiet), _HEADERS_AT_ONCE):
        batch = quiet[start : start + _HEADERS_AT_ONCE]
        read = await asyncio.gather(
            *(
                _paced(line, gmail.MESSAGE_UNITS, _headers_of(line.http, each, filed_away=True))
                for each, _ in batch
            )
        )
        found += [(headers, why) for headers, (_, why) in zip(read, batch, strict=True) if headers]
    return found


class _GoogleCalendar:
    async def events(self, line: Line, *, start: datetime, end: datetime) -> EventListing:
        http = line.http
        return await line.call(lambda token: gcal.events(http, token, start=start, end=end))

    async def event(self, line: Line, calendar_id: str, event_id: str) -> CalendarEvent:
        http = line.http
        return await line.call(lambda token: gcal.event(http, token, calendar_id, event_id))

    async def busy(
        self, line: Line, guests: list[str], *, start: datetime, end: datetime
    ) -> BusyTimes:
        http = line.http
        return await line.call(lambda token: gcal.busy(http, token, guests, start=start, end=end))

    async def create(
        self,
        line: Line,
        calendar_id: str,
        fields: EventFields,
        *,
        notify: bool,
        stamp: str | None = None,
    ) -> str:
        http, event_id = line.http, gcal.event_id_for(stamp) if stamp else None
        return await line.call(
            lambda token: gcal.create(
                http, token, calendar_id, fields, notify=notify, request_id=event_id
            )
        )

    async def find_created(self, line: Line, calendar_id: str, stamp: str) -> str | None:
        http, event_id = line.http, gcal.event_id_for(stamp)
        return await line.call(lambda token: gcal.made(http, token, calendar_id, event_id))

    async def update(
        self, line: Line, calendar_id: str, event_id: str, fields: EventFields, *, notify: bool
    ) -> str:
        http = line.http
        return await line.call(
            lambda token: gcal.update(http, token, calendar_id, event_id, fields, notify=notify)
        )

    async def cancel(
        self, line: Line, calendar_id: str, event_id: str, *, notify: bool, attendees: list[str]
    ) -> str:
        http, account = line.http, line.account
        return await line.call(
            lambda token: gcal.cancel(
                http, token, calendar_id, event_id, notify=notify, account=account
            )
        )

    async def respond(self, line: Line, calendar_id: str, event_id: str, response: str) -> str:
        http, account = line.http, line.account
        return await line.call(
            lambda token: gcal.respond(
                http, token, calendar_id, event_id, account=account, response=response
            )
        )


class _GoogleCalendarReading:
    async def marker(self, line: Line, *, since: float, until: float) -> str:
        http = line.http
        page: str | None = None
        while True:
            page, token = await line.call(
                lambda access, page=page: gcal_reading.sync_page(
                    http, access, since=since, until=until, page_token=page
                )
            )
            if token is not None:
                return json.dumps({"token": token, "until": until})
            if page is None:
                raise ProviderError("failed", "Google gave Atlas no sync token for the calendar.")

    async def meetings(self, line: Line, *, since: float, before: float) -> list[CalendarMeeting]:
        http = line.http
        found: list[CalendarMeeting] = []
        page: str | None = None
        while True:
            meetings, page = await line.call(
                lambda access, page=page: gcal_reading.meetings_between(
                    http, access, since=since, before=before, page_token=page
                )
            )
            found += meetings
            if page is None:
                return found

    async def changes(
        self, line: Line, marker: str, *, cursor: str | None, ahead_to: float
    ) -> CalendarChanges | None:
        held = json.loads(marker)
        token, until, http = str(held["token"]), float(held["until"]), line.http
        if until < ahead_to:
            return None
        found = await line.call(
            lambda access: gcal_reading.changes(http, access, token, page_token=cursor)
        )
        if found is None:
            return None
        if found.page_token is not None:
            return CalendarChanges(found.meetings, found.page_token, None)
        if found.sync_token is None:
            raise ProviderError("failed", "Google gave Atlas no sync token for the calendar.")
        return CalendarChanges(
            found.meetings, None, json.dumps({"token": found.sync_token, "until": until})
        )


# Drive may show Atlas only the files it made (`drive.file`), while Docs, Sheets and Slides read
# any of theirs:
# docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md.
_CANT_OPEN = (
    "Google doesn't let Atlas open this file. Atlas reads any Google Doc, Sheet or Slides file by"
    " its link, and in Drive the files it made; for another file, ask the user to send it in this"
    " chat."
)
_NOT_SHOWN = (
    "Google Drive doesn't show Atlas this file: it works only with the files it made in Drive."
    " Atlas reads a Google Doc, Sheet or Slides file the user names (ReadConnectedFile); to send"
    " one, put its link in the message."
)
# An account connected earlier granted all of Drive, which shows Atlas every file the user can
# open, so a file Drive doesn't show isn't there or isn't theirs.
_NOT_FOUND = (
    "Google Drive has no file by this link or id that the user's account can open: it doesn't"
    " exist, or it isn't shared with them. Check the link with the user."
)


class _Drive:
    async def search(
        self, line: Line, *, words: str | None, name: str | None, kind: str | None, limit: int
    ) -> list[FileItem]:
        http, query = line.http, google_drive.search_query(words=words, name=name, kind=kind)
        return await line.call(lambda token: google_drive.search(http, token, query, limit=limit))

    async def item(self, line: Line, file_id: str) -> FileItem:
        """The file Drive shows Atlas, by its id or link."""
        http, file_id = line.http, google_documents.file_id(file_id)
        try:
            return await line.call(lambda token: google_drive.item(http, token, file_id))
        except ProviderError as error:
            if error.kind != "not_found":
                raise
            refusal = _NOT_FOUND if all_of_drive(line.scopes) else _NOT_SHOWN
            raise ProviderError("not_found", refusal) from error

    async def readable(self, line: Line, file_id: str) -> FileItem:
        """The file Drive shows Atlas, else the Doc, Sheet or Slides file its own app reads. An
        account that granted all of Drive sees every file the user can open there, so a file Drive
        doesn't show it is none of theirs."""
        http, file_id = line.http, google_documents.file_id(file_id)
        drive_problems: list[dict[str, object]] = []
        try:
            with capture_problems() as drive_problems:
                return await self.item(line, file_id)
        except ProviderError as error:
            if error.kind != "not_found" or all_of_drive(line.scopes):
                for problem in drive_problems:
                    record_problem(problem)
                raise
        found = await line.call(lambda token: google_documents.item(http, token, file_id))
        if found is None:
            for problem in drive_problems:
                record_problem(problem)
            raise ProviderError("not_found", _CANT_OPEN)
        return found

    async def download(self, line: Line, file_id: str) -> bytes:
        http = line.http
        return await line.call(lambda token: google_drive.download(http, token, file_id))

    async def native_text(self, line: Line, found: FileItem, *, sheet: str | None) -> str | None:
        """Docs as Markdown, Slides through the common Office reader, Sheets as CSV per sheet; a
        Doc or Slides file Drive doesn't show Atlas as its own app gives its words."""
        http, file_id = line.http, found.file_id
        if found.mime_type in (google_drive.GOOGLE_DOC, google_drive.GOOGLE_SLIDES):
            if not found.drive_hides:
                return await self._exported(line, found)
            read = (
                google_documents.doc_text
                if found.mime_type == google_drive.GOOGLE_DOC
                else google_documents.slides_text
            )
            return await line.call(lambda token: read(http, token, file_id))
        if found.mime_type == google_drive.GOOGLE_SHEET:
            sheets = await line.call(
                lambda token: google_drive.sheet_values(http, token, file_id, only=sheet)
            )
            return file_text.sheets_as_csv(sheets)
        return None

    async def sheet_titles(self, line: Line, found: FileItem) -> list[str]:
        if found.mime_type != google_drive.GOOGLE_SHEET:
            return []
        http, file_id = line.http, found.file_id
        return await line.call(lambda token: google_drive.sheet_titles(http, token, file_id))

    async def _exported(self, line: Line, found: FileItem) -> str:
        """A Doc or Slides file's words as Drive exports it. Raises ProviderError."""
        http, file_id = line.http, found.file_id
        wanted = "text/markdown" if found.mime_type == google_drive.GOOGLE_DOC else file_text.PPTX
        export_problems: list[dict[str, object]] = []
        try:
            with capture_problems() as export_problems:
                content = await line.call(
                    lambda token: google_drive.export(http, token, file_id, wanted)
                )
                return await asyncio.to_thread(file_text.text_of, content, wanted)
        except (ProviderError, ValueError) as error:
            if isinstance(error, ProviderError) and error.kind not in ("not_allowed", "failed"):
                for problem in export_problems:
                    record_problem(problem)
                raise
        content = await line.call(
            lambda token: google_drive.export(http, token, file_id, "text/plain")
        )
        text = await asyncio.to_thread(file_text.text_of, content, "text/plain")
        return (
            "[Incomplete file reading: structured Google export failed; "
            "plain text may omit content.]\n\n" + text
        )

    async def native_pdf(self, line: Line, found: FileItem) -> bytes | None:
        if not found.native:
            return None
        http, file_id = line.http, found.file_id
        return await line.call(
            lambda token: google_drive.export(http, token, file_id, "application/pdf")
        )

    async def only_the_rep_sees(self, line: Line, file_id: str) -> bool:
        """Whether only the user can see the file. One Drive hides from Atlas (it holds
        `drive.file`, and Atlas didn't make the file) hides who it is shared with too, so it
        counts as seen by others, as any file Drive can't answer for does: the side that keeps a
        card."""
        http = line.http
        problems: list[dict[str, object]] = []
        try:
            with capture_problems() as problems:
                return not await line.call(
                    lambda token: google_drive.seen_by_others(http, token, file_id)
                )
        except (ProviderError, httpx.HTTPError) as error:
            if isinstance(error, ProviderError) and error.kind == "needs_reconnect":
                for problem in problems:
                    record_problem(problem)
            return False

    async def save(self, line: Line, name: str, mime_type: str, content: bytes) -> str:
        http = line.http
        placed = await line.call(
            lambda token: google_drive.upload(http, token, name, mime_type, content)
        )
        return placed.link


class _DriveFiles:
    def kind(self, office: OfficeKind) -> DriveFileKind:
        return _GOOGLE_KINDS[office][0]

    def most_bytes(self, office: OfficeKind) -> int:
        return MOST_CONVERTED[office]

    async def atlas_folder(self, line: Line, recorded: str | None) -> str:
        http = line.http
        if recorded and await line.call(
            lambda token: google_drive.live_folder(http, token, recorded)
        ):
            return recorded
        return await line.call(lambda token: google_drive.create_folder(http, token, ATLAS_FOLDER))

    async def private(self, line: Line, folder: str) -> bool:
        http = line.http
        return not await line.call(lambda token: google_drive.seen_by_others(http, token, folder))

    async def place(self, line: Line, folder: str | None, file: OfficeFile) -> FileItem:
        http, (_, google_type) = line.http, _GOOGLE_KINDS[file.office]
        # A Google Sheet, Doc or Slides file is named without the ending an Office file keeps.
        title = PurePosixPath(file.name).stem if file.native else file.name
        return await line.call(
            lambda token: google_drive.upload(
                http,
                token,
                title,
                file.mime_type,
                file.content,
                as_type=google_type if file.native else None,
                folder=folder,
            )
        )

    @property
    def replacing(self) -> None:
        """Drive v3 takes no If-Match on an upload, so it has no replace it refuses once the
        file changed."""
        return None

    async def converted(self, line: Line, file_id: str, office: OfficeKind) -> Outline | None:
        http = line.http
        return await line.call(
            lambda token: google_converted.converted(http, token, file_id, office)
        )

    async def live(self, line: Line, file_id: str) -> bool:
        http = line.http
        return await line.call(lambda token: google_drive.live_file(http, token, file_id))

    async def current(self, line: Line, file_id: str, office: OfficeKind) -> bytes:
        http, wanted = line.http, _EXPORTED_AS[office]
        return await line.call(lambda token: google_drive.export(http, token, file_id, wanted))

    async def original(self, line: Line, file_id: str) -> bytes:
        http = line.http
        return await line.call(lambda token: google_drive.download(http, token, file_id))

    async def pages(self, line: Line, file_id: str) -> bytes:
        http = line.http
        return await line.call(
            lambda token: google_drive.export(http, token, file_id, "application/pdf")
        )

    async def sheets(self, line: Line, file_id: str, name: str) -> Sheets:
        http = line.http
        return await line.call(lambda token: google_drive.sheet_values(http, token, file_id))


# Drive converts up to 50 MB a document, 100 MB else (support.google.com/drive/answer/37603).
MOST_CONVERTED: dict[OfficeKind, int] = {
    "document": 50 * 1024 * 1024,
    "spreadsheet": 100 * 1024 * 1024,
    "presentation": 100 * 1024 * 1024,
}
_EXPORTED_AS: dict[OfficeKind, str] = {
    "spreadsheet": file_text.XLSX,
    "document": file_text.DOCX,
    "presentation": file_text.PPTX,
}
_GOOGLE_KINDS: dict[OfficeKind, tuple[DriveFileKind, str]] = {
    "spreadsheet": ("google_sheet", google_drive.GOOGLE_SHEET),
    "document": ("google_doc", google_drive.GOOGLE_DOC),
    "presentation": ("google_slides", google_drive.GOOGLE_SLIDES),
}


# Google says to warm up before a contact search; the searches of one chat turn share a warm-up.
_WARM_FOR = 5 * 60


class _People:
    def __init__(self) -> None:
        self._warmed: WeakKeyDictionary[httpx.AsyncClient, dict[str, float]] = WeakKeyDictionary()
        self._no_directory: WeakKeyDictionary[httpx.AsyncClient, set[str]] = WeakKeyDictionary()

    async def search(self, line: Line, query: str, *, limit: int) -> PeopleFound:
        """An account Google said has no directory (a personal one) isn't asked for it again in
        this process."""
        http = line.http
        warmed = self._warmed.setdefault(http, {})
        last = warmed.get(line.account)
        if last is None or line.now() - last >= _WARM_FOR:
            await line.call(lambda token: google_people.warm_up(http, token))
            warmed[line.account] = line.now()
        none = self._no_directory.setdefault(http, set())
        directory = line.account not in none
        searched = await line.call(
            lambda token: google_people.search(http, token, query, limit=limit, directory=directory)
        )
        if not searched.directory:
            none.add(line.account)
        return searched.found


def _mime(email: Outgoing) -> bytes:
    return email_bytes(
        sender_name=email.sender_name,
        sender=email.sender,
        to=email.to,
        cc=email.cc,
        bcc=email.bcc,
        subject=email.subject,
        body=email.body,
        in_reply_to=email.in_reply_to,
        references=email.references,
        attachments=email.attachments,
        signature=email.signature,
        footer=email.footer,
        stamp=email.stamp,
        forwarded_plain=email.forwarded_plain,
        forwarded_html=email.forwarded_html,
    )


async def search_spam(line: Line, query: str = "", *, limit: int = 20) -> list[ThreadSummary]:
    """Spam threads matching `query` on a Gmail connection, paced within Gmail's quota."""
    return await _GMAIL.search_spam(line, query, limit=limit)


async def unspam_message(line: Line, message_id: str) -> None:
    """Move a Gmail message out of SPAM and back into INBOX."""
    await _GMAIL.unspam_message(line, message_id)


_GMAIL = _Gmail()

CLIENTS = Clients(
    products={"mail": "Gmail", "calendar": "Calendar", "files": "Drive", "contacts": "Contacts"},
    mail=_GMAIL,
    mail_reading=_GmailReading(),
    calendar=_GoogleCalendar(),
    calendar_reading=_GoogleCalendarReading(),
    files=_Drive(),
    drive_files=_DriveFiles(),
    contacts=_People(),
)
