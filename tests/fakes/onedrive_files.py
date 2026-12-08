"""The fake Microsoft's OneDrive, as Graph serves it: each account's files and folders (each in the
folder `parent` names, "" for the top of the drive), found by id unless deleted (in the recycle
bin, which Graph answers 404); a folder made at the top (`root/children`); a file uploaded by
path (`root:/<folder>/<name>:/content`, its name kept as that path) or into a folder by its id
(`items/<folder>:/<name>:/content`, a name already there renamed, as conflictBehavior=rename
does); new content for a file by its id; a file's content, or (`format=pdf`) a PDF of its pages
(`tests.fakes.office_pages`); Microsoft Search over the files; an Excel workbook's worksheets,
ranges and tables (`tests.fakes.onedrive_workbooks`). An upload bigger than `most_bytes` is
refused (413), as Graph refuses one past what it takes at once. Each item's eTag and cTag change
whenever its content does; new content sent with an If-Match that is neither is refused (412),
and new content keeps the old in the file's `versions`. An item's permissions are its owner's and
one for each person in its `shared_with` or in a folder's it is in (inherited, as Graph lists
them). Each item's webUrl is its `web_url`, on the user's OneDrive host."""

import hashlib
import itertools
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from tests.fakes.office_pages import office_pdf
from tests.fakes.onedrive_workbooks import workbook_answer

type Json = dict[str, Any]

# An upload into a folder by its id: the drive, the folder and the file's name.
_INTO_FOLDER = re.compile(r"/drives/([^/]+)/items/([^/:]+):/(.+):/content")


@dataclass
class OneDriveFile:
    item_id: str
    name: str
    content: bytes = b""
    drive_id: str = "drive-1"
    modified: str = "2026-10-08T12:00:00Z"
    folder: bool = False
    # The id of the folder it is in; "" for the top of the drive.
    parent: str = ""
    # In the recycle bin.
    deleted: bool = False
    web_url: str = ""
    # Whom the user shared it with, besides themselves.
    shared_with: list[str] = field(default_factory=list[str])
    # Its earlier content, oldest first, as OneDrive keeps each version replaced.
    versions: list[bytes] = field(default_factory=list[bytes])

    def __post_init__(self) -> None:
        self.web_url = self.web_url or f"https://contoso-my.sharepoint.com/{self.item_id}"

    @property
    def etag(self) -> str:
        """Its eTag as Graph gives it, which changes whenever its content does."""
        version = hashlib.sha256(self.content).hexdigest()[:8]
        return f'"{{{self.item_id}}},{version}"'

    @property
    def ctag(self) -> str:
        """Its cTag, its content's tag: as Graph gives it, it changes only when its content does."""
        version = hashlib.sha256(self.content).hexdigest()[:8]
        return f'"c:{{{self.item_id}}},{version}"'


class OneDriveBox:
    def __init__(self) -> None:
        self.files: list[OneDriveFile] = []
        self.queries: list[str] = []
        self.most_bytes = 250 * 1024 * 1024
        self._ids = itertools.count(1)

    def add(self, *files: OneDriveFile) -> None:
        self.files.extend(files)

    def find(self, drive_id: str, item_id: str) -> OneDriveFile | None:
        return next(
            (
                f
                for f in self.files
                if f.drive_id == drive_id and f.item_id == item_id and not f.deleted
            ),
            None,
        )

    def new_id(self) -> str:
        return f"item-{next(self._ids)}"


def files_answer(
    drive: OneDriveBox, request: httpx.Request, body: Json | None, path: str
) -> httpx.Response | None:
    """Graph's answer to a OneDrive request, None for a request that isn't one."""
    method = request.method
    if method == "GET" and path == "/me/drive":
        return httpx.Response(200, json={"id": "drive-1"})
    if method == "GET" and path.startswith("/drives/") and path.endswith("/root/delta"):
        drive_id = path.split("/")[2]
        link = f"https://graph.microsoft.com/v1.0/drives/{drive_id}/root/delta?token=latest"
        return httpx.Response(200, json={"value": [], "@odata.deltaLink": link})
    if method == "PUT" and len(request.content) > drive.most_bytes:
        return _error(413, "maxFileSizeExceeded", "The file is larger than the upload allows.")
    if method == "PUT" and path.startswith("/me/drive/root:/"):
        name = path.removeprefix("/me/drive/root:/").removesuffix(":/content")
        placed = OneDriveFile(f"uploaded-{len(drive.files) + 1}", name, request.content)
        drive.add(placed)
        return httpx.Response(201, json=file_json(placed))
    if method == "POST" and path == "/me/drive/root/children":
        return _new_folder(drive, body or {})
    if path == "/search/query" and method == "POST":
        asked: Json = (body or {})["requests"][0]
        drive.queries.append(asked["query"]["queryString"])
        return _drive_search(drive.files, asked)
    if method == "PUT" and (into := _INTO_FOLDER.fullmatch(path)):
        return _upload_into(drive, request, *into.groups())
    if (workbook := workbook_answer(drive, request, body, path)) is not None:
        return workbook
    if path.startswith("/drives/") and method in ("GET", "PUT"):
        _, _, drive_id, _, item_id, *rest = path.split("/")
        found = drive.find(drive_id, item_id)
        if found is None:
            return _error(404, "itemNotFound", "The resource could not be found.")
        if rest == ["content"] and method == "PUT":
            return _replaced(found, request)
        if rest == ["content"] and request.url.params.get("format") == "pdf":
            return httpx.Response(200, content=office_pdf(found.content))
        if rest == ["content"]:
            return httpx.Response(200, content=found.content)
        if rest == ["permissions"] and method == "GET":
            return httpx.Response(200, json={"value": _permissions(drive, found)})
        return httpx.Response(200, json=file_json(found))
    return None


def _replaced(found: OneDriveFile, request: httpx.Request) -> httpx.Response:
    if_match = request.headers.get("if-match")
    if if_match is not None and if_match not in (found.etag, found.ctag):
        return _error(412, "resourceModified", "The resource has changed since it was read.")
    found.versions.append(found.content)
    found.content = request.content
    return httpx.Response(200, json=file_json(found))


def _permissions(drive: OneDriveBox, found: OneDriveFile) -> list[Json]:
    """The item's permissions as Graph lists them: the owner's, then each person's it is shared
    with, its own and then those inherited from each folder it is in."""
    owner = {"id": "owner", "roles": ["owner"], "grantedToV2": {"user": {"email": "rep"}}}
    shared: list[Json] = []
    item: OneDriveFile | None = found
    while item is not None:
        inherited = {"inheritedFrom": {"id": item.item_id}} if item is not found else {}
        shared += [
            {"roles": ["write"], "grantedToV2": {"user": {"email": who}}, **inherited}
            for who in item.shared_with
        ]
        item = drive.find(item.drive_id, item.parent) if item.parent else None
    return [owner] + [{"id": f"shared-{n}", **p} for n, p in enumerate(shared, 1)]


def _new_folder(drive: OneDriveBox, body: Json) -> httpx.Response:
    if "folder" not in body:
        return _error(400, "invalidRequest", "The fake makes only folders this way.")
    name = _free_name(drive, "", str(body["name"]))
    folder = OneDriveFile(drive.new_id(), name, folder=True)
    drive.add(folder)
    return httpx.Response(201, json=file_json(folder))


def _upload_into(
    drive: OneDriveBox, request: httpx.Request, drive_id: str, parent: str, name: str
) -> httpx.Response:
    folder = drive.find(drive_id, parent)
    if folder is None or not folder.folder:
        return _error(404, "itemNotFound", "The resource could not be found.")
    if request.url.params.get("@microsoft.graph.conflictBehavior") != "rename":
        return _error(400, "invalidRequest", "The fake renames on a conflict only.")
    placed = OneDriveFile(
        drive.new_id(), _free_name(drive, parent, name), request.content, parent=parent
    )
    drive.add(placed)
    return httpx.Response(201, json=file_json(placed))


def _free_name(drive: OneDriveBox, parent: str, name: str) -> str:
    taken = {f.name for f in drive.files if f.parent == parent and not f.deleted}
    stem, dot, ending = name.rpartition(".") if "." in name else (name, "", "")
    return next(
        candidate
        for n in itertools.count()
        if (candidate := name if n == 0 else f"{stem} {n}{dot}{ending}") not in taken
    )


def _drive_search(files: list[OneDriveFile], asked: Json) -> httpx.Response:
    """Microsoft Search's answer for driveItems: the files the KQL's `filetype:` and
    `IsContainer:true` keep (words aren't matched), best matches first (here: as added) unless
    sortProperties orders them, `size` at most. A hit carries no file or folder facet."""
    query = str(asked["query"]["queryString"])
    types = re.findall(r"filetype:(\w+)", query)
    found = [f for f in files if not types or f.name.rsplit(".", 1)[-1].lower() in types]
    if "IsContainer:true" in query:
        found = [f for f in found if f.folder]
    for sort in reversed(asked.get("sortProperties", [])):
        if sort["name"] != "lastModifiedDateTime":
            return _error(400, "BadRequest", f"The fake can't sort by {sort['name']}.")
        found.sort(key=lambda f: f.modified, reverse=sort.get("isDescending") is True)
    start, size = int(asked.get("from", 0)), int(asked.get("size", 25))
    hits = [
        {"resource": {k: v for k, v in file_json(f).items() if k not in ("file", "folder")}}
        for f in found[start : start + size]
    ]
    container = {
        "hits": hits,
        "total": len(found),
        "moreResultsAvailable": start + size < len(found),
    }
    return httpx.Response(200, json={"value": [{"hitsContainers": [container]}]})


def file_json(found: OneDriveFile) -> Json:
    return {
        "id": found.item_id,
        "eTag": found.etag,
        "cTag": found.ctag,
        "name": found.name,
        "lastModifiedDateTime": found.modified,
        "webUrl": found.web_url,
        "parentReference": {"driveId": found.drive_id, "id": found.parent or "root"},
        "createdBy": {"user": {"email": "rowan@contoso.com"}},
        "size": len(found.content),
        **({"folder": {}} if found.folder else {"file": {"mimeType": "application/octet-stream"}}),
    }


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})
