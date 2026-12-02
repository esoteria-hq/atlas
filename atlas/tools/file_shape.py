"""A file a tool's arguments name in the file shape (`file_sources.SHAPE`): the shape an argument
gives (`named`) and how its card's line says it (`said`), who asks for it (`asking`: the run's
connections, session and task), the files an argument names pinned for a card (`pinned`), and a
file's bytes for a tool's private work (`file_bytes`): through file sources, except that a file
on the cloud computer alone is read as the run's other cloud computer reads are, with the task's
projects and ended by Stop."""

import hashlib
from pathlib import PurePosixPath
from typing import cast

from atlas.connections import file_sources
from atlas.connections.files import FileContent
from atlas.connections.reach import Reach
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.tools.cloud_computer_asks import ask_whole_cloud_computer, or_stop
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext


def named(given: object) -> JsonObject | None:
    """The file shape an argument gives: an object as it is, or a cloud computer path as text
    (how calls and cards made before the file shape named a file); None when it gives neither."""
    if isinstance(given, dict):
        return cast(JsonObject, given)
    if isinstance(given, str) and given.strip():
        return {"path": given.strip()}
    return None


# How a card line says where a file comes from, by the way the file shape names it.
_SOURCES = {
    "message_file_id": "A file you sent",
    "published_id": "A file Atlas made",
    "file_id": "A file in your drive or Slack",
    "message_id": "An email's attachment",
}


def said(given: object) -> str | None:
    """Where a file named in the file shape comes from, as its card's line says it: a cloud
    computer path as it is, any other way in words; None when it names no one file."""
    shape = named(given)
    way = file_sources.way_of(shape) if shape else None
    if shape is None or way is None:
        return None
    return str(shape["path"]).strip() if way == "path" else _SOURCES[way]


def asking(context: ToolContext, near: Reach | None = None) -> file_sources.Asking:
    """Who names a file in this run; `near` is the connection the file is for (an email's account,
    a Slack message's workspace), which a file in one of several is looked for in first."""
    task = context.task
    return file_sources.Asking(
        using(context),
        context.session_id,
        task.id if task else None,
        task.epoch if task else None,
        near=near,
    )


async def pinned(
    context: ToolContext, given: list[object], near: Reach | None = None
) -> list[JsonObject]:
    """Each file `given` names, pinned by file sources as a card will name it, a file in one of
    several connections looked for in `near` first. Raises file_sources.Refused, before any
    card, for one that can't be named."""
    asked = asking(context, near)
    shapes = [cast(JsonObject, each) if isinstance(each, dict) else {} for each in given]
    return [await file_sources.pin(shape, asked) for shape in shapes]


async def file_bytes(
    shape: JsonObject, context: ToolContext, *, most_bytes: int | None = None
) -> FileContent:
    """The file `shape` names and its bytes, read now; with `most_bytes`, a larger file is refused
    (before it is read, where its size is known first). An `expected_digest` beside the shape
    must match. Raises file_sources.Refused in the model's words, and Stopped."""
    if file_sources.way_of(shape) == "path":
        path = str(shape["path"]).strip()
        found = await _cloud_computer_file(path, shape.get("expected_digest"), context)
        file_sources.within(found.name, len(found.content), most_bytes)
    else:
        asked = file_sources.bytes_now(shape, asking(context), most_bytes=most_bytes)
        found = await or_stop(context, asked)
    expected = shape.get("expected_digest")
    if expected and hashlib.sha256(found.content).hexdigest() != expected:
        raise file_sources.Refused(f"{found.name} has changed since that version of it.")
    return found


async def _cloud_computer_file(
    path: str, expected_digest: object, context: ToolContext
) -> FileContent:
    if whole_cloud_computer(context.cloud_computer) is None:
        raise file_sources.Refused(
            f"This profile has no cloud computer, so there is no file at {path}."
        )
    digest = expected_digest if isinstance(expected_digest, str) and expected_digest else None
    try:
        content = await ask_whole_cloud_computer(
            context, lambda computer, asker: computer.read_file(path, digest, asker=asker)
        )
    except CloudComputerError as error:
        raise file_sources.Refused(str(error)) from error
    name = PurePosixPath(path).name
    return FileContent(name, file_sources.guessed(name), content)
