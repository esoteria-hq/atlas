"""What a launch or a follow-up of a coding job hands its coding agent (`CodingAgent`'s `images`
and `files`, Grok Bot's CloudAgent's): a file on the cloud computer by its path, as Grok Bot's take
a file on its box; and a file the user sent in the chat, one Atlas made or any other the file shape
names, copied into the cloud computer's `~/uploads/` first, since Grok Bot's chat files are on its
box already, in its own attachments folder. The cloud computer checks each against Grok Bot's
limits and puts it in the job's repository (its `coding_files.py`). For a job on the user's Mac
each is read here and checked against the same limits (`for_the_mac`), and its bytes go with the
start or follow-up over the device line, which carries at most 16 MiB in one ask; the desktop puts
it in the job's repository there as the cloud computer does."""

import base64
from pathlib import PurePosixPath
from typing import cast

from atlas.connections import file_sources
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_coding import Attachments
from atlas.tools.cloud_computer_asks import STOPPED, Stopped
from atlas.tools.cloud_computer_copies import upload_to_cloud_computer
from atlas.tools.file_shape import file_bytes
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# The most one attachment may be: Grok Bot's limit for a document, the largest it takes.
EACH_BYTES = 25_000_000
# Grok Bot's limit for a video, as the cloud computer checks it (coding_files.py).
_VIDEO_BYTES = 15_000_000
# The most all of one launch's or follow-up's attachments may be for the user's Mac: one ask over
# the device line is at most 16 MiB, and base64 makes the bytes a third larger.
MAC_CALL_BYTES = 12_000_000
_IMAGES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})
_VIDEOS = frozenset({".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi"})
# Documents taken whatever their bytes; any other file only when it is text.
_DOCUMENTS = frozenset(
    {
        *(".pdf", ".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html"),
        *(".zip", ".tar", ".gz", ".tgz", ".docx", ".xlsx", ".pptx", ".log", ".patch", ".diff"),
        *_IMAGES,
    }
)

# An attachment as the call names it: a path on the cloud computer, or a file in the file shape.
type Named = str | JsonObject

_NOT_A_FILE = (
    "Each of `{key}` is a file on the cloud computer (an absolute path or file:// URL under"
    " /data/home, or ~/…), or a file Atlas reaches: {{message_file_id}} a file the user sent in"
    " this chat, {{published_id}} a file Atlas made. Download a web image to a file first."
)


def named(args: JsonObject) -> tuple[list[Named], list[Named]] | str:
    """The `images` and `files` the call names, each a cloud computer path or a file shape; else
    the error the model reads."""
    found: dict[str, list[Named]] = {}
    for key in ("images", "files"):
        given: object = args.get(key) or []
        if not isinstance(given, list):
            return tool_error(f"Give `{key}` as a list of files.")
        found[key] = []
        for each in cast(list[object], given):
            one = _one(each)
            if one is None:
                return tool_error(_NOT_A_FILE.format(key=key))
            found[key].append(one)
    return found["images"], found["files"]


async def handed(
    images: list[Named], files: list[Named], context: ToolContext
) -> Attachments | str:
    """The attachments as cloud computer paths, each one not there yet copied there first; else
    the error the model reads."""
    try:
        return Attachments(
            tuple([await _on_the_cloud_computer(each, context) for each in images]),
            tuple([await _on_the_cloud_computer(each, context) for each in files]),
        )
    except file_sources.Refused as refused:
        return tool_error(str(refused))
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)


async def for_the_mac(
    images: list[Named], files: list[Named], context: ToolContext
) -> list[JsonObject] | str:
    """The attachments for a job on the user's Mac (`CodingAttachment`s), each read now, a cloud
    computer path from the cloud computer, and checked against Grok Bot's limits as the cloud
    computer checks them; else the error the model reads, with nothing sent."""
    given = [(each, True) for each in images] + [(each, False) for each in files]
    attached: list[JsonObject] = []
    total = 0
    try:
        for each, image in given:
            shape: JsonObject = {"path": each} if isinstance(each, str) else each
            found = await file_bytes(shape, context, most_bytes=EACH_BYTES)
            if (refused := _refused(found.name, found.content, image=image)) is not None:
                return tool_error(refused)
            total += len(found.content)
            data = base64.b64encode(found.content).decode()
            attached.append({"name": found.name, "data": data, "image": image})
    except file_sources.Refused as refused:
        return tool_error(str(refused))
    except Stopped:
        return tool_error(STOPPED)
    if total > MAC_CALL_BYTES:
        return tool_error(
            "These attachments are over 12 MB together, the most one start or follow-up carries"
            " to the user's Mac: hand the rest over in a follow-up."
        )
    return attached


def _refused(name: str, content: bytes, *, image: bool) -> str | None:
    """Why the cloud computer would refuse this attachment (coding_files.py), or None."""
    if name == ".env" or name.startswith(".env.") or name.endswith(".env") or name == ".envrc":
        return (
            f"{name} is a .env-style file, which usually holds secrets, so it isn't handed to a"
            " coding job."
        )
    suffix = PurePosixPath(name).suffix.lower()
    if image and suffix not in _IMAGES:
        return f"{name} isn't an image Atlas shows (png, jpeg, gif, webp): pass it in files."
    if suffix in _VIDEOS and len(content) > _VIDEO_BYTES:
        return f"{name} is over 15 MB for a video, the most one attachment may be."
    if suffix not in _DOCUMENTS and suffix not in _VIDEOS and not _text(content):
        return (
            f"{name} is a binary file of a kind a coding job isn't handed: give it a document,"
            " a text file, an image or a video."
        )
    return None


def _text(content: bytes) -> bool:
    if b"\0" in content:
        return False
    try:
        content.decode()
    except UnicodeDecodeError:
        return False
    return True


def _one(given: object) -> Named | None:
    """A path named as text, Grok Bot's {"url": "file:///…"}, or the file shape's {"path"}; any
    other way the file shape names a file, as it is; None for none of these."""
    if isinstance(given, dict):
        shape = cast(JsonObject, given)
        url = shape.get("url")
        way = file_sources.way_of(shape)
        if url is None and way is not None and way != "path":
            return shape
        given = url if url is not None else shape.get("path")
    path = given.removeprefix("file://").strip() if isinstance(given, str) else ""
    return path if path.startswith(("/", "~/")) else None


async def _on_the_cloud_computer(each: Named, context: ToolContext) -> str:
    if isinstance(each, str):
        return each
    found = await file_bytes(each, context, most_bytes=EACH_BYTES)
    return await upload_to_cloud_computer(context, found.name, found.content)
