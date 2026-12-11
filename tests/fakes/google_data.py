"""What the fake Google holds, and how each reads as Google's JSON: mail and the emails the engine
sent, Drive files, and people (calendars are in `tests.fakes.google_calendar`). `FakeGoogle`
serves them; tests build them."""

import base64
import email
import email.policy
import re
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any

from tests.fakes import raw_mail
from tests.fakes.google_comments import DriveComment

type Json = dict[str, Any]


@dataclass(frozen=True)
class Mail:
    """One email in a fake mailbox, in thread `thread_id`. `html` stands in for a text part."""

    thread_id: str
    sender: str
    subject: str
    text: str = ""
    html: str = ""
    to: str = "Rowan <rowan@example.com>"
    cc: str = ""
    bcc: str = ""
    date: str = "Thu, 09 Oct 2026 09:30:00 -0700"
    # Milliseconds since the epoch, as Gmail's internalDate; what sorts mail across accounts.
    received: int = 0
    unread: bool = False
    attachments: list[tuple[str, int]] = field(default_factory=list[tuple[str, int]])
    # What an attachment holds, by name; one not here downloads as empty.
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])
    # Its Message-ID header; made from Gmail's id for it when empty.
    rfc_id: str = ""
    # More headers it carries, such as List-Unsubscribe.
    headers: dict[str, str] = field(default_factory=dict[str, str])
    # More of Gmail's labels on it, such as SENT or DRAFT.
    labels: tuple[str, ...] = ()
    # The whole email as sent (RFC 822); when given, Gmail serves its own headers and MIME tree,
    # and the fields above only find it (search, snippets).
    raw: bytes = b""

    @classmethod
    def from_raw(
        cls,
        thread_id: str,
        raw: bytes,
        *,
        received: int = 0,
        unread: bool = False,
        labels: tuple[str, ...] = (),
    ) -> "Mail":
        """The raw email in thread `thread_id`, its files downloadable by Gmail's ids for them."""
        read = raw_mail.read(raw)
        return cls(
            thread_id,
            read.sender,
            read.subject,
            text=read.plain,
            to=read.to,
            cc=read.cc,
            date=read.date,
            received=received,
            unread=unread,
            files={file.key: file.data for file in read.files},
            rfc_id=read.rfc_id,
            labels=labels,
            raw=raw,
        )


@dataclass(frozen=True)
class Sent:
    """An email the engine sent or saved as a draft: the message as parsed, and its thread."""

    message: EmailMessage
    thread_id: str | None

    def body(self) -> str:
        """The plain text as a reader sees it (line ends as \n)."""
        part = self.message.get_body(preferencelist=("plain",))
        return part.get_content().replace("\r\n", "\n") if part is not None else ""


@dataclass
class Draft:
    id: str
    message_id: str
    sent: Sent
    label_ids: list[str]


class Mailbox:
    """One account's Gmail: its threads, newest added last, what Atlas sent from it, the other
    addresses it sends as (its own is always one), its latest history id and its history: each
    message added moves the id on by one, as `history.list` reports it."""

    def __init__(self) -> None:
        self.mail: list[Mail] = []
        self.sent: list[Sent] = []
        self.drafts: list[Draft] = []
        self.label_names_by_id: dict[str, str] = {}
        self.send_as: list[str] = []
        self.send_as_display_names: dict[str, str] = {}
        self.send_as_statuses: dict[str, str] = {}
        # The signature Gmail adds to mail from each address (HTML), when it has one.
        self.signatures: dict[str, str] = {}
        self.history_id = "4410923"
        # Each message added, by the history id it was added at, oldest first.
        self.history: list[tuple[int, str]] = []
        # A history read since an id older than this is refused, as Gmail refuses one older than
        # the week or so it keeps.
        self.history_kept_since = 0
        # Messages deleted since they were added: gone, though the history still names them.
        self.deleted: set[str] = set()
        # Set (ms since the epoch), search lists nothing received after it: it hasn't caught up.
        self.searched_until: int | None = None

    @property
    def draft_ids(self) -> list[str]:
        return [draft.id for draft in self.drafts]

    def add(self, *mail: Mail) -> None:
        for each in mail:
            self.mail.append(each)
            self.history_id = str(int(self.history_id) + 1)
            message_id = f"{each.thread_id}-{len(self.thread(each.thread_id))}"
            self.history.append((int(self.history_id), message_id))

    def forget_history(self) -> None:
        """Gmail no longer keeps the history up to now: reading changes since any id it gave
        before is refused."""
        self.history_kept_since = int(self.history_id)

    def delete(self, message_id: str) -> None:
        """The user deleted the message for good: reading it is refused (404)."""
        self.deleted.add(message_id)

    def message(self, message_id: str) -> Mail | None:
        """The message Gmail knows by `message_id` (`<thread>-<n>`), if there is one."""
        if message_id in self.deleted:
            return None
        thread_id, _, number = message_id.rpartition("-")
        mail = self.thread(thread_id)
        index = int(number) - 1 if number.isdigit() else -1
        return mail[index] if 0 <= index < len(mail) else None

    def thread_ids(self) -> list[str]:
        """Threads with their newest mail first, as Gmail lists them."""
        newest_first = [mail.thread_id for mail in reversed(self.mail)]
        return list(dict.fromkeys(newest_first))

    def thread(self, thread_id: str) -> list[Mail]:
        return [mail for mail in self.mail if mail.thread_id == thread_id]

    def messages(self) -> list[tuple[str, Mail]]:
        """Every message with Gmail's id for it, newest first, as Gmail lists them."""
        numbered = [
            (f"{thread_id}-{index}", mail)
            for thread_id in dict.fromkeys(mail.thread_id for mail in self.mail)
            for index, mail in enumerate(self.thread(thread_id), 1)
        ]
        return sorted(numbered, key=lambda item: -item[1].received)


GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_SHEET = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDES = "application/vnd.google-apps.presentation"
FOLDER = "application/vnd.google-apps.folder"


@dataclass
class DriveFile:
    file_id: str
    name: str
    mime_type: str
    text: str = ""
    sheets: dict[str, list[list[str]]] = field(default_factory=dict[str, list[list[str]]])
    content: bytes = b""
    modified: str = "2026-10-08T12:00:00.000Z"
    owner: str = ""
    # Who changed it last (Drive's lastModifyingUser); its owner when nobody else has.
    modified_by: str = ""
    # Shared with anyone besides its owner.
    shared: bool = False
    exports: dict[str, bytes | None] = field(default_factory=dict[str, bytes | None])
    # The folders it is in; none for the top of the Drive.
    parents: list[str] = field(default_factory=list[str])
    trashed: bool = False
    # Its webViewLink, when it isn't Drive's file viewer (a Sheet Atlas placed opens in Sheets).
    link: str = ""
    # A Sheet's charts (all on its first sheet), and a Slides file's slides.
    charts: int = 0
    slides: int = 0
    # The type of the Office file it was converted from, when Drive converted one.
    converted_from: str = ""
    # A Doc's or Slides file's revision, "rev-1" first; each edit, Atlas's or the user's, makes the
    # next (`tests.fakes.google_edits`).
    revision: int = 1
    # Whether Drive shows it to an app that holds only `drive.file`: Atlas made it, or the user
    # opened it with Atlas. False for one of the user's own files, which Drive shows only to a
    # grant of all of Drive (`drive.readonly`, `drive`); Docs, Sheets and Slides still read it.
    given_to_atlas: bool = True
    # Its comments, which Drive lists apart from the file (`tests.fakes.google_comments`).
    comments: list[DriveComment] = field(default_factory=list[DriveComment])
    # The statuses Drive answers the file's next comments lists with, one each, before it lists
    # them again (503: Drive down for a moment).
    comments_failing: list[int] = field(default_factory=list[int])


class DriveBox:
    def __init__(self) -> None:
        self.files: list[DriveFile] = []
        self.queries: list[str] = []
        # Each search's orderBy, "" when it asked for none.
        self.orders: list[str] = []

    def add(self, *files: DriveFile) -> None:
        self.files.extend(files)

    def find(self, file_id: str, scopes: tuple[str, ...] | None = None) -> DriveFile | None:
        """The file, as Docs, Sheets and Slides see it; as Drive shows it to `scopes` when given."""
        found = next((f for f in self.files if f.file_id == file_id), None)
        return found if found is None or scopes is None or _shown(found, scopes) else None

    def matching(self, query: str, scopes: tuple[str, ...]) -> list[DriveFile]:
        """The files a search `q` finds, by its `name contains` and `trashed = false` alone: "The
        contains operator only performs prefix matching for a name term"
        (https://developers.google.com/workspace/drive/api/guides/ref-search-terms), so the
        words match from the start of a word of the name, never inside one."""
        kept = [
            f
            for f in self.files
            if not (f.trashed and "trashed = false" in query) and _shown(f, scopes)
        ]
        named = re.search(r"name contains '((?:[^'\\]|\\.)*)'", query)
        if named is None:
            return kept
        words = re.sub(r"\\(.)", r"\1", named.group(1)).lower()
        return [f for f in kept if re.search(rf"(?<![a-z0-9]){re.escape(words)}", f.name.lower())]


def _shown(found: DriveFile, scopes: tuple[str, ...]) -> bool:
    every = {f"{_AUTH}drive.readonly", f"{_AUTH}drive"}
    return found.given_to_atlas or bool(every & set(scopes))


_AUTH = "https://www.googleapis.com/auth/"


@dataclass(frozen=True)
class Person:
    name: str
    emails: list[str] = field(default_factory=list[str])
    phones: list[str] = field(default_factory=list[str])
    organization: str = ""
    title: str = ""
    # contacts, other (people the account emailed) or directory.
    source: str = "contacts"


def file_json(found: DriveFile, account: str) -> Json:
    """A file as Drive gives it: with its size in bytes, as a string, unless it is a Doc, Sheet or
    Slides."""
    size = (
        {}
        if found.mime_type.startswith("application/vnd.google-apps.")
        else {"size": str(len(found.content))}
    )
    return {
        **size,
        "id": found.file_id,
        "name": found.name,
        "mimeType": found.mime_type,
        "modifiedTime": found.modified,
        # Drive's version rises with every change to the file; the fake's with each edit.
        "version": str(found.revision),
        "owners": [{"emailAddress": found.owner or account}],
        "lastModifyingUser": {"emailAddress": found.modified_by or found.owner or account},
        "ownedByMe": found.owner in ("", account),
        "shared": found.shared,
        "parents": found.parents,
        "trashed": found.trashed,
        "webViewLink": found.link or f"https://drive.google.com/file/d/{found.file_id}/view",
    }


def person_json(person: Person) -> Json:
    organizations = (
        [{"name": person.organization, "title": person.title}]
        if person.organization or person.title
        else []
    )
    return {
        "names": [{"displayName": person.name}],
        "emailAddresses": [{"value": email} for email in person.emails],
        "phoneNumbers": [{"value": phone} for phone in person.phones],
        "organizations": organizations,
    }


def encoded_bytes(content: bytes) -> str:
    return base64.urlsafe_b64encode(content).decode()


def parsed_sent(body: Json) -> Sent:
    raw = base64.urlsafe_b64decode(str(body["raw"]) + "=" * (-len(str(body["raw"])) % 4))
    message = email.message_from_bytes(raw, policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    return Sent(message, body.get("threadId"))


def rfc_id_of(mail: Mail, message_id: str) -> str:
    """The message's Message-ID header, as Gmail serves it."""
    if mail.raw:
        return raw_mail.read(mail.raw).rfc_id
    return mail.rfc_id or f"<{message_id}@mail.example>"


def message_json(mail: Mail, message_id: str, *, full: bool, only: list[str] | None = None) -> Json:
    """The message as Gmail gives it; with `only`, just those headers, as a metadata read that
    names its headers gets."""
    if mail.raw:
        return _raw_message_json(mail, message_id, full=full, only=only)
    headers = [
        *_checked(mail),
        {"name": "From", "value": mail.sender},
        {"name": "To", "value": mail.to},
        {"name": "Subject", "value": mail.subject},
        {"name": "Date", "value": mail.date},
        {"name": "Message-ID", "value": rfc_id_of(mail, message_id)},
    ]
    if mail.cc:
        headers.append({"name": "Cc", "value": mail.cc})
    if mail.bcc:
        headers.append({"name": "Bcc", "value": mail.bcc})
    headers += [{"name": name, "value": value} for name, value in mail.headers.items()]
    if only is not None:
        wanted = {name.lower() for name in only}
        headers = [header for header in headers if header["name"].lower() in wanted]
    parts: list[Json] = []
    if full:
        if mail.text:
            parts.append({"mimeType": "text/plain", "body": {"data": encoded(mail.text)}})
        if mail.html:
            parts.append({"mimeType": "text/html", "body": {"data": encoded(mail.html)}})
        parts += [
            {
                "mimeType": "application/pdf",
                "filename": name,
                "body": {"attachmentId": f"att-{name}", "size": size},
            }
            for name, size in mail.attachments
        ]
    return {
        "id": message_id,
        "threadId": mail.thread_id,
        "labelIds": label_ids(mail),
        "snippet": mail.text[:100],
        "internalDate": str(mail.received),
        "payload": {"mimeType": "multipart/mixed", "headers": headers, "parts": parts},
    }


def _raw_message_json(mail: Mail, message_id: str, *, full: bool, only: list[str] | None) -> Json:
    payload = raw_mail.gmail_payload(mail.raw)
    if only is not None:
        wanted = {name.lower() for name in only}
        payload["headers"] = [h for h in payload["headers"] if h["name"].lower() in wanted]
    if not full:
        payload = {"mimeType": payload["mimeType"], "headers": payload["headers"]}
    return {
        "id": message_id,
        "threadId": mail.thread_id,
        "labelIds": label_ids(mail),
        "snippet": " ".join(mail.text.split())[:100],
        "internalDate": str(mail.received),
        "sizeEstimate": len(mail.raw),
        "payload": payload,
    }


def _checked(mail: Mail) -> list[Json]:
    """Gmail's own sender checks, at the top as Gmail stamps every message it received: passing
    for the From address's domain unless the mail carries its own Authentication-Results. Mail
    the user sent (SENT) never passed through Gmail's receiving, so carries none."""
    if "SENT" in mail.labels or any(n.lower() == "authentication-results" for n in mail.headers):
        return []
    domain = mail.sender.rstrip(">").rpartition("@")[2]
    return [
        {
            "name": "Authentication-Results",
            "value": f"mx.google.com; dkim=pass header.i=@{domain}; "
            f"spf=pass smtp.mailfrom=@{domain}; dmarc=pass header.from={domain}",
        }
    ]


def label_ids(mail: Mail) -> list[str]:
    return ["INBOX", *(["UNREAD"] if mail.unread else []), *mail.labels]


def encoded(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode()


def send_as_json(address: str, mailbox: Mailbox) -> Json:
    addresses = [address, *mailbox.send_as]
    entries = [
        {
            "sendAsEmail": a,
            "isPrimary": a == address,
            "verificationStatus": mailbox.send_as_statuses.get(a, "accepted"),
            **(
                {"displayName": mailbox.send_as_display_names[a]}
                if a in mailbox.send_as_display_names
                else {}
            ),
            **({"signature": mailbox.signatures[a]} if a in mailbox.signatures else {}),
        }
        for a in addresses
    ]
    return {"sendAs": entries}


def history_record(mailbox: Mailbox, history_id: int, message_id: str) -> Json:
    """One message added, as Gmail's history names it (a deleted one too, with the labels it
    came with)."""
    mail = mailbox.message(message_id)
    thread_id = mail.thread_id if mail else message_id.rpartition("-")[0]
    labels = label_ids(mail) if mail else ["INBOX"]
    message = {"id": message_id, "threadId": thread_id}
    return {
        "id": str(history_id),
        "messages": [message],
        "messagesAdded": [{"message": {**message, "labelIds": labels}}],
    }
