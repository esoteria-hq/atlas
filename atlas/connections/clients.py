"""Provider clients for each kind of work a connection does: mail, calendar, files, people,
Slack, Notion, CRM, and an app's or a finance provider's own."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from atlas.connections.line import Line, ResearchLine
from atlas.integrations.apollo import ApolloTool
from atlas.integrations.app_actions import AppAction
from atlas.integrations.calendar_types import (
    BusyTimes,
    CalendarChanges,
    CalendarEvent,
    CalendarMeeting,
    EventFields,
    EventListing,
)
from atlas.integrations.contact_types import PeopleFound
from atlas.integrations.crm_types import (
    CrmEditable,
    CrmField,
    CrmKind,
    CrmObject,
    CrmPage,
    CrmPerson,
    CrmRecord,
    ReadIn,
)
from atlas.integrations.errors import ProviderError
from atlas.integrations.file_types import FileItem
from atlas.integrations.finance_catalogue import Catalogue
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
from atlas.integrations.office_outline import Office, Outline
from atlas.integrations.slack_files import SlackFile
from atlas.integrations.slack_uploads import SharedFile, Upload
from atlas.integrations.slack_web import (
    MessagePage,
    SearchPage,
    SlackChannel,
    SlackMessage,
    SlackPerson,
)
from atlas.store.drive_files import DriveFileKind


class Mail(Protocol):
    sent_lags_by: timedelta  # How long a send it took may still be missing from `find_sent`.

    async def search(
        self, line: Line, fields: SearchFields, *, limit: int
    ) -> list[ThreadSummary]: ...

    async def read_thread(self, line: Line, thread_id: str) -> MailThread: ...

    async def read_message(self, line: Line, message_id: str) -> MailMessage: ...

    async def reply_to(self, line: Line, thread_id: str) -> ReplyTo: ...

    async def send(self, line: Line, email: Outgoing) -> str: ...

    async def find_sent(self, line: Line, stamp: str, *, since: float, until: float) -> str | None:
        """None when it isn't in the account's sent mail from `since` to `until` (Unix seconds).
        Raises ProviderError when the provider can't say."""
        ...

    async def link(self, line: Line, message_id: str) -> str | None:
        """None when the provider gives no way to open it in its own mail app."""
        ...

    async def save_draft(
        self, line: Line, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail: ...

    async def attachment_info(
        self, line: Line, message_id: str, attachment_id: str
    ) -> Attachment: ...

    async def attachment(self, line: Line, message_id: str, attachment_id: str) -> bytes: ...

    async def signature(self, line: Line) -> str:
        """HTML; "" when the user has none or the service doesn't say."""
        ...

    async def send_as_options(self, line: Line) -> list[SendAs]:
        """Verified addresses the account can send from, primary first."""
        ...


class MailReading(Protocol):
    """Pages are newest first. `now` is the run's time, in Unix seconds."""

    @property
    def per_minute(self) -> int: ...

    async def own_addresses(self, line: Line) -> list[str]: ...

    async def marker(self, line: Line, *, now: float) -> str: ...

    async def page(
        self, line: Line, *, after: float, before: float | None, cursor: str | None, now: float
    ) -> MailPage: ...

    async def changes(
        self, line: Line, marker: str, *, cursor: str | None
    ) -> MailChanges | None: ...

    async def message(self, line: Line, provider_id: str) -> MailHeaders | None: ...


class Calendar(Protocol):
    async def events(self, line: Line, *, start: datetime, end: datetime) -> EventListing: ...

    async def event(self, line: Line, calendar_id: str, event_id: str) -> CalendarEvent: ...

    async def busy(
        self, line: Line, guests: list[str], *, start: datetime, end: datetime
    ) -> BusyTimes: ...

    async def create(
        self,
        line: Line,
        calendar_id: str,
        fields: EventFields,
        *,
        notify: bool,
        stamp: str | None = None,
    ) -> str:
        """Making it again with the same `stamp` makes no second event."""
        ...

    async def find_created(self, line: Line, calendar_id: str, stamp: str) -> str | None:
        """None when there is none. Raises ProviderError when the provider can't say."""
        ...

    async def update(
        self, line: Line, calendar_id: str, event_id: str, fields: EventFields, *, notify: bool
    ) -> str: ...

    async def cancel(
        self, line: Line, calendar_id: str, event_id: str, *, notify: bool, attendees: list[str]
    ) -> str: ...

    async def respond(self, line: Line, calendar_id: str, event_id: str, response: str) -> str: ...


class CalendarReading(Protocol):
    """Each occurrence of a repeating event is its own meeting. Times are Unix seconds."""

    async def marker(self, line: Line, *, since: float, until: float) -> str: ...

    async def meetings(
        self, line: Line, *, since: float, before: float
    ) -> list[CalendarMeeting]: ...

    async def changes(
        self, line: Line, marker: str, *, cursor: str | None, ahead_to: float
    ) -> CalendarChanges | None:
        """None when the provider no longer honours the marker, or it follows meetings only up
        to before `ahead_to`."""
        ...


class CrmReading(Protocol):
    """Objects are read in order: people's companies before them, people before the deals they
    are on, all before the activity on them. A page is newest first for a first read, oldest first
    for what changed since. `rep` is the user's own user there (`CrmAccount.user`). Times are Unix
    seconds."""

    @property
    def objects(self) -> tuple[CrmObject, ...]: ...

    async def page(
        self,
        line: Line,
        object: CrmObject,
        *,
        rep: str,
        since: float,
        until: float | None,
        newest_first: bool,
        cursor: str | None,
        on: ReadIn,
    ) -> CrmPage: ...

    async def records(
        self, line: Line, kind: CrmKind, ids: list[str], *, rep: str
    ) -> list[CrmRecord]: ...

    async def search(
        self, line: Line, words: str, *, rep: str, limit: int
    ) -> list[tuple[CrmObject, CrmPerson]]:
        """Whoever owns them, at most `limit` of each object's."""
        ...


class CrmChanging(Protocol):
    """Only ever for a change the user approved; `rep` is the user's own user there. Raises
    ProviderError, with the CRM's own words when it refuses a change."""

    async def find_by_email(self, line: Line, email: str) -> list[tuple[str, str]]: ...

    async def create_person(
        self, line: Line, fields: Mapping[str, str], *, rep: str
    ) -> tuple[str, str]: ...

    async def read(self, line: Line, word: str, crm_id: str, *, rep: str) -> CrmEditable: ...

    async def write(
        self, line: Line, record: CrmEditable, values: Mapping[CrmField, str]
    ) -> None: ...

    async def add_note(self, line: Line, record: CrmEditable, words: str, *, rep: str) -> str: ...


class Files(Protocol):
    async def search(
        self, line: Line, *, words: str | None, name: str | None, kind: str | None, limit: int
    ) -> list[FileItem]: ...

    async def item(self, line: Line, file_id: str) -> FileItem: ...

    async def readable(self, line: Line, file_id: str) -> FileItem: ...

    async def download(self, line: Line, file_id: str) -> bytes: ...

    async def native_text(self, line: Line, found: FileItem, *, sheet: str | None) -> str | None:
        """The words of a file only its provider's apps open (`sheet`: one sheet); else None."""
        ...

    async def sheet_titles(self, line: Line, found: FileItem) -> list[str]:
        """Every sheet title in a native spreadsheet workbook, in order; empty for other files."""
        ...

    async def native_pdf(self, line: Line, found: FileItem) -> bytes | None:
        """None for any file but one only the provider's own apps open."""
        ...

    async def only_the_rep_sees(self, line: Line, file_id: str) -> bool:
        """Whether only the user can see the file, as the provider says now; False if unknown."""
        ...

    async def save(self, line: Line, name: str, mime_type: str, content: bytes) -> str: ...


# Office files become Drive files (docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md)
type OfficeKind = Office
ATLAS_FOLDER = "Atlas"
type Sheets = Sequence[tuple[str, Sequence[Sequence[str]]]]


@dataclass(frozen=True)
class OfficeFile:
    name: str
    office: OfficeKind
    mime_type: str
    content: bytes
    native: bool = False


class ChangedSince(Exception): ...


class Replacing(Protocol):
    async def replace(self, line: Line, file_id: str, file: OfficeFile, version: str) -> FileItem:
        """Keeps the file's id, link, name and place. Raises ChangedSince once the file is no
        longer at `version`."""
        ...


class DriveFiles(Protocol):
    """Each call raises ProviderError."""

    def kind(self, office: OfficeKind) -> DriveFileKind: ...

    def most_bytes(self, office: OfficeKind) -> int: ...

    async def atlas_folder(self, line: Line, recorded: str | None) -> str:
        """`recorded` while that folder is still in the drive and out of the trash, wherever the
        user moved it; else a new folder named Atlas at the top of the drive."""
        ...

    async def private(self, line: Line, folder: str) -> bool:
        """True only for a folder shared with nobody, the user's, and not in a shared drive."""
        ...

    async def place(self, line: Line, folder: str | None, file: OfficeFile) -> FileItem:
        """`folder` None places it at the top of the drive."""
        ...

    @property
    def replacing(self) -> Replacing | None:
        """None where the drive has no replace it refuses once the file changed
        (docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md)."""
        ...

    async def converted(self, line: Line, file_id: str, office: OfficeKind) -> Outline | None:
        """None where files are kept as they are, so nothing was lost."""
        ...

    async def live(self, line: Line, file_id: str) -> bool:
        """True while the file is in the drive, out of the trash or recycle bin, wherever the
        user moved it."""
        ...

    async def current(self, line: Line, file_id: str, office: OfficeKind) -> bytes:
        """With the user's edits: a Google file exported as one."""
        ...

    async def original(self, line: Line, file_id: str) -> bytes: ...

    async def pages(self, line: Line, file_id: str) -> bytes: ...

    async def sheets(self, line: Line, file_id: str, name: str) -> Sheets:
        """Raises ValueError for a workbook that can't be read."""
        ...


class Contacts(Protocol):
    async def search(self, line: Line, query: str, *, limit: int) -> PeopleFound: ...


class Slack(Protocol):
    async def search(self, line: Line, query: str, *, count: int) -> SearchPage: ...

    async def person(self, line: Line, member_id: str) -> SlackPerson: ...

    async def person_by_email(self, line: Line, email: str) -> SlackPerson: ...

    async def people(self, line: Line, *, cursor: str) -> tuple[list[SlackPerson], str]: ...

    async def channels(
        self, line: Line, *, cursor: str, archived: bool = False
    ) -> tuple[list[SlackChannel], str]: ...

    async def channel(self, line: Line, channel_id: str) -> SlackChannel: ...

    async def direct_messages(
        self, line: Line, *, cursor: str, group: bool
    ) -> tuple[list[SlackChannel], str]: ...

    async def members(self, line: Line, channel_id: str) -> list[str]: ...

    async def history(
        self,
        line: Line,
        channel_id: str,
        *,
        cursor: str,
        after: datetime | None,
        before: datetime | None,
    ) -> MessagePage: ...

    async def replies(
        self,
        line: Line,
        channel_id: str,
        thread_ts: str,
        *,
        cursor: str,
        after: datetime | None,
        before: datetime | None,
    ) -> MessagePage: ...

    async def thread_start(
        self, line: Line, channel_id: str, thread_ts: str
    ) -> SlackMessage | None: ...

    async def open_conversation(self, line: Line, member_ids: list[str]) -> str: ...

    async def post(
        self, line: Line, channel_id: str, text: str, *, thread_ts: str | None
    ) -> str: ...

    async def posted_link(self, line: Line, channel_id: str, ts: str) -> str: ...

    async def update(self, line: Line, channel_id: str, ts: str, text: str) -> None: ...

    async def delete(self, line: Line, channel_id: str, ts: str) -> None: ...

    async def react(
        self, line: Line, channel_id: str, ts: str, emoji: str, *, remove: bool
    ) -> None: ...

    async def set_status(self, line: Line, text: str, emoji: str, *, expiration: int) -> None: ...

    async def file(self, line: Line, file_id: str) -> SlackFile: ...

    async def file_content(self, line: Line, file: SlackFile) -> bytes: ...

    async def upload_address(self, line: Line, filename: str, length: int) -> Upload: ...

    async def upload(self, line: Line, upload: Upload, content: bytes) -> None: ...

    async def share_uploads(
        self,
        line: Line,
        channel_id: str,
        files: list[tuple[str, str]],
        text: str,
        *,
        thread_ts: str | None,
    ) -> list[SharedFile]: ...

    async def shared_ts(self, line: Line, file_id: str, channel_id: str) -> str | None: ...


class Apollo(Protocol):
    async def call(self, line: Line, tool: ApolloTool, arguments: dict[str, Any]) -> dict[str, Any]:
        """A tool off Atlas's allow-list is refused before any request
        (`atlas.integrations.apollo.TOOLS`)."""
        ...


class AppActions(Protocol):
    async def actions(self, line: Line) -> list[AppAction]:
        """Raises ProviderError, or httpx errors when the app doesn't answer."""
        ...

    async def run(self, line: Line, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Whether Atlas may run it is the caller's to decide. Raises ProviderError, or httpx
        errors when the app doesn't answer."""
        ...

    async def waits_on_card(self, line: Line, action: str, arguments: dict[str, Any]) -> bool:
        """Whether the change waits on the user's exact click whatever their request covers;
        asked before its card is made. Raises ProviderError for a call never sent."""
        ...


class Instantly(Protocol):
    async def request(
        self,
        line: Line,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """`path` is under Instantly's API v2 ("/campaigns"); sent once Instantly's limits let
        it go. Raises ProviderError, or httpx errors when Instantly doesn't answer."""
        ...


class Clay(Protocol):
    async def request(
        self,
        line: Line,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """`path` is under Clay's public API v0 ("/credits/balance"). Raises ProviderError
        (`needs_reconnect` only for a 401, or a 403 on `/me`), or httpx errors when Clay doesn't
        answer."""
        ...


class Figma(Protocol):
    async def export(
        self, line: Line, file: str, node: str, format: str, image_ref: str | None, most_bytes: int
    ) -> tuple[bytes, str, dict[str, Any]]: ...
    async def context(
        self, line: Line, file: str, kind: str, cursor: str | None
    ) -> dict[str, Any]: ...
    async def comment(self, line: Line, file: str, body: dict[str, Any]) -> dict[str, Any]: ...
    async def read(self, line: Line, file: str, node: str | None, depth: int) -> dict[str, Any]: ...


class Linear(Protocol):
    async def reference(self, line: Line, kind: str, identifier: str) -> dict[str, Any]: ...
    async def validate(
        self, line: Line, operation: str, identifier: str, fields: dict[str, Any]
    ) -> None: ...
    async def change(
        self, line: Line, operation: str, identifier: str, fields: dict[str, Any]
    ) -> dict[str, Any]: ...
    async def find(
        self,
        line: Line,
        kind: str,
        query_text: str,
        filters: dict[str, str],
        limit: int,
        cursor: str | None,
    ) -> dict[str, Any]: ...
    async def context(
        self, line: Line, kind: str, identifier: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...
    async def issue(self, line: Line, identifier: str) -> dict[str, Any]: ...


class Finance(Protocol):
    """`change` runs only a change the user approved; `once` is its card's id, given to a
    provider that takes one (Stripe's Idempotency-Key) so a request sent again is done once. An
    action off the catalogue, or of the other kind, is refused as `not_allowed` before any
    request. Raises ProviderError, or httpx errors when the provider doesn't answer."""

    @property
    def catalogue(self) -> Catalogue: ...

    async def read(self, line: Line, action: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    async def change(
        self, line: Line, action: str, arguments: dict[str, Any], *, once: str | None = None
    ) -> dict[str, Any]: ...

    async def current(
        self, line: Line, action: str, arguments: dict[str, Any]
    ) -> dict[str, Any]: ...


class Notion(Protocol):
    async def search(
        self, line: Line, query: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...
    async def read(self, line: Line, page: str) -> dict[str, Any]: ...
    async def title(self, line: Line, page: str) -> str: ...
    async def blocks(self, line: Line, block: str, cursor: str | None) -> dict[str, Any]: ...
    async def query(self, line: Line, source: str, body: dict[str, Any]) -> dict[str, Any]: ...
    async def create(
        self, line: Line, parent: str, title: str, markdown: str
    ) -> dict[str, Any]: ...
    async def edit(self, line: Line, page: str, old: str, new: str) -> dict[str, Any]: ...
    async def append(self, line: Line, page: str, markdown: str) -> dict[str, Any]: ...


class QuotaLine(Line, Protocol):
    async def quota_call(
        self, bucket: str, request: Callable[[], Awaitable[dict[str, Any]]]
    ) -> dict[str, Any]: ...


class YouTube(Protocol):
    async def comments(
        self, line: QuotaLine, video: str, parent: str | None, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...

    async def playlist(
        self, line: QuotaLine, value: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...

    async def detail(self, line: QuotaLine, kind: str, value: str) -> dict[str, Any]: ...

    async def search(
        self, line: QuotaLine, query: str, kind: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...


class Reddit(Protocol):
    async def read(self, line: ResearchLine, post: str, limit: int) -> dict[str, Any]: ...
    async def search(
        self, line: ResearchLine, query: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...
    async def subreddit(
        self, line: ResearchLine, name: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...


class PublicX(Protocol):
    async def search(
        self,
        line: ResearchLine,
        query: str,
        limit: int,
        cursor: str | None,
        archive: bool,
        start: datetime | None,
        end: datetime | None,
    ) -> dict[str, Any]:
        """`start` inclusive, `end` exclusive."""
        ...

    async def read(self, line: ResearchLine, kind: str, value: str) -> dict[str, Any]: ...
    async def timeline(
        self, line: ResearchLine, value: str, limit: int, cursor: str | None
    ) -> dict[str, Any]: ...


class ScrapeCreators(Protocol):
    async def youtube_transcript(
        self, line: ResearchLine, identifier: str, language: str | None
    ) -> dict[str, Any]: ...

    async def linkedin_posts(self, line: ResearchLine, slug: str, page: int) -> dict[str, Any]:
        """Each page whole: a provider page's cursor moves past all of it."""
        ...

    async def linkedin_company(self, line: ResearchLine, slug: str) -> dict[str, Any]: ...

    async def linkedin_profile(
        self, line: ResearchLine, slug: str, limit: int
    ) -> dict[str, Any]: ...

    async def comments(
        self,
        line: ResearchLine,
        handle: str,
        identifier: str,
        parent: str | None,
        cursor: str | None,
    ) -> dict[str, Any]: ...

    async def transcript(
        self, line: ResearchLine, handle: str, identifier: str, language: str
    ) -> dict[str, Any]: ...

    async def read(self, line: ResearchLine, handle: str, identifier: str) -> dict[str, Any]: ...

    async def search(
        self,
        line: ResearchLine,
        query: str,
        date_posted: str,
        sort_by: str,
        cursor: str | None,
    ) -> dict[str, Any]: ...

    async def videos(
        self, line: ResearchLine, handle: str, cursor: str | None
    ) -> dict[str, Any]: ...

    async def profile(self, line: ResearchLine, handle: str) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Clients:
    products: dict[str, str]
    mail: Mail | None = None
    mail_reading: MailReading | None = None
    calendar: Calendar | None = None
    calendar_reading: CalendarReading | None = None
    files: Files | None = None
    drive_files: DriveFiles | None = None
    contacts: Contacts | None = None
    slack: Slack | None = None
    apollo: Apollo | None = None
    instantly: Instantly | None = None
    clay: Clay | None = None
    scrapecreators: ScrapeCreators | None = None
    youtube: YouTube | None = None
    public_x: PublicX | None = None
    reddit: Reddit | None = None
    apps: AppActions | None = None
    notion: Notion | None = None
    linear: Linear | None = None
    figma: Figma | None = None
    finance: Finance | None = None
    crm_reading: CrmReading | None = None
    crm_changing: CrmChanging | None = None


def crm_address(line: Line, crm: str) -> str:
    """Raises ProviderError (`needs_reconnect`) when the connection doesn't say."""
    account = line.crm
    if account is None or not account.address:
        raise ProviderError(
            "needs_reconnect", f"Atlas doesn't know where {line.account}'s {crm} is."
        )
    return account.address


def needed[C](client: C | None, line: Line) -> C:
    """Raises ProviderError when the connection's provider doesn't do that work."""
    if client is None:
        raise ProviderError("not_allowed", f"Atlas can't do that in {line.account}.")
    return client
