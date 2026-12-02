"""Putting a file Atlas reaches onto the cloud computer, where Shell, the file tools and
AttachFileToElement take it: into the home folder's `~/uploads/` for a chat, which every chat
reaches, and into the task's old work folder for a run with no task folder. `copy_reachable_file`
copies one named in the file shape, for DownloadFile (a file in a connected drive, email or
Slack) and CopyToCloudComputer's `from` (a file the user sent, one Atlas made or one already on
the cloud computer); `upload_to_cloud_computer` is the upload both share with
CopyToCloudComputer's file from the user's computer. A copy of a file Atlas reaches is private
preparation inside Atlas, in chat or a routine's run, with no card. The server's own copy of a
file the user sent stays the master."""

import hashlib
import json

from atlas import home_paths
from atlas.connections import file_sources
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.integrations.cloud_computer_files import upload_pieces
from atlas.store.published_files import normal_path
from atlas.store.task_folders import numbered
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.file_shape import file_bytes
from atlas.tools.folders import plain
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error

# The most Atlas puts onto the cloud computer at once.
MOST_UPLOADED = 100 * 1024 * 1024
# Where uploads go: the home folder's one uploads folder, which every task reaches.
UPLOADS = home_paths.shown(home_paths.UPLOADS)
# Names tried before giving up: name.pdf, name (1).pdf, … name (19).pdf.
_MOST_NAMES = 20


async def copy_reachable_file(
    named: JsonObject, context: ToolContext, *, at: str | None = None
) -> str:
    """The file `named` names in the file shape copied onto the cloud computer, into `~/uploads/`
    or exactly at `at` when given: the tool's result."""
    if context.cloud_computer is None:
        return tool_error("This profile has no cloud computer to copy the file onto.")
    try:
        found = await file_bytes(named, context, most_bytes=MOST_UPLOADED)
        path = await upload_to_cloud_computer(context, found.name, found.content, at=at)
    except file_sources.Refused as refused:
        return tool_error(str(refused))
    except Stopped:
        return tool_error(STOPPED)
    except CloudComputerError as error:
        return tool_error(str(error))
    message = (
        f"Copied {found.name} to {path} on the cloud computer: Shell, Read and"
        " AttachFileToElement take it by that path, and every tool that takes a file takes it as"
        " {path}."
    )
    result = {
        "name": found.name,
        "path": path,
        "size": len(found.content),
        "digest": hashlib.sha256(found.content).hexdigest(),
        "message": message,
    }
    return json.dumps(result, ensure_ascii=False)


async def upload_to_cloud_computer(
    context: ToolContext, name: str, content: bytes, *, at: str | None = None
) -> str:
    """`content` onto the cloud computer as `name` in `~/uploads/`, never over a file there
    (`name (1)`, … when that is taken), or exactly at the path `at` (`~/…`, or in the task's
    folder) when given: the path, or a legacy work path while the computer runs the older
    release. Raises CloudComputerError and Stopped."""
    name = _one_name(name)
    stem, dot, extension = name.rpartition(".") if "." in name[1:] else (name, "", "")

    async def upload(computer: CloudComputer, asker: Asker) -> str:
        if at is not None:
            place = plain(normal_path(at))
            if not place or ".." in place.split("/"):
                raise CloudComputerError(f"{at} isn't a place on the cloud computer.")
            await upload_pieces(place, content, lambda body: computer.files("upload", body, asker))
            return place
        folder = UPLOADS if computer.has_home_folder else "work"
        for n in range(_MOST_NAMES):
            path = f"{folder}/{numbered(stem, n)}{dot}{extension}"
            try:
                await upload_pieces(
                    path, content, lambda body: computer.files("upload", body, asker)
                )
                return path
            except CloudComputerError as error:
                # The service's name-collision refusal carries no code.
                if "already there" not in str(error):
                    raise
        raise CloudComputerError(
            f"{folder}/ already holds {name} and {_MOST_NAMES - 1} copies of it."
        )

    return await ask_cloud_computer(context, upload)


def _one_name(name: str) -> str:
    """`name` as one file's name in a folder: a Drive file's name may hold a slash."""
    named = name.replace("/", "-").replace("\\", "-").strip()
    return named if named.strip(".") else "file"


# DownloadFile's sources, Grok Bot's split: a file in a connected drive, email or Slack.
_CONNECTED = ("file_id", "message_id", "attachment_id", "account")


async def download_file(args: JsonObject, context: ToolContext) -> str:
    """DownloadFile: a file in the user's connected apps copied onto the cloud computer."""
    if not args.get("file_id") and not args.get("message_id"):
        return tool_error(
            "Name a Drive, OneDrive or Slack file by file_id, or an email's attachment by"
            " message_id and attachment_id. A file the user sent or one Atlas made is copied with"
            " CopyToCloudComputer's from."
        )
    return await copy_reachable_file(
        {key: value for key, value in args.items() if key in _CONNECTED}, context
    )


register(
    "DownloadFile",
    {
        "description": (
            "Fetch a file from the user's Google Drive, OneDrive or SharePoint, an email's"
            " attachment in Gmail or Outlook, or a file posted in Slack onto your cloud computer"
            " (a chat's go into ~/uploads/), up to 100 MB, when code has to run on it or a web"
            " page needs it uploaded. Not for URLs (WebFetch) or files already on the cloud"
            " computer. Name a drive or Slack file by file_id, with its account when more than"
            " one could hold it, or an attachment by message_id and attachment_id from"
            " ReadEmailThread. A name already there gets a number. Editing, attaching and"
            " saving a file need no copy: those tools take the file itself. Returns the file's"
            " path on the cloud computer, which Shell, Read and AttachFileToElement take."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                **{key: file_sources.SHAPE["properties"][key] for key in _CONNECTED},
                "attachment_id": {
                    "type": "string",
                    "description": "With message_id: the attachment's id, from ReadEmailThread.",
                },
            },
        },
    },
    download_file,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("copy", "a file to the cloud computer"),
    effects=Effects(acts=True),
)
