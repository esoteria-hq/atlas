"""Observe actual browser targets, native input and existing files before checking scope."""

import json
import shlex

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.store import task_folders
from atlas.store.published_files import normal_path
from atlas.tool_names import old_names
from atlas.tools import folders
from atlas.tools.action_context import Refused
from atlas.tools.cloud_computer_asks import ask_cloud_computer, run_asker
from atlas.tools.registry import JsonObject, ToolContext

# What the model is told when an input names no look of its own, Grok Bot's way: "Take a fresh
# browser_snapshot and use a ref from it" (grok-re sand-browser-driver.mjs:1186-1193).
LOOK_FIRST = {
    "browser": (
        "That observation_id isn't from your latest look at this page. Look at the page with "
        "LocatePageTarget first, then use the observation_id it returns; for a numbered element, "
        "use its number from ReadPageElements instead."
    ),
    "desktop": (
        "That observation_id isn't from your latest screenshot of the desktop. Take a screenshot "
        "with Computer first, then use the observation_id it returns."
    ),
}
FILE_LINK_NUMBER = (
    "Use a file link's number from your latest read of the page (the N in [N]), or leave ref out "
    "to fetch the document in front."
)


class LookFirst(Refused):
    """The call can't be checked as the model sent it; the message says what to do first."""


async def inspect_action(name: str, args: JsonObject, context: ToolContext) -> JsonObject:
    """The live facts of the call's target. Raises `Refused` when the look is refused: `LookFirst`
    when the call names no target the task has seen, or the cloud computer's own refusal."""
    try:
        return await _evidence(name, args, context)
    except CloudComputerError as error:
        raise Refused(str(error)) from error


async def _evidence(name: str, args: JsonObject, context: ToolContext) -> JsonObject:
    computer, task = context.cloud_computer, context.task
    if not isinstance(computer, CloudComputer) or task is None:
        raise ValueError("No task computer is connected to inspect this action.")
    if name == "FetchPageFile":
        ref = args.get("ref")
        if ref is not None and (type(ref) is not int or ref < 1):
            raise LookFirst(FILE_LINK_NUMBER)
        return await computer.browser.resource_evidence(
            ref,
            args.get("max_bytes", 50_000_000),
            run_asker(context),
            name=args.get("name"),
        )
    if name == "AnswerPageDialog":
        return await computer.browser.dialog_evidence(
            str(args.get("dialog_id") or ""),
            run_asker(context),
        )
    if name == "Shell":
        command = str(args.get("command") or "")
        return {
            "context": {
                "operation": "run_command",
                "command": command,
                "files_it_names": await _named_files(command, context),
            }
        }
    if name == "OpenCloudComputerApp":
        path = args.get("path")
        if args.get("app") not in {"editor", "document", "spreadsheet"} or not isinstance(
            path, str
        ):
            return {"context": {"operation": "open_app", "app": args.get("app"), "path": path}}
        path = folders.plain(path)
        info = await ask_cloud_computer(
            context, lambda client, asker: client.file_info(path, asker=asker)
        )
        return {
            "context": {
                "operation": "open_existing_file",
                "app": args.get("app"),
                "path": path,
                "file": {
                    "exists": True,
                    "name": info.name,
                    "size": info.size,
                    "digest": info.digest,
                },
            }
        }
    if name in {"Computer", "ClickPoint", "DragPoint"}:
        observed = _latest_look(context, task.id, "Computer" if name == "Computer" else None)
        if observed.get("observation_id") != args.get("observation_id"):
            raise LookFirst(LOOK_FIRST["desktop" if name == "Computer" else "browser"])
        if name == "Computer":
            return {"context": observed}
        keys = (
            ("observation_id", "path", "duration")
            if name == "DragPoint"
            else ("observation_id", "x", "y", "mode", "modifiers", "hold_ms")
        )
        evidence = await computer.browser_pixels(
            "gesture-evidence" if name == "DragPoint" else "pixel-evidence",
            {key: args[key] for key in keys if key in args},
            run_asker(context),
        )
        evidence["context"]["observation"] = observed
        return evidence
    return await computer.action_evidence(
        run_asker(context),
        args.get("ref"),
        target=args.get("onto") if name == "DragElement" else None,
        key=args.get("key") if name == "PressKey" else None,
        text=args.get("text") if name == "TypeIntoElement" else None,
    )


def _latest_look(context: ToolContext, task_id: str, screen: str | None) -> JsonObject:
    """What the task's latest completed look returned: a `Computer` screenshot (`screen`), whose
    inputs share its name, so only a look's output holds an observation_id; else a
    `LocatePageTarget`. A step stored before its tool was renamed counts under its name then."""
    look = screen or "LocatePageTarget"
    names = (look, *old_names(look))
    marks = ", ".join("?" for _ in names)
    only_looks = (
        " AND CASE WHEN json_valid(output) THEN json_extract(output, '$.observation_id') END"
        " IS NOT NULL"
        if screen
        else ""
    )
    row = context.database.execute(
        f"SELECT output FROM task_steps WHERE task_id=? AND name IN ({marks}) "
        f"AND status='completed'{only_looks} ORDER BY rowid DESC LIMIT 1",
        (task_id, *names),
    ).fetchone()
    return json.loads(row[0]) if row else {}


# What of a file the check reads with the command that runs it, and how much in all.
_FILE_BYTES = 256 * 1024
_FILE_CHARS = 16000
_ALL_CHARS = 32000


async def _named_files(command: str, context: ToolContext) -> list[JsonObject]:
    """The task's files a command names, as they are now: the script it runs, the data it
    reads. A check can then judge what the command does instead of asking Atlas to read the
    script again. Commands start in the task folder (`report.py` is `~/chats/<name>/report.py`),
    or in work/ for a task with no folder in the home folder (`report.py` is work/report.py)."""
    try:
        words = shlex.split(command, comments=True)
    except ValueError:
        words = command.split()
    paths = dict.fromkeys(
        folders.plain(word)
        for word in words
        if not word.startswith("-") and "://" not in word and ("." in word or "/" in word)
    )
    folder = task_folders.folder_of(context.database, context.session_id, now=context.clock())
    named: list[JsonObject] = []
    left = _ALL_CHARS
    for path in list(paths)[:6]:
        path = normal_path(path, folder=folder)
        try:
            info = await ask_cloud_computer(
                context, lambda client, asker, path=path: client.file_info(path, asker=asker)
            )
            if info.size > _FILE_BYTES:
                named.append({"path": path, "size": info.size, "shown": False})
                continue
            content = await ask_cloud_computer(
                context,
                lambda client, asker, path=path, digest=info.digest: client.read_file(
                    path, digest, asker=asker
                ),
            )
        except (CloudComputerError, ValueError):
            continue  # not one of the task's files: a program, a flag, a URL
        try:
            text = content.decode()
        except UnicodeDecodeError:
            named.append({"path": path, "size": info.size, "shown": False})
            continue
        shown = text[: min(_FILE_CHARS, left)]
        left -= len(shown)
        named.append({"path": path, "content": shown, "complete": len(shown) == len(text)})
    return named
