"""Google Drive and Sheets: finding files, a file's bytes or text (Docs and Slides exported, Sheets
read through the Sheets API), whether a file is still there, and putting a file in the rep's
Drive: a new one, kept as it is or converted to a Google type, in a folder or at the top; new
content for one there; the folders Atlas makes and finds again by id; and a file's comments, read
only."""

from dataclasses import dataclass, replace
from typing import Any

import httpx

from atlas.integrations.errors import ProviderError, provider_error, provider_refusal
from atlas.integrations.file_types import FileItem
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_DRIVE = "https://www.googleapis.com/drive/v3"
_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
_SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"

GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_SHEET = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDES = "application/vnd.google-apps.presentation"
FOLDER = "application/vnd.google-apps.folder"

# What a rep calls a kind of file, and the types Drive stores it as.
KINDS: dict[str, tuple[str, ...]] = {
    "document": (
        GOOGLE_DOC,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "spreadsheet": (
        GOOGLE_SHEET,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
    ),
    "presentation": (
        GOOGLE_SLIDES,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
    "pdf": ("application/pdf",),
    "folder": (FOLDER,),
}
_FIELDS = (
    "id,name,mimeType,modifiedTime,version,owners(emailAddress),"
    "lastModifyingUser(displayName,emailAddress),webViewLink,size"
)
# Drive's comments methods answer only the fields asked for, and refuse a request naming none
# (https://developers.google.com/workspace/drive/api/guides/manage-comments).
_REMARK = "author(displayName),content,createdTime,modifiedTime,deleted,mentionedEmailAddresses"
_COMMENT_FIELDS = (
    f"nextPageToken,comments({_REMARK},quotedFileContent(value),resolved,assigneeEmailAddress,"
    f"replies({_REMARK},action))"
)
# The most pages of comments read at once, of 100 each: Drive doesn't say in which order it lists
# them, so a new one can be on any page, and each page is a request against the user's Drive
# quota. A thousand comments changed between two reads is past any document people work in.
_MOST_COMMENT_PAGES = 10


@dataclass(frozen=True)
class Reply:
    """A reply to a comment: who wrote it (Drive gives a name, never an address), its words, when
    it was written and last changed (RFC 3339, Drive's clock), its action on the comment
    ("resolve", "reopen" or "") and the addresses it @-mentions."""

    author: str
    content: str
    created: str
    modified: str
    action: str
    mentions: tuple[str, ...]


@dataclass(frozen=True)
class Comment:
    """A comment on a file: who wrote it, its words, the file's words it is on (`quoted`, "" for
    one on the whole file), when it was written and when it or any of its replies last changed,
    whether a reply resolved it, whom it @-mentions and is assigned to, and its replies, oldest
    first."""

    author: str
    content: str
    quoted: str
    created: str
    modified: str
    resolved: bool
    mentions: tuple[str, ...]
    assignee: str
    replies: tuple[Reply, ...]


def search_query(*, words: str | None, name: str | None, kind: str | None) -> str:
    """Drive's search for files that aren't in the trash, quoting each value."""
    terms = ["trashed = false"]
    if name:
        terms.append(f"name contains {_quoted(name)}")
    if words:
        terms.append(f"fullText contains {_quoted(words)}")
    if kind in KINDS:
        types = " or ".join(f"mimeType = '{mime}'" for mime in KINDS[kind])
        terms.append(f"({types})" if len(KINDS[kind]) > 1 else types)
    return " and ".join(terms)


async def search(
    http: httpx.AsyncClient, access_token: str, query: str, *, limit: int
) -> list[FileItem]:
    params = {
        "q": query,
        "pageSize": limit,
        "fields": f"files({_FIELDS})",
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    # Drive refuses a sort on a search inside files' text; it gives its best matches first.
    if "fullText contains" not in query:
        params["orderBy"] = "modifiedTime desc"
    found = await _json(http, access_token, f"{_DRIVE}/files", params)
    return [_item(file) for file in found.get("files", [])]


async def item(http: httpx.AsyncClient, access_token: str, file_id: str) -> FileItem:
    params = {"fields": _FIELDS, "supportsAllDrives": "true"}
    return _item(await _json(http, access_token, f"{_DRIVE}/files/{segment(file_id)}", params))


async def seen_by_others(http: httpx.AsyncClient, access_token: str, file_id: str) -> bool:
    """Whether anyone besides the account can see the file: it is shared, someone else owns it,
    or it sits in a shared drive. Raises ProviderError."""
    params = {"fields": "shared,ownedByMe,driveId", "supportsAllDrives": "true"}
    found = await _json(http, access_token, f"{_DRIVE}/files/{segment(file_id)}", params)
    return bool(found.get("shared")) or not found.get("ownedByMe") or "driveId" in found


async def download(http: httpx.AsyncClient, access_token: str, file_id: str) -> bytes:
    """A stored file's bytes (not Docs, Sheets or Slides: export those)."""
    params = {"alt": "media", "supportsAllDrives": "true"}
    return await _bytes(http, access_token, f"{_DRIVE}/files/{segment(file_id)}", params)


async def export(http: httpx.AsyncClient, access_token: str, file_id: str, mime_type: str) -> bytes:
    """A Docs, Sheets or Slides file converted to `mime_type` (text/plain, application/pdf, the
    Office file of its kind)."""
    return await _bytes(
        http, access_token, f"{_DRIVE}/files/{segment(file_id)}/export", {"mimeType": mime_type}
    )


async def comments(
    http: httpx.AsyncClient, access_token: str, file_id: str, *, since: str | None
) -> list[Comment]:
    """The file's comments that still stand, deleted ones and deleted replies left out: those it
    or a reply changed at or after `since` (Drive's RFC 3339 time), or all for None; every page
    of them up to `_MOST_COMMENT_PAGES`. Drive lists them only on a file it shows Atlas. Raises
    ProviderError."""
    url = f"{_DRIVE}/files/{segment(file_id)}/comments"
    params: Json = {"fields": _COMMENT_FIELDS, "pageSize": 100}
    if since:
        params["startModifiedTime"] = since
    listed: list[Json] = []
    for _ in range(_MOST_COMMENT_PAGES):
        found = await _json(http, access_token, url, params)
        listed += found.get("comments", [])
        if not found.get("nextPageToken"):
            break
        params["pageToken"] = found["nextPageToken"]
    return [_comment(each) for each in listed if not each.get("deleted")]


async def sheet_values(
    http: httpx.AsyncClient, access_token: str, sheet_id: str, *, only: str | None = None
) -> list[tuple[str, list[list[str]]]]:
    """Each sheet's title and its cells as shown, in the workbook's order; `only` one sheet."""
    if only:
        titles = [only]
    else:
        listed = await _json(
            http,
            access_token,
            f"{_SHEETS}/{segment(sheet_id)}",
            {"fields": "sheets.properties.title"},
        )
        titles = [str(sheet["properties"]["title"]) for sheet in listed.get("sheets", [])]
    ranges = [f"'{title}'" for title in titles]
    values = await _json(
        http, access_token, f"{_SHEETS}/{segment(sheet_id)}/values:batchGet", {"ranges": ranges}
    )
    rows = [list(found.get("values", [])) for found in values.get("valueRanges", [])]
    return list(zip(titles, rows, strict=False))


async def upload(
    http: httpx.AsyncClient,
    access_token: str,
    name: str,
    mime_type: str,
    content: bytes,
    *,
    as_type: str | None = None,
    folder: str | None = None,
) -> FileItem:
    """`content` as a new file `name` in the rep's Drive, by a resumable upload (so a large file
    goes up in one piece): in `folder` (else the top of the Drive), converted on upload to the
    Google type `as_type` (else kept as `mime_type`). Raises ProviderError."""
    metadata: Json = {"name": name, "mimeType": as_type or mime_type}
    if folder:
        metadata["parents"] = [folder]
    return await _resumable(http, access_token, "POST", _UPLOAD, metadata, mime_type, content)


async def _resumable(
    http: httpx.AsyncClient,
    access_token: str,
    method: str,
    url: str,
    metadata: Json,
    mime_type: str,
    content: bytes,
) -> FileItem:
    begun = await http.request(
        method,
        url,
        params={"uploadType": "resumable", "fields": _FIELDS, "supportsAllDrives": "true"},
        json=metadata,
        headers={
            "Authorization": f"Bearer {access_token}",
            "X-Upload-Content-Type": mime_type,
            "X-Upload-Content-Length": str(len(content)),
        },
    )
    if begun.is_error:
        raise provider_refusal("Google", begun)
    session = begun.headers.get("location")
    if not session:
        raise ProviderError("failed", "Google Drive didn't start the upload.")
    sent = await http.put(session, content=content, headers={"Content-Type": mime_type})
    if sent.is_error:
        raise provider_refusal("Google", sent)
    placed = _item(sent.json())
    return placed if placed.link else replace(placed, link=_viewer(placed.file_id))


async def live_folder(http: httpx.AsyncClient, access_token: str, folder_id: str) -> bool:
    """Whether the folder `folder_id` is still in the rep's Drive, out of the trash, wherever it
    was moved and whatever it is named now. Raises ProviderError for anything but its absence."""
    found = await _live(http, access_token, folder_id)
    return found is not None and found.get("mimeType") == FOLDER


async def live_file(http: httpx.AsyncClient, access_token: str, file_id: str) -> bool:
    """Whether the file `file_id` is still in the rep's Drive, out of the trash, wherever it was
    moved. Raises ProviderError for anything but its absence."""
    return await _live(http, access_token, file_id) is not None


async def _live(http: httpx.AsyncClient, access_token: str, file_id: str) -> Json | None:
    params = {"fields": "id,mimeType,trashed", "supportsAllDrives": "true"}
    try:
        found = await _json(http, access_token, f"{_DRIVE}/files/{segment(file_id)}", params)
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    return None if found.get("trashed") else found


async def create_folder(http: httpx.AsyncClient, access_token: str, name: str) -> str:
    """A new folder `name` at the top of the rep's Drive; its id. Raises ProviderError."""
    response = await http.post(
        f"{_DRIVE}/files",
        params={"fields": "id"},
        json={"name": name, "mimeType": FOLDER},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.is_error:
        raise provider_error("Google", response)
    return str(response.json()["id"])


async def _json(http: httpx.AsyncClient, access_token: str, url: str, params: Json) -> Json:
    response = await http.get(
        url, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise provider_error("Google", response)
    return response.json()


async def _bytes(http: httpx.AsyncClient, access_token: str, url: str, params: Json) -> bytes:
    response = await http.get(
        url, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise provider_error("Google", response)
    return response.content


def _item(file: Json) -> FileItem:
    owners: list[Json] = file.get("owners", [])
    # Drive gives a size, as a string, only for a file that isn't a Doc, Sheet or Slides.
    size = str(file.get("size", ""))
    return FileItem(
        file_id=str(file["id"]),
        name=str(file.get("name", "")),
        mime_type=str(file.get("mimeType", "")),
        modified=str(file.get("modifiedTime", "")),
        owner=str(owners[0].get("emailAddress", "")) if owners else "",
        link=str(file.get("webViewLink", "")),
        size=int(size) if size.isdigit() else None,
        version=str(file.get("modifiedTime", "")),
        modified_by=_changer(file),
        server_version=str(file.get("version", "")),
    )


def _comment(found: Json) -> Comment:
    quoted: Json = found.get("quotedFileContent") or {}
    replies: list[Json] = found.get("replies") or []
    return Comment(
        author=_author(found),
        content=str(found.get("content") or ""),
        quoted=str(quoted.get("value") or ""),
        created=str(found.get("createdTime") or ""),
        modified=str(found.get("modifiedTime") or ""),
        resolved=bool(found.get("resolved")),
        mentions=_mentions(found),
        assignee=str(found.get("assigneeEmailAddress") or ""),
        replies=tuple(
            Reply(
                author=_author(reply),
                content=str(reply.get("content") or ""),
                created=str(reply.get("createdTime") or ""),
                modified=str(reply.get("modifiedTime") or ""),
                action=str(reply.get("action") or ""),
                mentions=_mentions(reply),
            )
            for reply in replies
            if not reply.get("deleted")
        ),
    )


def _mentions(found: Json) -> tuple[str, ...]:
    addresses: list[str] = found.get("mentionedEmailAddresses") or []
    return tuple(addresses)


def _author(found: Json) -> str:
    author: Json = found.get("author") or {}
    return str(author.get("displayName") or "")


def _changer(file: Json) -> str:
    """Who last changed the file, as Drive names them: their name and address, or whichever Drive
    gave (it leaves out an address the user may not see)."""
    changer: Json = file.get("lastModifyingUser") or {}
    name, address = (str(changer.get(key) or "") for key in ("displayName", "emailAddress"))
    return f"{name} <{address}>" if name and address else name or address


def _viewer(file_id: str) -> str:
    return f"https://drive.google.com/file/d/{file_id}/view"


def _quoted(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
