"""File sources: the one way a tool names a file Atlas can reach, and the one way a card fetches it
after Approve. Every tool names a file in the file shape (`SHAPE`, one JSON schema they share):
exactly one of a message file of the asking session, or one given with the answer to its card's
question (`message_file_id`), a published file (`published_id`), a file in the task's cloud
computer folders (`path`), a Drive or OneDrive file or a file posted in Slack (`file_id`, told
apart by its shape, with the `account` or workspace it is in), or an email's attachment
(`message_id` and `attachment_id`, with its `account`).

`pin` resolves one now into the entry a card's payload keeps: where it is, its name, size and
media type, and its digest where the source has a fixed one (message, published and cloud
computer files); `total_over` says what pinned files come to when it is more than a card
carries, as far as their sizes are known. `fetch` reads a pinned entry's bytes after Approve,
checked against that digest, and `fetch_all` every file a card sends, within its most.
`bytes_now` pins and fetches at once, for private work. An entry's `source` is `message_file`
(with its session), `published`, `cloud_computer` (with its task and epoch, and its task folder
when the task has one), `file` (Drive or OneDrive), `email` or `slack`, the last three with the
connection they are in; one a card made before file sources, with no connection id, is fetched
through the card's own connection.
`ONE_FILE`, `REACHABLE` and `NAMING` are how the tools taking files describe them to the
model."""

import asyncio
import hashlib
import mimetypes
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

import httpx

from atlas.connections import files, mail, slack_files
from atlas.connections.files import FileContent
from atlas.connections.reach import (
    NotConnected,
    Reach,
    Using,
    described,
    not_allowed,
    nothing_does,
    reach_by_id,
    reach_for,
    reachable,
)
from atlas.integrations import file_text, google_drive
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_files import FileLink, slack_file
from atlas.store import message_files, published_files, task_folders, task_inputs, tasks
from atlas.store.approvals import JsonObject
from atlas.store.connections import PROVIDER_NAMES

# The keys that each name a file one way; `message_id` goes with `attachment_id`.
_WAYS = ("message_file_id", "published_id", "path", "file_id", "message_id")
# The most a published file's read gives at once.
_CHUNK = 1024 * 1024
MB = 1024 * 1024

ONE_FILE = (
    "Name each file one way: {message_file_id} a file the user sent in this chat, {published_id} a"
    " file Atlas made, {path} a file on your cloud computer (in the task folder, or ~/…), {file_id,"
    " account} a Drive or OneDrive file from SearchConnectedFiles or a Slack file's id (F…) or"
    " link, or {message_id, attachment_id, account} an email's attachment from ReadEmailThread."
)
# What a tool taking files takes, for its description: "It attaches any file Atlas can reach (…)."
REACHABLE = (
    "any file Atlas can reach (one the user sent in this chat, one Atlas made, or one on the cloud"
    " computer, in Drive or OneDrive, in an email or in Slack)"
)
# How a parameter taking files in the file shape names each, for its description.
NAMING = f"{ONE_FILE} Docs, Sheets and Slides go as PDF."

SHAPE: JsonObject = {
    "type": "object",
    "properties": {
        "message_file_id": {
            "type": "string",
            "description": "A file the user sent in this chat, or with an answer to this card's"
            " question: the id its message names.",
        },
        "published_id": {
            "type": "string",
            "description": "A file Atlas made: its id, as WriteDocument or PublishFile gave it.",
        },
        "path": {
            "type": "string",
            "description": "A file on your cloud computer: a path in the task folder, or ~/…"
            " anywhere in its home folder.",
        },
        "file_id": {
            "type": "string",
            "description": "A Drive or OneDrive file's id from SearchConnectedFiles, or a Slack"
            " file's id (F…) or link from SearchSlack or ReadSlackConversation.",
        },
        "message_id": {
            "type": "string",
            "description": "With attachment_id: an email's attachment, from ReadEmailThread.",
        },
        "attachment_id": {"type": "string"},
        "inside": {
            "type": "string",
            "description": "With a saved email file (.eml or .msg) named any other way: the name"
            " of a file attached in it, to take that file instead.",
        },
        "account": {
            "type": "string",
            "description": "With file_id or message_id: the account or Slack workspace the file"
            " is in, when more than one could hold it.",
        },
    },
}


class Refused(Exception):
    """The file can't be named as asked; the message tells the model why."""


@dataclass(frozen=True)
class Asking:
    """Who names a file: the run's connections and cloud computer, its session (whose message
    files it reaches) and its task (whose cloud computer folders it reaches, and the message
    files given with the answers to its card's questions)."""

    using: Using
    session_id: str
    task_id: str | None = None
    epoch: int | None = None
    # The connection the file is for (an email's account), which a file in one of several
    # accounts is looked for in when none is named.
    near: Reach | None = None


async def pin(named: JsonObject, asking: Asking) -> JsonObject:
    """The payload entry for the file `named` names, resolved now. Raises Refused for a shape
    naming no file or several, a file another session sent (unless it answered the task's card's
    question) or not wholly sent, a file Atlas no longer keeps, no cloud computer, an account
    that isn't connected or didn't let Atlas in, and a provider's refusal or silence."""
    way = way_of(named)
    if way is None:
        raise Refused(ONE_FILE)
    inside = _text(named, "inside")
    if inside is not None:
        return await _inside(await pin({**named, "inside": None}, asking), inside, asking.using)
    account = _text(named, "account")
    try:
        if way == "message_file_id":
            return _message_file(asking, _given(named, way))
        if way == "published_id":
            return _published(asking, _given(named, way))
        if way == "path":
            return await _cloud_computer(asking, _given(named, way))
        if way == "file_id" and (link := slack_file(_given(named, way))) is not None:
            return await _slack(asking, link, account)
        if way == "file_id":
            return await _drive(asking, _given(named, way), account)
        return await _email(asking, _given(named, way), _given(named, "attachment_id"), account)
    except NotConnected as error:
        raise Refused(str(error)) from error


async def fetch(entry: JsonObject, using: Using, card: Reach | None = None) -> FileContent:
    """The bytes of the file a payload entry names, read now, checked against the digest it was
    pinned with; `card` is the card's own connection, which an entry with no connection id (made
    before file sources) is fetched through. Raises ProviderError saying which file changed, is
    gone or couldn't be read."""
    if (inside := entry.get("inside")) is not None:
        return await _taken_out(await fetch(entry["of"], using, card), str(inside))
    name = str(entry["name"])
    source, media_type = entry["source"], entry.get("media_type")
    if source == "message_file":
        content = await _message_file_content(using, entry)
    elif source == "published":
        content = _published_content(using, entry)
    elif source == "cloud_computer":
        content = await _cloud_computer_content(using, entry)
    else:
        fetched = await _connected_content(using, entry, card)
        content, media_type = fetched.content, media_type or fetched.mime_type
    digest = entry.get("digest")
    if digest and hashlib.sha256(content).hexdigest() != digest:
        raise ProviderError("failed", f"{name} changed since the card was made.")
    return FileContent(name, str(media_type or guessed(name)), content)


async def fetch_all(
    entries: Sequence[JsonObject],
    using: Using,
    card: Reach | None = None,
    *,
    most_bytes: int,
    too_big: str,
    nothing: str,
) -> list[FileContent]:
    """Every file a card sends, fetched now in its order as `fetch` fetches each (`card` the
    card's own connection), stopping once they come to more than `most_bytes`. Nothing has gone
    yet: raises ProviderError saying which file changed, is gone or couldn't be read, followed by
    `nothing` ("Nothing was sent."), or saying `too_big` once they come to too much."""
    fetched: list[FileContent] = []
    for entry in entries:
        try:
            fetched.append(await fetch(entry, using, card))
        except ProviderError as error:
            raise ProviderError("failed", f"{error} {nothing}") from error
        except httpx.HTTPError as error:
            raise ProviderError(
                "failed", f"Atlas couldn't fetch {entry['name']} just now. {nothing}"
            ) from error
        if sum(len(file.content) for file in fetched) > most_bytes:
            raise ProviderError("failed", too_big)
    return fetched


async def _inside(of: JsonObject, inside: str, using: Using) -> JsonObject:
    """The entry for the file named `inside` attached in the saved email file `of` pins: `of`
    itself, fetched again (and checked) whenever the file is, and the attached file's name, size
    and media type as taken out now. Raises Refused."""
    try:
        found = await _taken_out(await fetch(of, using), inside)
    except ProviderError as error:
        raise Refused(str(error)) from error
    return {
        "source": "inside",
        "of": of,
        "inside": found.name,
        "name": found.name,
        "size": len(found.content),
        "media_type": found.mime_type,
    }


async def _taken_out(email_file: FileContent, inside: str) -> FileContent:
    """The file named `inside` attached in `email_file`. Raises ProviderError when it isn't a
    saved email file or holds no file named so."""
    kind = file_text.readable(email_file.mime_type, email_file.name) or ""
    try:
        name, media_type, content = await asyncio.to_thread(
            file_text.attachment, email_file.content, kind, inside
        )
    except ValueError as error:
        raise ProviderError("not_found", f"{inside} in {email_file.name}: {error}") from error
    return FileContent(name, media_type, content)


def way_of(named: JsonObject) -> str | None:
    """The one way `named` names a file (`message_file_id`, `published_id`, `path`, `file_id`, or
    `message_id` with its `attachment_id`); None when it names none or several."""
    ways = [way for way in _WAYS if _text(named, way) is not None]
    if len(ways) != 1 or (ways == ["message_id"] and _text(named, "attachment_id") is None):
        return None
    return ways[0]


async def bytes_now(
    named: JsonObject, asking: Asking, *, most_bytes: int | None = None
) -> FileContent:
    """The file `named` names and its bytes, for private work: pinned and fetched at once; with
    `most_bytes`, a larger file is refused, before it is fetched when its size is known. Raises
    Refused."""
    entry = await pin(named, asking)
    within(str(entry["name"]), int(entry.get("size") or 0), most_bytes)
    try:
        found = await fetch(entry, asking.using)
    except ProviderError as error:
        raise Refused(str(error)) from error
    within(found.name, len(found.content), most_bytes)
    return found


def within(name: str, size: int, most_bytes: int | None) -> None:
    """Refuses a file of `size` bytes over `most_bytes`, when there is a most."""
    if most_bytes is not None and size > most_bytes:
        raise Refused(
            f"{name} is {size / MB:.0f} MB, more than the {most_bytes // MB} MB Atlas takes here."
        )


def total_over(entries: Sequence[JsonObject], most_bytes: int) -> str | None:
    """What pinned files come to in all ("26 MB") when that is more than `most_bytes`, as far as
    their sources said their sizes (a Doc's PDF is weighed only when it is made, after Approve),
    for the caller to refuse them before any card; None when they fit."""
    total = sum(int(entry.get("size") or 0) for entry in entries)
    return f"{total / MB:.0f} MB" if total > most_bytes else None


def _message_file(asking: Asking, file_id: str) -> JsonObject:
    """A file the rep sent in the asking session, or one they gave with the answer to a question
    of the asking task's card (`task_inputs`, as `ReadMessageFile` reads it), pinned with the
    session it is kept in."""
    database = asking.using.database
    file = message_files.in_session(database, asking.session_id, file_id)
    if file is None and asking.task_id and (task := tasks.find(database, asking.task_id)):
        file = task_inputs.readable_for_task(database, task, file_id)
    if file is None:
        raise Refused(
            f"No file {file_id!r} was sent in this chat or given with an answer to this card's"
            " question, or it hasn't finished sending. Use a message_file_id the user's messages"
            " name."
        )
    return {
        "source": "message_file",
        "message_file_id": file.id,
        "session_id": file.session_id,
        "name": file.name,
        "size": file.size,
        "media_type": file.media_type,
        "digest": file.digest,
    }


def _published(asking: Asking, file_id: str) -> JsonObject:
    file = published_files.find(asking.using.database, file_id)
    if file is None:
        raise Refused(
            f"Atlas keeps no file it made with the id {file_id!r}: use the id WriteDocument or"
            " PublishFile gave."
        )
    return {
        "source": "published",
        "published_id": file.id,
        "name": file.name,
        "size": file.size,
        "media_type": file.media_type,
        "digest": file.digest,
    }


async def _cloud_computer(asking: Asking, path: str) -> JsonObject:
    computer = whole_cloud_computer(asking.using.cloud_computer)
    if computer is None:
        raise Refused(f"This profile has no cloud computer, so there is no file at {path}.")
    using = asking.using
    folder = task_folders.folder_of(using.database, asking.session_id, now=using.clock())
    try:
        info = await computer.file_info(path, asking.task_id, asking.epoch, folder=folder)
    except CloudComputerError as error:
        raise Refused(str(error)) from error
    return {
        "source": "cloud_computer",
        "path": path,
        "name": info.name,
        "size": info.size,
        "media_type": guessed(info.name),
        "digest": info.digest,
        "task_id": asking.task_id,
        "epoch": asking.epoch,
        **({"folder": folder} if folder else {}),
    }


async def _drive(asking: Asking, file_id: str, account: str | None) -> JsonObject:
    reach = _account(asking, account, "files")
    try:
        found = await files.item(reach, file_id)
    except (ProviderError, httpx.HTTPError) as error:
        raise _refused(reach, error) from error
    if found.mime_type in (google_drive.FOLDER, "folder"):
        raise Refused(f"{found.name} is a folder, not a file.")
    if found.native:
        # Docs, Sheets and Slides go as PDF, weighed only when it is made.
        return _entry(reach, "file", f"{found.name}.pdf", None, "application/pdf", file_id=file_id)
    return _entry(reach, "file", found.name, found.size, found.mime_type, file_id=file_id)


async def _email(
    asking: Asking, message_id: str, attachment_id: str, account: str | None
) -> JsonObject:
    reach = _account(asking, account, "mail")
    try:
        info = await mail.attachment_info(reach, message_id, attachment_id)
    except (ProviderError, httpx.HTTPError) as error:
        raise _refused(reach, error) from error
    where = {"message_id": message_id, "attachment_id": attachment_id}
    return _entry(reach, "email", info.name, info.size, info.mime_type, **where)


async def _slack(asking: Asking, link: FileLink, account: str | None) -> JsonObject:
    connected = reachable(asking.using, "slack")
    if not connected:
        raise Refused(nothing_does("slack"))
    near = asking.near.connection.id if asking.near else None
    # The workspace the file is for is looked in first.
    connected.sort(key=lambda reach: reach.connection.id != near)
    try:
        there, found = await slack_files.posted(connected, link, account)
    except slack_files.NotPosted as missing:
        raise Refused(str(missing)) from missing
    if found.external:
        raise Refused(
            f"{found.name} is kept outside Slack, which holds only a link to it, so Atlas can't"
            " take it from Slack. Put its link in the message instead."
        )
    return _entry(there, "slack", found.name, found.size, found.mime_type, file_id=found.file_id)


def _account(asking: Asking, account: str | None, kind: str) -> Reach:
    """The connection a file is in: the account named; else the only one that lets Atlas use
    `kind` ("files", "mail"), or of several the one the file is for. Raises Refused and
    NotConnected."""
    using = asking.using
    if account is not None:
        reach = reach_for(using, account, kind)
        if not reach.allows(kind):
            raise Refused(not_allowed([reach], kind))
        return reach
    reaches = reachable(using, kind)
    if not reaches:
        raise Refused(nothing_does(kind))
    allowing = [reach for reach in reaches if reach.allows(kind)]
    if not allowing:
        raise Refused(not_allowed(reaches, kind))
    near = asking.near
    for reach in allowing:
        if len(allowing) == 1 or (near and reach.connection.id == near.connection.id):
            return reach
    raise Refused(
        f"Say which account the file is in with account. Connected: {described(allowing)}."
    )


def _entry(
    reach: Reach, source: str, name: str, size: int | None, media_type: str, **where: str
) -> JsonObject:
    """A file in a connection: where it is (the connection, named as the rep knows it, and its
    id there), its name, its size when the provider says, and its media type."""
    connection = reach.connection
    account = f"{connection.workspace_name} workspace" if connection.workspace else reach.account
    return {
        "source": source,
        "connection_id": connection.id,
        "account": account,
        **where,
        "name": name,
        "size": size,
        "media_type": media_type,
    }


async def _message_file_content(using: Using, entry: JsonObject) -> bytes:
    gone = ProviderError(
        "not_found", f"{entry['name']} is gone: the chat it was sent in was deleted."
    )
    file = message_files.in_session(
        using.database, str(entry["session_id"]), str(entry["message_file_id"])
    )
    if file is None:
        raise gone
    try:
        return await asyncio.to_thread(message_files.content, file)
    except OSError as error:
        raise gone from error


def _published_content(using: Using, entry: JsonObject) -> bytes:
    name = entry["name"]
    file = published_files.find(using.database, str(entry["published_id"]))
    if file is None:
        raise ProviderError("not_found", f"{name} is gone: Atlas no longer keeps it.")
    chunks: list[bytes] = []
    try:
        for offset in range(0, file.size, _CHUNK):
            chunk, _ = published_files.read(using.database, file.id, offset, _CHUNK)
            chunks.append(chunk)
    except (OSError, ValueError) as error:
        raise ProviderError("failed", f"{name} changed since the card was made.") from error
    return b"".join(chunks)


async def _cloud_computer_content(using: Using, entry: JsonObject) -> bytes:
    computer = whole_cloud_computer(using.cloud_computer)
    if computer is None:
        raise ProviderError(
            "failed", f"This profile has no cloud computer any more, so {entry['name']} is gone."
        )
    try:
        return await computer.read_file(
            str(entry["path"]),
            entry.get("digest") or None,
            entry.get("task_id"),
            entry.get("epoch"),
            folder=entry.get("folder"),
        )
    except CloudComputerError as error:
        raise ProviderError("failed", str(error)) from error


async def _connected_content(using: Using, entry: JsonObject, card: Reach | None) -> FileContent:
    name = entry["name"]
    connection_id = entry.get("connection_id")
    reach = reach_by_id(using, str(connection_id)) if connection_id else card
    if reach is None:
        account = entry.get("account") or "Its account"
        raise ProviderError("failed", f"{name}: {account} was disconnected.")
    try:
        if entry["source"] == "file":
            return await files.drive_file(reach, str(entry["file_id"]))
        if entry["source"] == "email":
            message_id, attachment_id = str(entry["message_id"]), str(entry["attachment_id"])
            return await files.email_attachment(reach, message_id, attachment_id)
        return await _slack_content(reach, str(entry["file_id"]))
    except ProviderError as error:
        raise ProviderError("failed", f"{name}: {error}") from error
    except httpx.HTTPError as error:
        provider = PROVIDER_NAMES[reach.connection.provider]
        raise ProviderError("failed", f"{name}: {provider} didn't answer.") from error


async def _slack_content(reach: Reach, file_id: str) -> FileContent:
    slack = reach.slack()
    found = await slack.file(reach, file_id)
    if found.external:
        raise ProviderError("failed", "Slack now holds only a link to it.")
    return FileContent(found.name, found.mime_type, await slack.file_content(reach, found))


def _refused(reach: Reach, error: ProviderError | httpx.HTTPError) -> Refused:
    if isinstance(error, ProviderError):
        return Refused(str(error))
    provider = PROVIDER_NAMES[reach.connection.provider]
    return Refused(f"{provider} didn't answer. Try again in a moment.")


def guessed(name: str) -> str:
    """The media type a file named `name` goes as when nothing else says: Atlas's own for words it
    reads (a `.ts` is TypeScript, not the video the common table makes it), else the common
    guess."""
    own = message_files.media_type_of(name, "")
    if own and own.startswith("text/"):
        return own
    common = mimetypes.guess_type(PurePosixPath(name).name)[0]
    return common or own or "application/octet-stream"


def _text(named: JsonObject, key: str) -> str | None:
    value = named.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _given(named: JsonObject, key: str) -> str:
    return _text(named, key) or ""
