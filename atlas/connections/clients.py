"""Provider clients for mail, calendar, files (and Drive files in the rep's Atlas folder), people,
Slack, Notion and CRM reads and changes, and Apollo's, Instantly's and Clay's own (Apollo: a tool
on Atlas's allow-list; Instantly and Clay: a request to its API), an app of the apps table's (its
actions, and running one), and a finance provider's (an action of its catalogue). Each connection
chooses its provider's set once, so individual operations never branch on provider identity. A set
has no client for work that provider does not offer.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

import httpx

from atlas.crm_account import CrmAccount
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
from atlas.integrations.limits import Limit
from atlas.integrations.mail_types import (
    Attachment,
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


class Line(Protocol):
    """What a provider's clients use of a connection (its `Reach`): the account, the CRM account
        a CRM's connection is in (where its API is reached, when that differs by account), the
        answers the rep gave when connecting it (an app at the rep's own address: where it is), the
        provider's HTTP client, the time, a call made with a fresh token, a wait that keeps the next
        request of a kind within the provider's published limits, the headers that carry the token,
    and a cap on its requests in flight
        at once."""

    @property
    def account(self) -> str: ...

    @property
    def crm(self) -> CrmAccount | None: ...

    @property
    def settings(self) -> Mapping[str, str]: ...

    @property
    def http(self) -> httpx.AsyncClient: ...

    def now(self) -> float:
        """The run's time, in Unix seconds."""
        ...

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T: ...

    def presents(self, token: str) -> dict[str, str]:
        """The headers carrying `token`, the one `call` gave, on a request to the provider: a
        sign-in's as a Bearer, a key the user pasted as its connector presents one (Linear's
        alone, Figma's in its own header)."""
        ...

    async def keep_within(
        self, limits: tuple[Limit, ...], kind: str, *, units: int = 1
    ) -> None: ...

    def at_once(self, most: int) -> asyncio.Semaphore:
        """A hold on one of `most` places for the connection's requests in flight at once, shared
        by every run in this process (Xero allows five an organisation)."""
        ...


class ResearchLine(Line, Protocol):
    async def research_call(
        self,
        operation: str,
        request: Callable[[], Awaitable[dict[str, Any]]],
        *,
        minimum_units: int = 1,
    ) -> dict[str, Any]: ...


class Mail(Protocol):
    sent_lags_by: timedelta  # How long a send it took may still be missing from `find_sent`.

    async def search(
        self, line: Line, fields: SearchFields, *, limit: int
    ) -> list[ThreadSummary]: ...

    async def read_thread(self, line: Line, thread_id: str) -> MailThread: ...

    async def reply_to(self, line: Line, thread_id: str) -> ReplyTo: ...

    async def send(self, line: Line, email: Outgoing) -> str: ...

    async def find_sent(self, line: Line, stamp: str, *, since: float, until: float) -> str | None:
        """The id `send` gave the email carrying `stamp` (its card's id), sent from `since` to
        `until` (Unix seconds); None when it isn't in the account's sent mail. Raises
        ProviderError when the provider can't say."""
        ...

    async def link(self, line: Line, message_id: str) -> str | None:
        """Where a message `send` sent opens in the provider's own mail app, its thread around
        it; None when the provider gives no way to."""
        ...

    async def save_draft(
        self, line: Line, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail: ...

    async def attachment_info(
        self, line: Line, message_id: str, attachment_id: str
    ) -> Attachment: ...

    async def attachment(self, line: Line, message_id: str, attachment_id: str) -> bytes: ...

    async def signature(self, line: Line) -> str:
        """The rep's signature for the account (HTML), as their mail service keeps it; "" when
        they have none or the service doesn't say."""
        ...


class MailReading(Protocol):
    """Reading a mailbox into the Rolodex: the rep's own addresses there, the marker changes
    are read since, every message's headers a page at a time, newest first, those received since
    a marker, and one message's. `now` is the run's time, in Unix seconds."""

    @property
    def per_minute(self) -> int:
        """How many messages Atlas reads a minute, within the provider's quota."""
        ...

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
        """The new event's id. With `stamp` (its card's id) the event carries it, and making it
        again with the same stamp makes no second event."""
        ...

    async def find_created(self, line: Line, calendar_id: str, stamp: str) -> str | None:
        """The id of the event `create` made with `stamp`; None when there is none. Raises
        ProviderError when the provider can't say."""
        ...

    async def update(
        self, line: Line, calendar_id: str, event_id: str, fields: EventFields, *, notify: bool
    ) -> str: ...

    async def cancel(
        self, line: Line, calendar_id: str, event_id: str, *, notify: bool, attendees: list[str]
    ) -> str: ...

    async def respond(self, line: Line, calendar_id: str, event_id: str, response: str) -> str: ...


class CalendarReading(Protocol):
    """Reading a calendar into the Rolodex: a marker its changes are read since, which follows
    the meetings in a window; every meeting in a window, each occurrence of a repeating event on
    its own; and those changed since a marker. Times are Unix seconds."""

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
    """Reading a CRM into the Rolodex: what it reads, in the order it is read (each object its
    own read position, `crm:<name>`: people's companies before them, people before the deals
    they are on, all of them before the activity on them); a page of an object's records last
    changed from `since` to `until` (None: up to now), newest first for a first read and oldest
    first for what changed since; records by id (the people and companies on the rep's deals);
    and people by words, for a live lookup. The rep's own people, companies and deals are read,
    and of the activity only the rep's own meetings, calls and emails (a teammate's are left out
    anyway) and the notes on the records read in (`on`: a teammate's note on them is kept), as
    narrowly as the CRM's API lets a query ask; `rep` is the rep's own user there
    (`CrmAccount.user`), whose records are the rep's, and where the account's API is, when that
    differs by account, is the line's `crm.address` (Salesforce's My Domain, Pipedrive's company
    address; empty for HubSpot). Times are Unix seconds."""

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
        """The people the CRM's own search finds for `words` (a name, an address), whoever owns
        them, at most `limit` of each object's, each with the object it is a record of."""
        ...


class CrmChanging(Protocol):
    """Changing a person or deal in a CRM, only ever for a change the rep approved: the record as
    a change reads it now (`word` is the CRM's word for its object, "deal"; `rep` the rep's own
    user there, whose records are the rep's), its fields written in one request, and a note added
    to it, whose id the CRM gave. Raises ProviderError, with the CRM's own words when it refuses
    a change."""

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

    async def download(self, line: Line, file_id: str) -> bytes: ...

    async def native_text(self, line: Line, found: FileItem, *, sheet: str | None) -> str | None:
        """The words of a file only the provider's own apps open (`sheet`: one sheet of a
        spreadsheet); None for any other file."""
        ...

    async def native_pdf(self, line: Line, found: FileItem) -> bytes | None:
        """A file only the provider's own apps open, as PDF; None for any other file."""
        ...

    async def only_the_rep_sees(self, line: Line, file_id: str) -> bool:
        """Whether nobody but the rep can see the file, as the provider says now; False when it
        can't say."""
        ...

    async def save(self, line: Line, name: str, mime_type: str, content: bytes) -> str:
        """`content` as a new file in the rep's drive; its link."""
        ...


# The kinds of Office file that become Drive files
# (docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md).
type OfficeKind = Office
# The name of the folder Drive files are placed in, when Atlas makes it.
ATLAS_FOLDER = "Atlas"
# A spreadsheet's sheets in its order: each sheet's title and its rows of cells as they show.
type Sheets = Sequence[tuple[str, Sequence[Sequence[str]]]]


@dataclass(frozen=True)
class OfficeFile:
    """An Office file to place: its name with its ending (`report.xlsx`), its kind and type."""

    name: str
    office: OfficeKind
    mime_type: str
    content: bytes
    # Made the drive's own kind of file (a Google Sheet, Doc or Slides file) only when the user
    # asked for one; else kept the Office file it is (.scratch/files-and-documents/issues/23).
    native: bool = False


class ChangedSince(Exception):
    """The Drive file isn't what Atlas last wrote any more: someone changed it since."""


class Replacing(Protocol):
    async def replace(self, line: Line, file_id: str, file: OfficeFile, version: str) -> FileItem:
        """`file` as the new content of the Drive file `file_id`, which keeps its id, link, name
        and place, in one call the drive refuses once the file is no longer at `version`
        (`FileItem.version`). Raises ChangedSince."""
        ...


class DriveFiles(Protocol):
    """Drive files in the rep's Atlas folder, as the provider's own kind of file. Each call raises
    ProviderError."""

    def kind(self, office: OfficeKind) -> DriveFileKind:
        """What an Office file of kind `office` becomes there."""
        ...

    def most_bytes(self, office: OfficeKind) -> int:
        """The biggest Office file of kind `office` the drive takes as a Drive file, in bytes."""
        ...

    async def atlas_folder(self, line: Line, recorded: str | None) -> str:
        """The Atlas folder's id: `recorded` while that folder is still in the drive and out of
        the trash, wherever the rep moved it and whatever they named it; else a new folder named
        Atlas at the top of the drive."""
        ...

    async def private(self, line: Line, folder: str) -> bool:
        """Whether only the rep sees the folder `folder`, and so a file placed in it: shared with
        nobody, theirs, and not in a shared drive."""
        ...

    async def place(self, line: Line, folder: str | None, file: OfficeFile) -> FileItem:
        """`file` as a new Drive file in `folder`, or at the top of the drive (None)."""
        ...

    @property
    def replacing(self) -> Replacing | None:
        """The drive's own replace that it refuses once the file changed, or None where it has
        none: a new version then becomes a Drive file of its own, since checking first and saving
        after could write over an edit the user made in between
        (docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md)."""
        ...

    async def converted(self, line: Line, file_id: str, office: OfficeKind) -> Outline | None:
        """What the Drive file `file_id` holds now that the provider converted it from an Office
        file of kind `office`; None where files are kept as they are, so nothing was lost."""
        ...

    async def live(self, line: Line, file_id: str) -> bool:
        """Whether the Drive file `file_id` is still in the drive, out of the trash or recycle
        bin, wherever the rep moved it."""
        ...

    async def current(self, line: Line, file_id: str, office: OfficeKind) -> bytes:
        """The Drive file `file_id` as the Office file of kind `office` it is now, with the rep's
        edits: a Google file exported as one."""
        ...

    async def original(self, line: Line, file_id: str) -> bytes:
        """The Drive file `file_id`'s own bytes as they are now: an Office file kept as it is."""
        ...

    async def pages(self, line: Line, file_id: str) -> bytes:
        """The Drive file `file_id` as it is now, as a PDF of its pages."""
        ...

    async def sheets(self, line: Line, file_id: str, name: str) -> Sheets:
        """The sheets of the spreadsheet Drive file `file_id`, placed as `name`, as its cells show
        now. Raises ValueError for a workbook that can't be read."""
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
        """The Apollo tool Atlas calls `tool`, as the rep: what it answered. A tool off Atlas's
        allow-list is refused before any request (`atlas.integrations.apollo.TOOLS`)."""
        ...


class AppActions(Protocol):
    """An app of the apps table's own work ("apps"), the same whether Atlas reaches the app
    through its MCP server or its API: what it can do, and doing one of those."""

    async def actions(self, line: Line) -> list[AppAction]:
        """Every action the app has, as it says now. Raises ProviderError, httpx errors when the
        app doesn't answer."""
        ...

    async def run(self, line: Line, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """The app's answer to `action` with `arguments`, as the rep; whether Atlas may run it is
        the caller's to decide. Raises ProviderError, httpx errors when the app doesn't
        answer."""
        ...

    async def waits_on_card(self, line: Line, action: str, arguments: dict[str, Any]) -> bool:
        """Whether the change `action` with `arguments` waits on the user's exact click whatever
        their request covers (the app's `seen_by_others`; GitHub's own rules too), asked before
        its card is made. Raises ProviderError for a call never sent, saying nothing was."""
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
        """Instantly's answer to `method` `path` (under its API v2, such as "/campaigns") with
        the rep's key, once Instantly's limits let it go. Raises ProviderError, httpx errors
        when Instantly doesn't answer."""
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
        """Clay's answer to `method` `path` (under its public API v0, such as
        "/credits/balance") with the rep's key. Raises ProviderError (`needs_reconnect` only
        for a 401, or a 403 on `/me`), httpx errors when Clay doesn't answer."""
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
    """A finance provider's work, over Atlas's catalogue of its actions (`catalogue`, the
    allow-list): `read` runs one of its reads; `change` one of its changes, only ever one the rep
    approved on a Finance card, `once` its card's id, which a provider that takes one (Stripe's
    Idempotency-Key) is given so that a request sent again is done once; `current` re-reads what a
    change depends on (its action's `guard`, given the change's arguments it takes, or its
    `guard_arguments`) just before the change executes. Each answers
    what the provider said, its amounts as Atlas's money (`money.money`). An action off the
    catalogue, or of the other kind, is refused as `not_allowed` before any request. Raises
    ProviderError, httpx errors when the provider doesn't answer."""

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
        """One page of posts from `start` (inclusive) to `end` (exclusive)."""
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
    # Each kind of work the provider does, by the name of the product that does it there, as the
    # rep sees it on the provider's consent page and in Settings.
    products: dict[str, str]
    mail: Mail | None = None
    # Reading its mail into the Rolodex; None where Atlas doesn't read it.
    mail_reading: MailReading | None = None
    calendar: Calendar | None = None
    # Reading its calendar into the Rolodex; None where Atlas doesn't read it.
    calendar_reading: CalendarReading | None = None
    files: Files | None = None
    # Placing Drive files; None where Atlas places none.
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
    # A finance provider's catalogue of actions; None for any provider that isn't one.
    finance: Finance | None = None
    # Reading a CRM into the Rolodex; None for any provider that isn't a CRM.
    crm_reading: CrmReading | None = None
    # Changing a CRM's record the rep approved a change to; None for any that isn't a CRM.
    crm_changing: CrmChanging | None = None


def crm_address(line: Line, crm: str) -> str:
    """Where the line's CRM account's API is reached (Salesforce's or Pipedrive's address for the
    account; `crm` names the CRM). Raises ProviderError (`needs_reconnect`) when the connection
    doesn't say."""
    account = line.crm
    if account is None or not account.address:
        raise ProviderError(
            "needs_reconnect", f"Atlas doesn't know where {line.account}'s {crm} is."
        )
    return account.address


def needed[C](client: C | None, line: Line) -> C:
    """`client`, which a connection reached for its kind of work always has; one named by id or
    account whose provider doesn't do that work is refused. Raises ProviderError."""
    if client is None:
        raise ProviderError("not_allowed", f"Atlas can't do that in {line.account}.")
    return client
