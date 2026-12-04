"""Microsoft's clients for each kind of work: Outlook mail and calendar (and reading each into the
Rolodex), OneDrive and SharePoint (and Drive files in the rep's Atlas folder), and the rep's
people; and the Outlook account's Deleted Items folder, and a OneDrive item's eTag and its content
replaced only while that is unchanged."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from atlas import config
from atlas.connections.clients import (
    ATLAS_FOLDER,
    ChangedSince,
    Clients,
    Line,
    OfficeFile,
    OfficeKind,
    Sheets,
)
from atlas.integrations import file_text, onedrive, outlook, outlook_people, outlook_reading
from atlas.integrations import outlook_calendar as ocal
from atlas.integrations import outlook_calendar_reading as ocal_reading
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
from atlas.integrations.mail_types import (
    Attachment,
    DraftChanged,
    DraftInMail,
    MailChanges,
    MailHeaders,
    MailPage,
    MailThread,
    Outgoing,
    ReplyTo,
    SearchFields,
    ThreadSummary,
)
from atlas.integrations.office_outline import Outline
from atlas.integrations.outlook_reading import FOLDERS
from atlas.store.drive_files import DriveFileKind

# The first read lists Inbox and Sent Items together a week at a time, so a page holds everything
# both received that week: reading resumes from a page's oldest message, which must leave nothing
# newer unread in either folder.
_WEEK = 7 * 24 * 60 * 60
# A delta link follows mail received from a little before it was made, in case this server's
# clock runs ahead of Microsoft's; what it would have missed, the read by date reads.
_CLOCKS_APART = 60 * 60

# The OneDrive folder files Atlas saves for the rep go into.
SAVED_TO = "Atlas"


class _Outlook:
    """An Outlook "thread" is its conversation; a reply is made with Graph's createReply so it
    stays in it."""

    # Exchange may hold a send in the Outbox for minutes (its sending limits), and `find_sent`
    # looks only in Sent Items, where it lands once it has gone.
    sent_lags_by = timedelta(minutes=8)

    async def search(self, line: Line, fields: SearchFields, *, limit: int) -> list[ThreadSummary]:
        http, zone = line.http, config.rep_timezone() or UTC
        return await line.call(
            lambda token: outlook.search(http, token, fields, zone=zone, limit=limit)
        )

    async def read_thread(self, line: Line, thread_id: str) -> MailThread:
        http = line.http
        return await line.call(lambda token: outlook.read_thread(http, token, thread_id))

    async def reply_to(self, line: Line, thread_id: str) -> ReplyTo:
        http, account = line.http, line.account
        return await line.call(
            lambda token: outlook.reply_to(http, token, thread_id, account=account)
        )

    async def send(self, line: Line, email: Outgoing) -> str:
        try:
            draft = await _draft(line, email)
        except httpx.HTTPError as error:
            # Outlook sends a draft: until it's asked to, nothing has gone.
            raise ProviderError(
                "failed",
                "Outlook didn't answer while Atlas prepared the email, so nothing was sent; it"
                " may be in your Drafts.",
            ) from error
        http = line.http
        return await line.call(lambda token: outlook.send_draft(http, token, draft))

    async def find_sent(self, line: Line, stamp: str, *, since: float, until: float) -> str | None:
        http = line.http
        return await line.call(lambda token: outlook.find_sent(http, token, stamp))

    async def link(self, line: Line, message_id: str) -> str | None:
        http = line.http
        return await line.call(lambda token: outlook.web_link(http, token, message_id))

    async def save_draft(
        self, line: Line, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail:
        http = line.http
        old = await _still_atlas(line, replacing) if replacing else None
        draft = await _draft(line, email)
        version = await line.call(lambda token: outlook.draft_version(http, token, draft))
        if old:
            # Graph can't swap a draft's attachments in one step: the new draft takes the old
            # one's place, which goes to Deleted Items (gone already: nothing to do).
            try:
                await line.call(lambda token: outlook.delete_message(http, token, old))
            except ProviderError as error:
                if error.kind != "not_found":
                    raise
        return DraftInMail(draft, version)

    async def attachment_info(self, line: Line, message_id: str, attachment_id: str) -> Attachment:
        http = line.http
        return await line.call(
            lambda token: outlook.attachment_info(http, token, message_id, attachment_id)
        )

    async def attachment(self, line: Line, message_id: str, attachment_id: str) -> bytes:
        http = line.http
        return await line.call(
            lambda token: outlook.attachment(http, token, message_id, attachment_id)
        )

    async def signature(self, line: Line) -> str:
        # Outlook keeps signatures in the rep's mail app, where Microsoft Graph can't read them.
        return ""


class _OutlookReading:
    """Outlook's Inbox and Sent Items, read with immutable ids. The marker is a Graph delta link
    per folder, held together as one JSON object."""

    @property
    def per_minute(self) -> int:
        # Graph allows a mailbox 10,000 requests in 10 minutes; at 100 messages a request this
        # is a tenth of that, leaving the rest to the rep's chat.
        return 10_000

    async def own_addresses(self, line: Line) -> list[str]:
        """The account's address and its aliases (Graph's proxyAddresses)."""
        http, account = line.http, line.account
        return await line.call(lambda token: outlook_reading.own_addresses(http, token, account))

    async def marker(self, line: Line, *, now: float) -> str:
        since = int(now) - _CLOCKS_APART
        return json.dumps({folder: await _delta_link(line, folder, since) for folder in FOLDERS})

    async def page(
        self, line: Line, *, after: float, before: float | None, cursor: str | None, now: float
    ) -> MailPage:
        """Everything both folders received in one week, newest first: the week before
        `cursor` (a page's start), else before `before`, else up to now."""
        if cursor is not None:
            end: int | None = int(cursor)
        else:
            end = int(before) if before is not None else None
        start = max(int(after), (end if end is not None else int(now)) - _WEEK)
        messages: list[MailHeaders] = []
        for folder in FOLDERS:
            messages += await _received_between(line, folder, start, end)
        messages.sort(key=lambda headers: headers.received, reverse=True)
        return MailPage(messages, str(start) if start > int(after) else None)

    async def changes(self, line: Line, marker: str, *, cursor: str | None) -> MailChanges | None:
        """A page of what Inbox, then Sent Items, received since its delta link. The cursor holds
        the folder being read, the link its next page is read from, and the new delta links of
        the folders already read, which the last page gives as the marker."""
        links: dict[str, str] = json.loads(marker)
        at: dict[str, Any] = json.loads(cursor) if cursor is not None else {}
        folder = str(at.get("folder") or FOLDERS[0])
        done: dict[str, str] = dict(at.get("done") or {})
        link, http = str(at.get("link") or links[folder]), line.http
        found = await line.call(lambda token: outlook_reading.changes(http, token, link))
        if found is None:
            return None
        if found.next_link is not None:
            on = {"folder": folder, "link": found.next_link, "done": done}
            return MailChanges(found.messages, json.dumps(on), None)
        done[folder] = str(found.delta_link)
        later = FOLDERS[FOLDERS.index(folder) + 1 :]
        if later:
            return MailChanges(found.messages, json.dumps({"folder": later[0], "done": done}), None)
        return MailChanges(found.messages, None, json.dumps(done))

    async def message(self, line: Line, provider_id: str) -> MailHeaders | None:
        """By its immutable id, which a sent draft keeps in Sent Items."""
        http = line.http
        return await line.call(lambda token: outlook_reading.message(http, token, provider_id))


async def _delta_link(line: Line, folder: str, since: int) -> str:
    http = line.http
    return await line.call(
        lambda token: outlook_reading.delta_link(http, token, folder, since=since)
    )


async def _received_between(
    line: Line, folder: str, since: int, before: int | None
) -> list[MailHeaders]:
    """Every message the folder received from `since` to before `before`, a page at a time."""
    http = line.http
    found: list[MailHeaders] = []
    link: str | None = None
    while True:
        page, link = await line.call(
            lambda token, link=link: outlook_reading.messages_between(
                http, token, folder, since=since, before=before, link=link
            )
        )
        found += page
        if link is None:
            return found


class _OutlookCalendar:
    async def events(self, line: Line, *, start: datetime, end: datetime) -> EventListing:
        http = line.http
        return await line.call(lambda token: ocal.events(http, token, start=start, end=end))

    async def event(self, line: Line, calendar_id: str, event_id: str) -> CalendarEvent:
        http = line.http
        return await line.call(lambda token: ocal.event(http, token, event_id))

    async def busy(
        self, line: Line, guests: list[str], *, start: datetime, end: datetime
    ) -> BusyTimes:
        http, people = line.http, [line.account, *guests]
        schedules = await line.call(
            lambda token: ocal.busy(http, token, people, start=start, end=end)
        )
        seen = schedules.busy
        mine = seen.pop(line.account, None)
        hours = schedules.working_hours.get(line.account)
        # Graph names the mailbox's own zone only with its working hours.
        zone = hours.zone if hours else ""
        if mine is None:
            problem = (
                "your calendar: Microsoft couldn't say when it is busy, so these free times may"
                " overlap its events."
            )
            return BusyTimes(None, seen, [problem], zone, hours)
        return BusyTimes(mine, seen, zone=zone, working_hours=hours)

    async def create(
        self,
        line: Line,
        calendar_id: str,
        fields: EventFields,
        *,
        notify: bool,
        stamp: str | None = None,
    ) -> str:
        """Outlook always tells an event's guests."""
        http, zone = line.http, config.rep_timezone()
        return await line.call(
            lambda token: ocal.create(http, token, fields, zone=zone, request_id=stamp, stamp=stamp)
        )

    async def find_created(self, line: Line, calendar_id: str, stamp: str) -> str | None:
        http = line.http
        return await line.call(lambda token: ocal.find_created(http, token, stamp))

    async def update(
        self, line: Line, calendar_id: str, event_id: str, fields: EventFields, *, notify: bool
    ) -> str:
        http, zone = line.http, config.rep_timezone()
        return await line.call(lambda token: ocal.update(http, token, event_id, fields, zone=zone))

    async def cancel(
        self, line: Line, calendar_id: str, event_id: str, *, notify: bool, attendees: list[str]
    ) -> str:
        """Sent to the guests as a cancellation when there are any besides the rep; declined
        when someone else organized it."""
        http = line.http
        guests = [a for a in attendees if a.lower() != line.account]
        return await line.call(
            lambda token: ocal.cancel(http, token, event_id, tell_guests=bool(guests))
        )

    async def respond(self, line: Line, calendar_id: str, event_id: str, response: str) -> str:
        http = line.http
        return await line.call(lambda token: ocal.respond(http, token, event_id, response))


class _OutlookCalendarReading:
    """The rep's Outlook calendar, read with immutable ids. The marker is a calendar view delta
    link and how far ahead its window reaches, held together as one JSON object."""

    async def marker(self, line: Line, *, since: float, until: float) -> str:
        http = line.http
        link: str | None = None
        while True:
            link, delta = await line.call(
                lambda token, link=link: ocal_reading.delta_page(
                    http, token, since=since, until=until, link=link
                )
            )
            if delta is not None:
                return json.dumps({"link": delta, "until": until})
            if link is None:
                raise ProviderError(
                    "failed", "Microsoft gave Atlas no delta link for the calendar."
                )

    async def meetings(self, line: Line, *, since: float, before: float) -> list[CalendarMeeting]:
        http, account = line.http, line.account
        found: list[CalendarMeeting] = []
        link: str | None = None
        while True:
            meetings, link = await line.call(
                lambda token, link=link: ocal_reading.meetings_between(
                    http, token, account, since=since, before=before, link=link
                )
            )
            found += meetings
            if link is None:
                return found

    async def changes(
        self, line: Line, marker: str, *, cursor: str | None, ahead_to: float
    ) -> CalendarChanges | None:
        """A page of what changed since the delta link; the cursor is the next page's link."""
        held = json.loads(marker)
        until, http, account = float(held["until"]), line.http, line.account
        if until < ahead_to:
            return None
        link = cursor or str(held["link"])
        found = await line.call(lambda token: ocal_reading.changes(http, token, account, link))
        if found is None:
            return None
        if found.next_link is not None:
            return CalendarChanges(found.meetings, found.next_link, None)
        if found.delta_link is None:
            raise ProviderError("failed", "Microsoft gave Atlas no delta link for the calendar.")
        return CalendarChanges(
            found.meetings, None, json.dumps({"link": found.delta_link, "until": until})
        )


class _OneDrive:
    """OneDrive and SharePoint hold only ordinary files, none that only Microsoft's own apps
    open; Atlas puts files there by saving them, and its Drive files (`_DriveFiles`)."""

    async def search(
        self, line: Line, *, words: str | None, name: str | None, kind: str | None, limit: int
    ) -> list[FileItem]:
        http = line.http
        return await line.call(
            lambda token: onedrive.search(
                http, token, words=words, name=name, kind=kind, limit=limit
            )
        )

    async def item(self, line: Line, file_id: str) -> FileItem:
        http = line.http
        return await line.call(lambda token: onedrive.item(http, token, file_id))

    async def readable(self, line: Line, file_id: str) -> FileItem:
        return await self.item(line, file_id)

    async def download(self, line: Line, file_id: str) -> bytes:
        http = line.http
        return await line.call(lambda token: onedrive.download(http, token, file_id))

    async def native_text(self, line: Line, found: FileItem, *, sheet: str | None) -> str | None:
        return None

    async def native_pdf(self, line: Line, found: FileItem) -> bytes | None:
        return None

    async def only_the_rep_sees(self, line: Line, file_id: str) -> bool:
        http = line.http
        try:
            return not await line.call(lambda token: onedrive.seen_by_others(http, token, file_id))
        except (ProviderError, httpx.HTTPError):
            return False

    async def save(self, line: Line, name: str, mime_type: str, content: bytes) -> str:
        http = line.http
        return await line.call(lambda token: onedrive.upload(http, token, SAVED_TO, name, content))


class _DriveFiles:
    """Drive files: a workbook, document or deck kept as the Excel, Word or PowerPoint file it
    is, in the Atlas folder of the rep's OneDrive, which opens it in the app on the web; read as
    it is now, its pages as Graph converts it to a PDF."""

    def kind(self, office: OfficeKind) -> DriveFileKind:
        return _MICROSOFT_KINDS[office]

    def most_bytes(self, office: OfficeKind) -> int:
        return _MOST_UPLOADED

    async def atlas_folder(self, line: Line, recorded: str | None) -> str:
        http = line.http
        if recorded and await line.call(lambda token: onedrive.live_folder(http, token, recorded)):
            return recorded
        return await line.call(lambda token: onedrive.create_folder(http, token, ATLAS_FOLDER))

    async def private(self, line: Line, folder: str) -> bool:
        http = line.http
        return not await line.call(lambda token: onedrive.seen_by_others(http, token, folder))

    async def place(self, line: Line, folder: str | None, file: OfficeFile) -> FileItem:
        http = line.http
        return await line.call(
            lambda token: onedrive.place(http, token, folder, file.name, file.content)
        )

    @property
    def replacing(self) -> "_DriveFiles":
        """OneDrive refuses an upload whose If-Match eTag the file no longer has."""
        return self

    async def replace(self, line: Line, file_id: str, file: OfficeFile, version: str) -> FileItem:
        try:
            return await replace_unchanged(line, file_id, file.content, version)
        except ProviderError as error:
            if error.status == onedrive.CHANGED:
                raise ChangedSince(f"{file.name} changed since Atlas wrote it.") from error
            raise

    async def converted(self, line: Line, file_id: str, office: OfficeKind) -> Outline | None:
        return None

    async def live(self, line: Line, file_id: str) -> bool:
        http = line.http
        return await line.call(lambda token: onedrive.live_file(http, token, file_id))

    async def current(self, line: Line, file_id: str, office: OfficeKind) -> bytes:
        http = line.http
        return await line.call(lambda token: onedrive.download(http, token, file_id))

    async def original(self, line: Line, file_id: str) -> bytes:
        http = line.http
        return await line.call(lambda token: onedrive.download(http, token, file_id))

    async def pages(self, line: Line, file_id: str) -> bytes:
        http = line.http
        return await line.call(lambda token: onedrive.download(http, token, file_id, as_pdf=True))

    async def sheets(self, line: Line, file_id: str, name: str) -> Sheets:
        content = await self.current(line, file_id, "spreadsheet")
        kind = file_text.readable("", name) or file_text.XLSX
        read = await asyncio.to_thread(file_text.extract, content, kind)
        if read.status == "failed":
            raise ValueError(read.problem or f"Atlas couldn't read {name}.")
        return read.sheets


# The biggest file Graph takes in one upload, as Atlas places a Drive file, in bytes
# (learn.microsoft.com/en-us/graph/api/driveitem-put-content).
_MOST_UPLOADED = 250 * 1024 * 1024
_MICROSOFT_KINDS: dict[OfficeKind, DriveFileKind] = {
    "spreadsheet": "excel",
    "document": "word",
    "presentation": "powerpoint",
}


class _People:
    async def search(self, line: Line, query: str, *, limit: int) -> PeopleFound:
        """Microsoft's people for the rep."""
        http = line.http
        return PeopleFound(
            await line.call(lambda token: outlook_people.search(http, token, query, limit=limit))
        )


async def etag(line: Line, file_id: str) -> str:
    """The OneDrive item `file_id`'s eTag now. Raises ProviderError."""
    http = line.http
    return await line.call(lambda token: onedrive.etag(http, token, file_id))


async def replace_unchanged(line: Line, file_id: str, content: bytes, etag: str) -> FileItem:
    """`content` as the OneDrive file `file_id`'s new content, keeping its id, link and sharing,
    only while its eTag (or cTag) is still `etag`. Raises ProviderError (status
    `onedrive.CHANGED` once it changed)."""
    http = line.http
    return await line.call(
        lambda token: onedrive.replace_unchanged(http, token, file_id, content, etag)
    )


async def deleted_items(line: Line) -> str:
    """The id of the Outlook account's Deleted Items folder. Raises ProviderError."""
    http = line.http
    return await line.call(lambda token: outlook.folder_id(http, token, "deleteditems"))


async def _draft(line: Line, email: Outgoing) -> str:
    """The email as an Outlook draft, made a step at a time (the draft, then each attachment),
    each tried again on its own, so a busy Graph never leaves a second draft or attachment."""
    http = line.http
    draft = await line.call(lambda token: outlook.create_draft(http, token, email))
    for file in email.attachments:
        await _attach(line, draft, file)
    return draft


async def _still_atlas(line: Line, saved: DraftInMail) -> str | None:
    """The id of Atlas's earlier draft while it is still as Atlas left it, to be replaced; None once
    it was sent or deleted. Raises DraftChanged when the user changed it since."""
    http = line.http
    try:
        version = await line.call(lambda token: outlook.draft_version(http, token, saved.draft_id))
    except ProviderError as error:
        if error.kind != "not_found":
            raise
        return None
    if version is None:
        return None
    if version != saved.version:
        raise DraftChanged
    return saved.draft_id


async def _attach(line: Line, draft: str, file: tuple[str, str, bytes]) -> None:
    http = line.http
    await line.call(lambda token: outlook.attach(http, token, draft, file))


CLIENTS = Clients(
    products={
        "mail": "Outlook",
        "calendar": "Calendar",
        "files": "OneDrive",
        "contacts": "Contacts",
    },
    mail=_Outlook(),
    mail_reading=_OutlookReading(),
    calendar=_OutlookCalendar(),
    calendar_reading=_OutlookCalendarReading(),
    files=_OneDrive(),
    drive_files=_DriveFiles(),
    contacts=_People(),
)
