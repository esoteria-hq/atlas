"""Publish cloud files named by a finished answer through the ordinary artifact tool checks."""

import json
import re

from atlas.harness.media_lines import media_paths
from atlas.home_paths import task_digest
from atlas.store import home_moves, published_files, task_folders
from atlas.tools.registry import ToolContext, dispatch


async def publish_named(context: ToolContext, answer: str) -> None:
    """Publish each MEDIA path once for this task through the normal scope checks."""
    task = context.task
    if task is None:
        return
    published = {
        published_files.normal_path(file.source_path)
        for file in published_files.list_files(context.database, session_id=task.session_id)
        if file.task_id == task.id and file.source_path
    }
    loose = [loose_name(path) for path in published]
    folder = task_folders.folder_if_named(context.database, task.session_id, now=context.clock())
    digest = task_digest(task.id)
    moved = home_moves.moved_folders(context.database)
    for path in media_paths(answer, task_digest=digest, folder=folder, moved_folders=moved):
        # A name retyped but for case and separators is the one file it fits, as the desktop's
        # card shows it (session-files.ts, namedFile).
        if path not in published and loose.count(loose_name(path)) != 1:
            await dispatch(
                "PublishFile",
                json.dumps({"path": path}),
                context,
                offered=("PublishFile",),
            )


def loose_name(path: str) -> str:
    """A path's folder, then its file name without case or separators, then its extension."""
    folder, _, name = path.rpartition("/")
    stem, dot, extension = name.rpartition(".")
    if not stem:
        stem, dot, extension = name, "", ""
    squeezed = re.sub(r"[\s_.-]+", "", stem.lower())
    return f"{folder}/{squeezed}{dot}{extension.lower()}"
