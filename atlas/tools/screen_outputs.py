"""Requested Screen deliverables become retained files; observations stay transient."""

import asyncio
import base64
import hashlib
import json
import re
from dataclasses import asdict, replace
from typing import cast

from atlas.browsing_place import where_atlas_browses
from atlas.config import cloud_capabilities
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    NoAnswer,
    cloud_computer_configured,
)
from atlas.published_results import publish_cloud_file
from atlas.store import published_files, tasks
from atlas.tools.arguments import count, text
from atlas.tools.cloud_computer_asks import (
    NO_CLOUD_COMPUTER,
    Stopped,
    ask_cloud_computer,
    computer_client,
    or_stop,
)
from atlas.tools.registry import (
    Effects,
    FinishedCall,
    InARun,
    JsonObject,
    ToolContext,
    register,
    tool_error,
)


async def _publish(answer: JsonObject, context: ToolContext) -> str:
    if not answer.get("path") or not answer.get("digest") or context.task is None:
        return tool_error(str(answer.get("detail") or "No verified Screen frames were saved."))
    computer = computer_client(context)
    assert computer is not None
    current = tasks.find(context.database, context.task.id)
    if current is None:
        return tool_error("This task was deleted before capture publication.")
    owner = tasks.browser_owner(context.database, current)
    file = await publish_cloud_file(
        context.database,
        computer,
        current,
        str(answer["path"]),
        str(answer["digest"]),
        context.clock().timestamp(),
        source_task_id=owner.id,
        source_epoch=cast(int | None, answer.get("epoch", owner.epoch)),
    )
    return json.dumps(
        {
            "file": asdict(file),
            "retained": {"published_id": file.id, "expected_digest": file.digest},
            **({"capture_type": answer["capture_type"]} if "capture_type" in answer else {}),
            "partial": answer.get("partial", False),
            "message": answer.get("detail")
            or (
                f"Published {file.name} (attach file.id {file.id} in SendToUser to show it "
                "inline in chat)."
            ),
        }
    )


NO_SCREEN = (
    "This Atlas has no cloud computer, so there is no Screen to capture. "
    "Answer from the user's connected apps, the web and what they send you instead."
)


_NON_SLUG = re.compile(r"[^a-z0-9]+")


def _screenshot_name(title: str | None) -> str:
    slug = _NON_SLUG.sub("-", (title or "").lower()).strip("-")[:48].rstrip("-")
    return f"{slug}-screenshot.jpg" if slug else "page-screenshot.jpg"


async def _atlas_chrome_screenshot(context: ToolContext) -> str:
    if context.task is None:
        return tool_error("This task was deleted before capture publication.")
    try:
        picture = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.picture(asker)
        )
        raw = base64.b64decode(picture.jpeg)
        file = published_files.publish(
            context.database,
            task_id=context.task.id,
            session_id=context.session_id,
            name=_screenshot_name(picture.title),
            content=raw,
            digest=hashlib.sha256(raw).hexdigest(),
            now=context.clock().timestamp(),
        )
    except (CloudComputerError, Stopped, ValueError, OSError) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            "file": asdict(file),
            "retained": {"published_id": file.id, "expected_digest": file.digest},
            "capture_type": "viewport_screenshot",
            "partial": False,
            "message": (
                f"Published {file.name} from Atlas's browser "
                f"(attach file.id {file.id} in SendToUser to show it inline in chat)."
            ),
        }
    )


async def screenshot(args: JsonObject, context: ToolContext) -> str:
    if computer_client(context) is None:
        return tool_error(NO_SCREEN)
    if not cloud_computer_configured():
        if where_atlas_browses() == "atlas_chrome":
            return await _atlas_chrome_screenshot(context)
        return tool_error(NO_SCREEN)
    whole_page = args.get("whole_page") is True
    try:
        answer = await ask_cloud_computer(
            context,
            lambda computer, asker: computer.computer(
                "screenshot", {"whole_page": whole_page}, asker
            ),
        )
        answer["capture_type"] = "full_page_screenshot" if whole_page else "viewport_screenshot"
        if args.get("publish") is False:
            path = str(answer.get("path") or "")
            if not path:
                return tool_error(str(answer.get("detail") or "No picture was saved."))
            return json.dumps(
                {
                    "path": path,
                    "message": f"Saved the picture on the cloud computer at {path} (in the "
                    f"terminal, ../{path}); it isn't published.",
                }
            )
        return await _publish(answer, context)
    except (CloudComputerError, Stopped, ValueError, OSError) as error:
        return tool_error(str(error))


async def page_pdf(args: JsonObject, context: ToolContext) -> str:
    """The page in front printed to a PDF (browser-use's save_as_pdf), published, or kept on the
    computer for further work with publish: false."""
    try:
        answer = await ask_cloud_computer(
            context,
            lambda computer, asker: computer.computer(
                "page-pdf", {"landscape": args.get("landscape") is True}, asker
            ),
        )
        if args.get("publish") is False:
            path = str(answer.get("path") or "")
            return json.dumps(
                {
                    "path": path,
                    "message": f"Saved the page as a PDF on the cloud computer at {path} (in the "
                    f"terminal, ../{path}); it isn't published.",
                }
            )
        return await _publish(answer, context)
    except (CloudComputerError, Stopped, ValueError, OSError) as error:
        return tool_error(str(error))


async def record(args: JsonObject, context: ToolContext) -> str:
    if context.task is None:
        return tool_error("Choose an active task to record.")
    computer = computer_client(context)
    if computer is None:
        return tool_error(NO_CLOUD_COMPUTER)
    identity = hashlib.sha256(f"{context.task.id}\0{context.tool_call_id}".encode()).hexdigest()
    seconds = count(args, "seconds", 10, at_most=cloud_capabilities().recording_seconds)
    try:
        answer = await ask_cloud_computer(
            context,
            lambda client, asker: client.computer(
                "record", {"recording_id": identity, "seconds": seconds}, asker
            ),
        )
        return await _collect(answer, context, identity)
    except (Stopped, asyncio.CancelledError):
        return await _finalize(computer, context, identity)
    except NoAnswer as error:
        return tool_error(
            str(error), uncertain=True, task_id=context.task.id, recording_id=identity
        )
    except (CloudComputerError, ValueError, OSError) as error:
        return tool_error(str(error))


async def _collect(answer: JsonObject, context: ToolContext, identity: str) -> str:
    assert context.task is not None
    computer = computer_client(context)
    assert computer is not None
    owner = tasks.browser_owner(context.database, context.task)
    while answer["status"] == "running":
        await or_stop(context, asyncio.sleep(0.5))  # noqa: TID251 - polls the cloud computer's running command
        answer = await or_stop(
            context,
            computer.recordings.retained(
                owner.id,
                owner.epoch,
                identity,
                session_id=owner.session_id,
            ),
        )
    if answer["status"] == "paused":
        return json.dumps(
            {
                "status": "paused",
                "task_id": context.task.id,
                "recording_id": identity,
                "message": "Recording paused for protected control. Ask the user to Hand back, "
                "then use PublishScreenRecording to resume and collect the saved result.",
            }
        )
    return await _publish(answer, context)


async def _finalize(computer: CloudComputer, context: ToolContext, identity: str) -> str:
    async def finish() -> str:
        assert context.task is not None
        owner = tasks.browser_owner(context.database, context.task)
        answer = await computer.recordings.retained(
            owner.id,
            owner.epoch,
            identity,
            session_id=owner.session_id,
            stop=True,
        )
        return await _publish(answer, context)

    try:
        return await asyncio.shield(finish())
    except (CloudComputerError, ValueError, OSError):
        return tool_error("Recording stopped. Saved cloud frames remain pending publication.")


async def recover(args: JsonObject, context: ToolContext) -> str:
    source = tasks.find(context.database, text(args, "task_id") or "")
    if source is None or source.superseded:
        return tool_error("Choose a retained capture task.")
    computer = computer_client(context)
    if computer is None:
        return tool_error("This profile has no cloud computer.")
    identity: str | None = None
    try:
        call_id = text(args, "call_id")
        steps = [
            step
            for step in tasks.steps(context.database, source.id)
            if step["name"] == "RecordScreen" and (call_id is None or step["call_id"] == call_id)
        ]
        if len(steps) != 1:
            raise ValueError("Choose the recording call_id shown in this task's steps.")
        identity = hashlib.sha256(f"{source.id}\0{steps[0]['call_id']}".encode()).hexdigest()
        can_resume = (
            context.task is not None
            and context.task.id == source.id
            and tasks.owned(context.database, context.task, now=context.clock().timestamp())
        )
        owner = tasks.browser_owner(context.database, source)
        answer = await computer.recordings.recover(
            owner.id,
            identity,
            session_id=owner.session_id,
            stop=not can_resume,
        )
        if can_resume and answer["status"] == "paused":
            answer = await ask_cloud_computer(
                context,
                lambda client, asker: client.computer(
                    "record/resume", {"recording_id": identity}, asker
                ),
            )
        return await _collect(answer, replace(context, task=source), identity)
    except (Stopped, asyncio.CancelledError):
        if identity is None:
            return tool_error("Recovery stopped before identifying its saved capture.")
        return await _finalize(computer, replace(context, task=source), identity)
    except (CloudComputerError, ValueError, OSError, KeyError) as error:
        return tool_error(str(error))


def _paused(call: FinishedCall) -> bool:
    return call.ok and call.result.get("status") == "paused"


register(
    "PublishScreenRecording",
    {
        "description": "Recover and publish a requested recording after interruption. "
        "Use its task_id and optional call_id from the task steps. Resumes existing paused "
        "capture only in its freshly admitted source task. Not for a new recording "
        "(RecordScreen). Returns the published video with its published_id and whether it is "
        "partial, or that it is paused again until Hand back.",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "The id of the task whose recording stopped. Required.",
                },
                "call_id": {
                    "type": "string",
                    "description": "The RecordScreen step's call_id, when the task recorded more "
                    "than once; its latest recording unless set.",
                },
            },
            "required": ["task_id"],
        },
    },
    recover,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    makes_file=True,
    ends_run=_paused,
    namespace="cloud-computer",
    step=("recover", "a screen recording"),
    effects=Effects(scope_checked=True),
    waits_on="sign-in",
    in_a_run=InARun(honest_waiting=True),
    screen="recording",
)


register(
    "Screenshot",
    {
        "description": (
            "Capture the current screen of the cloud computer or Atlas's browser without "
            "interacting with it. This tool is read-only. To click, type, scroll, wait, or "
            "otherwise drive the desktop, delegate the task to a computerUse Subagent. The "
            "screenshot is published as a retained image that can be shown inline in chat by "
            "attaching its file.id in SendToUser; publish: false keeps it on the cloud computer "
            "instead and answers its path. Protected login and unverifiable windows refuse "
            "capture. Do not use for transient vision observations. Prefer the readable current "
            "viewport; use whole_page only when requested or needed as an additional archive. A "
            "screenshot is not a website's native export: use the site's export and verify its "
            "bytes/pixels when the user requests an exported diagram or image. Returns the "
            "published picture with its published_id, or with publish: false its path."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "whole_page": {
                    "type": "boolean",
                    "description": "The whole web page in front of the browser, all the way "
                    "down, instead of what the Screen shows (a full-page screenshot).",
                },
                "publish": {
                    "type": "boolean",
                    "description": "false to keep the picture on the cloud computer for further "
                    "work (several pages into one PDF) instead of publishing it; answers its "
                    "path.",
                },
            },
            "required": [],
        },
    },
    screenshot,
    device="cloud computer",
    makes_file=True,
    namespace="cloud-computer",
    step=("take", "a picture of the cloud computer's screen"),
    effects=Effects(scope_checked=True),
    screen="screenshot",
)

register(
    "SavePageAsPdf",
    {
        "description": (
            "Save the web page in front of the browser as a PDF, as the browser's Print to PDF "
            "does (all of it, with its links and the address and page numbers in the margins), "
            "and publish it as a download. publish: false keeps it on the cloud computer for "
            "further work instead. Not for a website's own export or download: use its Export "
            "control or FetchPageFile. Returns the published PDF with its published_id, or with "
            "publish: false its path."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "landscape": {"type": "boolean", "description": "Print it sideways."},
                "publish": {
                    "type": "boolean",
                    "description": "false to keep the PDF on the cloud computer, not publish it.",
                },
            },
            "required": [],
        },
    },
    page_pdf,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    makes_file=True,
    namespace="cloud-computer",
    step=("save", "the page as a PDF"),
    effects=Effects(scope_checked=True),
    screen="browser",
)

register(
    "RecordScreen",
    {
        "description": (
            "Record a requested short silent demo of the task's Screen and pu"
            "blish the video. At most 120 seconds, every frame guarded. Login"
            "/Take over pauses capture until safe Hand back; Stop retains a safe partial. "
            "Not for a still picture (Screenshot) or to finish an interrupted recording "
            "(PublishScreenRecording). Returns the published video with its published_id and "
            "whether it is partial, or that it paused for Take over."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "seconds": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 120,
                    "description": "How long to record, in seconds: 10 unless set.",
                }
            },
            "required": [],
        },
    },
    record,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    makes_file=True,
    ends_run=_paused,
    namespace="cloud-computer",
    step=("record", "the cloud computer's screen"),
    effects=Effects(scope_checked=True),
    waits_on="sign-in",
    in_a_run=InARun(honest_waiting=True),
    screen="recording",
)
