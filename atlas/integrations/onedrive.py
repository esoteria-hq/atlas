"""OneDrive and SharePoint over Microsoft Graph: finding files (Microsoft Search covers both), a
file's bytes (an Office file's as a PDF too), whether it is still there, and putting files in the
user's OneDrive: by path, or into a folder Atlas made and finds again by id (or at the top), kept
as they are; new content for one there, if wanted only while it is unchanged (its eTag); an
item's eTag; whether anyone but the user can reach an item. A file's or folder's id here is
"<drive id>/<item id>"."""

from typing import Any

import httpx

from atlas.integrations import file_text
from atlas.integrations.errors import ProviderError, provider_error, provider_refusal
from atlas.integrations.file_types import FileItem
from atlas.integrations.microsoft import GRAPH
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

# What a user calls a kind of file, as Microsoft Search's KQL asks for it.
KINDS: dict[str, str] = {
    "document": "(filetype:docx OR filetype:doc)",
    "spreadsheet": "(filetype:xlsx OR filetype:xls OR filetype:csv)",
    "presentation": "(filetype:pptx OR filetype:ppt)",
    "pdf": "filetype:pdf",
    "folder": "IsContainer:true",
}
_TYPES = {
    ".pdf": file_text.PDF,
    ".docx": file_text.DOCX,
    ".xlsx": file_text.XLSX,
    ".xls": file_text.XLS,
    ".pptx": file_text.PPTX,
}


async def search(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    words: str | None,
    name: str | None,
    kind: str | None,
    limit: int,
) -> list[FileItem]:
    """Files in OneDrive and SharePoint matching the words, name and kind: the best matches for
    words, else the newest. Raises ProviderError."""
    parts = (words, f'filename:"{name}"' if name else None, KINDS.get(kind or ""))
    asked: Json = {
        "entityTypes": ["driveItem"],
        "query": {"queryString": " ".join(part for part in parts if part) or "*"},
        "from": 0,
        "size": limit,
    }
    if not words:
        asked["sortProperties"] = [{"name": "lastModifiedDateTime", "isDescending": True}]
    answer = await _call(http, access_token, "POST", "/search/query", body={"requests": [asked]})
    # A search hit carries no folder facet; only a search for folders finds them.
    return [
        _item(hit.get("resource", {}), folder=kind == "folder")
        for container in answer.get("value", [])
        for hits in container.get("hitsContainers", [])
        for hit in hits.get("hits", [])
    ][:limit]


async def item(http: httpx.AsyncClient, access_token: str, file_id: str) -> FileItem:
    return _item(await _call(http, access_token, "GET", _path(file_id)))


async def download(
    http: httpx.AsyncClient, access_token: str, file_id: str, *, as_pdf: bool = False
) -> bytes:
    """The file's bytes; `as_pdf`, an Office file converted to a PDF of its pages, as Graph
    converts one (`format=pdf`). Raises ProviderError."""
    response = await http.get(
        f"{GRAPH}{_path(file_id)}/content",
        params={"format": "pdf"} if as_pdf else None,
        headers={"Authorization": f"Bearer {access_token}"},
        follow_redirects=True,
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.content


def _path(file_id: str) -> str:
    drive_id, _, item_id = file_id.partition("/")
    if not drive_id or not item_id:
        raise ProviderError("not_found", f"{file_id!r} isn't a OneDrive file id.")
    return f"/drives/{segment(drive_id)}/items/{segment(item_id)}"


def _item(resource: Json, *, folder: bool = False) -> FileItem:
    name = str(resource.get("name", ""))
    drive = str(resource.get("parentReference", {}).get("driveId", ""))
    folder = folder or "folder" in resource
    mime = "folder" if folder else str(resource.get("file", {}).get("mimeType", ""))
    extension = name[name.rfind(".") :].lower() if "." in name else ""
    creator = resource.get("createdBy", {}).get("user", {})
    size = resource.get("size")
    return FileItem(
        file_id=f"{drive}/{resource.get('id', '')}",
        name=name,
        mime_type=_TYPES.get(extension, mime or "application/octet-stream"),
        modified=str(resource.get("lastModifiedDateTime", "")),
        owner=str(creator.get("email") or creator.get("displayName") or ""),
        link=str(resource.get("webUrl", "")),
        size=size if isinstance(size, int) else None,
        version=str(resource.get("cTag", "")),
    )


async def upload(
    http: httpx.AsyncClient, access_token: str, folder: str, name: str, content: bytes
) -> str:
    """`content` as `name` in the user's OneDrive, in `folder` (made when missing); a name already
    there gets a new one rather than being replaced. Its link. Raises ProviderError."""
    response = await http.put(
        f"{GRAPH}/me/drive/root:/{segment(folder)}/{segment(name)}:/content",
        params={"@microsoft.graph.conflictBehavior": "rename"},
        content=content,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/octet-stream",
        },
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return str(response.json().get("webUrl", ""))


async def live_folder(http: httpx.AsyncClient, access_token: str, folder_id: str) -> bool:
    """Whether the folder `folder_id` is still in the user's OneDrive, out of the recycle bin,
    wherever it was moved and whatever it is named now. Raises ProviderError for anything but its
    absence."""
    found = await _live(http, access_token, folder_id)
    return found is not None and "folder" in found


async def live_file(http: httpx.AsyncClient, access_token: str, file_id: str) -> bool:
    """Whether the file `file_id` is still in the user's OneDrive, out of the recycle bin, wherever
    it was moved. Raises ProviderError for anything but its absence."""
    return await _live(http, access_token, file_id) is not None


async def _live(http: httpx.AsyncClient, access_token: str, item_id: str) -> Json | None:
    try:
        found = await _call(http, access_token, "GET", _path(item_id))
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    return None if "deleted" in found else found


async def create_folder(http: httpx.AsyncClient, access_token: str, name: str) -> str:
    """A new folder `name` at the top of the user's OneDrive (renamed if one is there); its id.
    Raises ProviderError."""
    made = await _call(
        http,
        access_token,
        "POST",
        "/me/drive/root/children",
        body={"name": name, "folder": {}, "@microsoft.graph.conflictBehavior": "rename"},
    )
    return _item(made, folder=True).file_id


async def seen_by_others(http: httpx.AsyncClient, access_token: str, item_id: str) -> bool:
    """Whether anyone besides the user can reach the item `item_id`: a permission on it (its own
    or one it inherits) that isn't the owner's, such as a person it is shared with or a sharing
    link. Raises ProviderError."""
    listed = await _call(http, access_token, "GET", f"{_path(item_id)}/permissions")
    return any("owner" not in permission.get("roles", []) for permission in listed.get("value", []))


async def place(
    http: httpx.AsyncClient, access_token: str, folder_id: str | None, name: str, content: bytes
) -> FileItem:
    """`content` as a new file `name` in the folder `folder_id`, or at the top of the user's
    OneDrive (None), kept as it is; a name already there gets a new one rather than being
    replaced. Raises ProviderError."""
    where = f"{GRAPH}{_path(folder_id)}" if folder_id else f"{GRAPH}/me/drive/root"
    response = await http.put(
        f"{where}:/{segment(name)}:/content",
        params={"@microsoft.graph.conflictBehavior": "rename"},
        content=content,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/octet-stream",
        },
    )
    if response.is_error:
        raise provider_refusal("Microsoft", response)
    return _item(response.json())


async def replace_unchanged(
    http: httpx.AsyncClient, access_token: str, file_id: str, content: bytes, etag: str
) -> FileItem:
    """`content` as the new content of the file `file_id`, which keeps its id, link and place,
    only while its eTag (or cTag, its content's tag) is still `etag`: Graph refuses it (412,
    `CHANGED`) once anyone changed the file since. Raises ProviderError."""
    response = await http.put(
        f"{GRAPH}{_path(file_id)}/content",
        content=content,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/octet-stream",
            "If-Match": etag,
        },
    )
    if response.is_error:
        raise provider_refusal("Microsoft", response)
    return _item(response.json())


# The status Graph refuses a change with when the item's eTag isn't the one it names.
CHANGED = 412


async def etag(http: httpx.AsyncClient, access_token: str, file_id: str) -> str:
    """The item's eTag now, which changes whenever its content does. Raises ProviderError."""
    found = await _call(http, access_token, "GET", f"{_path(file_id)}?$select=eTag")
    return str(found.get("eTag", ""))


async def _call(
    http: httpx.AsyncClient, access_token: str, method: str, path: str, *, body: Json | None = None
) -> Json:
    response = await http.request(
        method, GRAPH + path, json=body, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.json() if response.content else {}
