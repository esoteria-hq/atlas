"""What work Atlas starts on its own may reach of the user's Mac with the tools that reach the
whole Mac at the user's request (`SearchComputerFiles`, `ListComputerFolder`, `Read` with a
`machineId`):
only the folders the user leaves on for Files, as Manage Files promises ("any file on this Mac
when you ask, and on its own the folders you leave on"). A run the user asked for (their chat or
Compose, a routine they saved, Atlas finishing either) reaches the whole Mac
(docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md); any other run first asks
the Mac whether the path is in Files' background reach (`files.scope`, the reach the Rolodex's
readings use) and is refused what isn't, with nothing listed, searched or read. While no folder
of Files is open to Atlas, such a run isn't offered those tools at all (`registry.off_the_line`).

Such a run is given what it meant within that reach rather than a refusal, where the Mac says
which of its folders are open (`OnTheLine.files_open`): a search with no folder searches each of
them, and the home folder lists them. Live, an assessment and a Rolodex reading asked for both and
were refused, then asked again folder by folder, and a refusal naming iCloud Drive while it was off
sent one there (runs 2026-11-17-12-29-49-88020, 2026-11-17-13-11-00-69088)."""

from dataclasses import dataclass

from atlas import files_computer
from atlas.devices import local_folders
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices
from atlas.tools.on_the_mac import ask_mac
from atlas.tools.registry import ToolContext, tool_error

_CONNECTOR = "mac_files"
_WITHIN_S = 30
# Each folder of Files as the Mac names it (`FilesFolder`), from the user's home folder, in the
# order Manage Files lists them.
_FOLDERS = {
    "desktop": "~/Desktop",
    "documents": "~/Documents",
    "downloads": "~/Downloads",
    "icloud_drive": "~/Library/Mobile Documents/com~apple~CloudDocs",
}
# The folders own work may reach, when the Mac doesn't say which are open.
_AS_SWITCHED_ON = "Desktop, Documents, Downloads and iCloud Drive, as each is switched on"
_OWN_REACH = (
    "Not read: {path} isn't in the folders the user leaves on for Files. Work Atlas starts on its"
    " own reads only those folders ({folders}); the rest of the computer only when the user asks."
    " Leave it, or ask the user in Atlas's chat."
)
_SEARCH_A_FOLDER = (
    "Not searched: work Atlas starts on its own searches only the folders the user leaves on for"
    " Files. Give folder, one of ~/Desktop, ~/Documents, ~/Downloads or iCloud Drive's folder"
    " (~/Library/Mobile Documents/com~apple~CloudDocs), or a folder inside one."
)


_A_FOLDER = "Not read: {path} is a folder, not a file. List it with ListComputerFolder."


@dataclass(frozen=True)
class OpenFolders:
    """The folders of Files open to Atlas on one Mac, as `~/…` paths in Manage Files' order."""

    device_id: str
    folders: list[str]


@dataclass(frozen=True)
class SearchIn:
    """Where a search looks: each folder in turn (None: the whole Mac), on the Mac `device_id`
    names (None: the one the user used last)."""

    folders: list[str | None]
    device_id: str | None


def open_folders(context: ToolContext, device_id: str | None) -> OpenFolders | None:
    """The folders of Files open to Atlas on the Mac `device_id` names, else on the one the user
    used last with a folder open; None when the run reaches no Devices, no such Mac is on the line
    or its Atlas doesn't say which are open."""
    devices = context.devices
    if not isinstance(devices, Devices):
        return None
    named = devices.called(device_id, _CONNECTOR) if device_id is not None else None
    device_id = named.device_id if named is not None else device_id
    mac = next((d for d in devices.files_open() if device_id in (None, d.device_id)), None)
    if mac is None or mac.files_open is None:
        return None
    # The engine's own Device's folders are where its computer keeps them, OneDrive's included.
    own = mac.device_id == ENGINE_DEVICE_ID
    return OpenFolders(
        mac.device_id,
        [
            (None if own else _FOLDERS.get(folder)) or local_folders.shown(folder)
            for folder in dict.fromkeys((*_FOLDERS, *local_folders.NAMES))
            if folder in mac.files_open
        ],
    )


def _refused(context: ToolContext, path: str, device_id: str | None) -> str:
    reach = open_folders(context, device_id)
    folders = _AS_SWITCHED_ON if reach is None else _and(reach.folders)
    refused = _OWN_REACH.format(path=path, folders=folders)
    if not files_computer.on_a_mac():
        # Off a Mac chat too reaches only the folders Files reads.
        refused = refused.replace("; the rest of the Mac only when the user asks.", ".")
    return tool_error(refused)


async def out_of_own_reach(
    context: ToolContext, path: str, *, folder: bool, device_id: str | None
) -> str | None:
    """Why this run may not reach `path` on the Mac (a tool error), or None when it may."""
    if context.asked_by_the_user:
        return None
    if not folder and _a_folder(context, path, device_id):
        return tool_error(_A_FOLDER.format(path=path))
    if not path.startswith("~/") and not _in_a_folder_named_as_it_is(context, path, device_id):
        return _refused(context, path, device_id)
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "files.scope",
        {"path": path, "folder": folder},
        within_s=_WITHIN_S,
        device_id=device_id,
        changes=False,
    )
    if isinstance(answered, str):
        return answered
    if not answered.result.get("eligible"):
        return _refused(context, path, device_id)
    return None


async def search_in(
    context: ToolContext, folder: str | None, device_id: str | None
) -> SearchIn | str:
    """Where a search may look, or a tool error: anywhere the user's run asks; in Atlas's own work,
    `folder` once the Mac says it is in reach, or with none, each folder of Files open to Atlas
    there that the Mac says is in reach."""
    if context.asked_by_the_user:
        return SearchIn([folder], device_id)
    if folder is not None:
        refused = await out_of_own_reach(context, folder, folder=True, device_id=device_id)
        return refused or SearchIn([folder], device_id)
    reach = open_folders(context, device_id)
    if reach is None:
        return tool_error(_SEARCH_A_FOLDER)
    within: list[str | None] = [
        each
        for each in reach.folders
        if await out_of_own_reach(context, each, folder=True, device_id=reach.device_id) is None
    ]
    if not within:
        return _refused(context, "~", reach.device_id)
    return SearchIn(within, reach.device_id)


def home_folders(context: ToolContext, path: str, device_id: str | None) -> OpenFolders | None:
    """In Atlas's own work, the folders of Files open to it when `path` is the home folder, which
    its listing is; None otherwise."""
    if context.asked_by_the_user or path.rstrip("/") != "~":
        return None
    return open_folders(context, device_id)


def _a_folder(context: ToolContext, path: str, device_id: str | None) -> bool:
    """Whether `path` is the home folder or a folder of Files open on the Mac, which a read of a
    file would only be refused as out of reach (live, run 2026-11-17-13-33-31-16239)."""
    reach = open_folders(context, device_id)
    return path.rstrip("/") in ("~", *(reach.folders if reach else ()))


def _in_a_folder_named_as_it_is(context: ToolContext, path: str, device_id: str | None) -> bool:
    """Whether `path` is in an open folder of Files that its Device names as it is, not from `~`:
    the documents the engine's own Device reads where Docker mounts them (`/documents`). A Mac
    names every folder from `~`."""
    reach = open_folders(context, device_id)
    return reach is not None and any(
        not folder.startswith("~") and _within(path, folder) for folder in reach.folders
    )


def _within(path: str, folder: str) -> bool:
    root = folder.rstrip("/")
    return path.rstrip("/") == root or path.startswith(root + "/")


def _and(folders: list[str]) -> str:
    return folders[0] if len(folders) == 1 else f"{', '.join(folders[:-1])} and {folders[-1]}"
