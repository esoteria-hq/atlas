"""The tools that start and steer Subagents, run by the engine-owned task executor
(`harness.delegation`). `Task` offers each run the types its toolset may start
(`subagent_types.offered_in`)."""

import asyncio
import base64
import json
import mimetypes
from collections.abc import Mapping
from dataclasses import replace
from pathlib import PurePosixPath
from typing import cast

import httpx

from atlas.connections.file_sources import SHAPE, Refused
from atlas.integrations import video_links
from atlas.pictures import Unreadable, prepared
from atlas.store import message_files, task_inputs, tasks, video_answers
from atlas.store.db import transaction
from atlas.store.message_files import MessageFile
from atlas.tools import video_parts
from atlas.tools.file_shape import file_bytes, named
from atlas.tools.mac_file_bytes import mac_file_bytes
from atlas.tools.message_files import transcript
from atlas.tools.registry import (
    COUNTED_AS_A_REPORT,
    ONLY_READS,
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    StatusKind,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.subagent_types import (
    MEDIA,
    MOST_ATTACHED_BYTES,
    OFFERED_TYPES,
    ON_THE_CLOUD_COMPUTER,
    SubagentType,
    offered_in,
)


async def _invoke(name: str, args: JsonObject, context: ToolContext) -> str:
    if context.delegate is None:
        return tool_error("Delegation is unavailable outside a task execution.")
    videos: list[MessageFile] = []
    linked: tuple[list[JsonObject], list[MessageFile]] = ([], [])
    # What the user asked, kept with each video before its transcript is added to the prompt.
    question = str(args.get("prompt") or "")
    if name == "Task" and isinstance(args.get("video_url"), str):
        found = await _from_link(str(args["video_url"]), context)
        if isinstance(found, str):
            return tool_error(found)
        linked = found
    attached = args.get("file_attachments")
    if name == "Task" and (attached or linked[0]):
        media = await _attached(attached, context) if attached else []
        if isinstance(media, str):
            return tool_error(media)
        media = [*media, *linked[0]]
        args = {
            **{key: value for key, value in args.items() if key != "video_url"},
            MEDIA: media,
        }
        videos = [
            *_sent_videos(attached, context),
            *linked[1],
            *_kept_videos(media, context),
        ]
        args = {**args, MEDIA: [_without_kept(each) for each in media]}
        if args.get("subagent_type") == "watchVideo" and len(media) == 1 and video_parts.cuts():
            media_type = str(media[0]["media_type"])
            if _is_video_file(media_type):
                content = base64.b64decode(str(media[0]["data"]))
                try:
                    cut = await asyncio.to_thread(
                        video_parts.parts,
                        content,
                        _ending(media_type),
                        most_bytes=MOST_ATTACHED_BYTES,
                    )
                except ValueError as error:
                    return tool_error(str(error))
                if len(cut) > 1 or len(content) > MOST_ATTACHED_BYTES:
                    return await _watched_in_parts(args, cut, media_type, videos, context)
        if any(
            len(base64.b64decode(str(each["data"]))) > MOST_ATTACHED_BYTES
            for each in media
            if _is_video_file(str(each["media_type"]))
        ):
            return tool_error(
                "This video exceeds the model's inline limit. Watch one video at a time with"
                " ffmpeg available to split it."
            )
        heard = await _heard(videos, context)
        if heard:
            args = {**args, "prompt": f"{question}\n\n{heard}"}
    args = {key: value for key, value in args.items() if key != "at"}
    started = await context.delegate(name, args, context)
    _keep_asked(started, videos, question, context)
    return started


def _is_video_file(media_type: str) -> bool:
    """Whether the watchVideo Subagent's media is a video's bytes, which ffmpeg can cut; a YouTube
    link travels as the link itself."""
    return media_type.startswith("video/") and media_type != video_links.YOUTUBE


def _ending(media_type: str) -> str:
    """The ending ffmpeg reads and writes a video of `media_type` with, so each part keeps the
    whole's container and the media type it is sent with."""
    kind = message_files.kind_of("", media_type)
    endings = [end for end, kept in kind.endings.items() if kept == media_type] if kind else []
    return endings[0] if endings else mimetypes.guess_extension(media_type) or ".mp4"


async def _from_link(
    url: str, context: ToolContext
) -> tuple[list[JsonObject], list[MessageFile]] | str:
    """A pasted video link as the watchVideo Subagent takes it: a public YouTube link as the
    link itself, with no download; a link to a video file downloaded once and kept in the chat
    like a file the user sent; any other page refused, saying how the cloud computer gets it."""
    kind = video_links.kind_of(url)
    if kind == "youtube":
        return [{"media_type": video_links.YOUTUBE, "data": url}], []
    if kind == "page":
        return (
            "That link is a page, not a video file or a YouTube link. Start a computerUse "
            "Subagent to open it on the cloud computer and download the video if the page offers "
            "a download, then attach its path. With no download, read the page's transcript "
            "instead and say the answer comes from it. A page that needs a sign-in hands the user "
            "Take over."
        )
    try:
        name, media_type, content = await video_links.download(url, message_files.MAX_VIDEO_BYTES)
    except (ValueError, httpx.HTTPError) as error:
        return f"Atlas couldn't download the video at {url}: {error}"
    with transaction(context.database):
        file = message_files.kept_download(
            context.database,
            context.session_id,
            name,
            media_type,
            content,
            now=context.clock().timestamp(),
        )
    return [{"media_type": media_type, "data": base64.b64encode(content).decode()}], [file]


async def _watched_in_parts(
    args: JsonObject,
    cut: list[video_parts.Part],
    media_type: str,
    videos: list[MessageFile],
    context: ToolContext,
) -> str:
    """A long video watched part by part, each part a watchVideo Subagent waited for with the part
    of the transcript it covers, its times moved to times in the whole video; with `at`, only the
    part that holds that moment."""
    assert context.delegate is not None
    heard = [
        each
        for each in [await transcript(video, context) for video in videos[:1]]
        if not isinstance(each, str)
    ]
    whole = heard[0].text if heard else ""
    at = video_parts.seconds_of(str(args.get("at") or ""))
    chosen = [part for part in cut if at is None or part.starts <= at < part.ends] or cut[-1:]
    watched: list[JsonObject] = []
    for part in chosen:
        number = cut.index(part) + 1
        # The part's lines, their times moved to times in the part, as the part gives its own.
        said = video_parts.shifted(
            video_parts.transcript_between(whole, part.starts, part.ends), -part.starts
        )
        prompt = (
            f"{args.get('prompt') or ''}\n\nThis is part {number} of {len(cut)} of the video: it "
            f"starts at {video_parts.clock(part.starts)} and ends at "
            f"{video_parts.clock(part.ends)} in the whole video. Give times as times in this part."
            + (f"\n\nThis part's sound, heard separately:\n{said}" if said else "")
        )
        part_args: JsonObject = {
            **{key: value for key, value in args.items() if key not in {"at", "resume"}},
            MEDIA: [{"media_type": media_type, "data": base64.b64encode(part.content).decode()}],
            "prompt": prompt,
            "description": f"{args.get('description') or 'The video'} (part {number})",
            "run_in_background": False,
        }
        # Each part is its own Subagent, so its own call to the engine's once-only start.
        own = replace(context, tool_call_id=f"{context.tool_call_id}:part{number}")
        started = await context.delegate("Task", part_args, own)
        _keep_asked(started, videos, str(args.get("prompt") or ""), context)
        try:
            view = cast(JsonObject, json.loads(started))
        except ValueError:
            view = {"error": started}
        watched.append(
            {
                "from": video_parts.clock(part.starts),
                "to": video_parts.clock(part.ends),
                "subagent_id": view.get("subagent_id"),
                "status": view.get("status"),
                "result": video_parts.shifted(str(view.get("result") or ""), part.starts),
                **({"error": view["error"]} if "error" in view else {}),
            }
        )
    message = (
        f"Watched the video in {len(watched)} of its {len(cut)} parts; times are times in the "
        "whole video."
    )
    return json.dumps({"parts": watched, "message": message}, ensure_ascii=False)


# The chat's copy of a video from elsewhere, carried beside its media until the copy is read.
_KEPT = "_kept_copy"
# The home folder's folder of Teach recordings (the cloud computer's `teaching.SESSIONS`).
TEACH_SESSIONS = "teach-sessions"


def _mac(given: object) -> JsonObject | None:
    """An attachment naming a file on the user's Mac by its path."""
    if isinstance(given, dict) and isinstance(cast(JsonObject, given).get("mac_path"), str):
        return {"mac_path": cast(JsonObject, given)["mac_path"]}
    return None


def _kept_videos(media: list[JsonObject], context: ToolContext) -> list[MessageFile]:
    found = [
        message_files.in_session(context.database, context.session_id, str(each[_KEPT]))
        for each in media
        if _KEPT in each
    ]
    return [file for file in found if file is not None]


def _teach_recording(shape: JsonObject) -> bool:
    """Whether `shape` names a Teach recording on the cloud computer (`~/teach-sessions/…`),
    deleted once Atlas has learned from it, so the chat keeps no copy of it."""
    path = shape.get("path")
    return isinstance(path, str) and TEACH_SESSIONS in PurePosixPath(path.strip()).parts


def _without_kept(entry: JsonObject) -> JsonObject:
    return {key: value for key, value in entry.items() if key != _KEPT}


def _sent_videos(given: object, context: ToolContext) -> list[MessageFile]:
    """The videos the user sent in chat that `given` names by their message_file_id."""
    found: list[MessageFile] = []
    for each in cast(list[object], given) if isinstance(given, list) else []:
        shape = named(each)
        file_id = shape.get("message_file_id") if shape else None
        if not isinstance(file_id, str):
            continue
        file = message_files.in_session(context.database, context.session_id, file_id)
        if file is None and context.task is not None:
            file = task_inputs.readable_for_task(context.database, context.task, file_id)
        if file is not None and file.is_video:
            found.append(file)
    return found


async def _heard(videos: list[MessageFile], context: ToolContext) -> str:
    """Each sent video's sound, heard once by Deepgram and kept, for the watchVideo Subagent to
    match speakers to (.scratch/files-and-documents/issues/08-video-in-chat.md); a video it can't
    hear says so."""
    parts: list[str] = []
    for video in videos:
        heard = await transcript(video, context)
        if isinstance(heard, str):
            parts.append(f"{video.name}'s sound wasn't heard: {heard}")
        else:
            parts.append(
                f"{video.name}'s sound, heard separately (who said what, with times):\n{heard.text}"
            )
    return "\n\n".join(parts)


def _keep_asked(
    started: str, videos: list[MessageFile], question: str, context: ToolContext
) -> None:
    """Record what the watchVideo Subagent was asked about each sent video, so its answer is kept
    with the file when it finishes."""
    if not videos:
        return
    try:
        decoded: object = json.loads(started)
    except ValueError:
        return
    view = cast(dict[str, object], decoded) if isinstance(decoded, dict) else {}
    task_id = view.get("subagent_id")
    if not isinstance(task_id, str) or "error" in view:
        return
    with transaction(context.database):
        for video in videos:
            video_answers.asked(
                context.database, task_id, video.id, question, context.clock().timestamp()
            )
        child = tasks.find(context.database, task_id)
        if child is not None and child.status == "completed":
            video_answers.answered(context.database, task_id, child.result)


async def _attached(given: object, context: ToolContext) -> list[JsonObject] | str:
    """The pictures and videos `given` names in the file shape (a file the user sent in chat, one
    Atlas made, a cloud computer path, a Drive file, an email's attachment) or by a path on the
    user's Mac (`mac_path`), read now, as the Subagent's first message carries them; or why not.
    A video from anywhere but the chat is kept in the chat too, so it is heard once and what is
    answered about it is kept with it (.scratch/files-and-documents/issues/11); a Teach
    recording is not, as it is deleted once learned from."""
    listed = cast(list[object], given) if isinstance(given, list) else []
    shapes = [_mac(each) or named(each) for each in listed]
    if not shapes or any(shape is None for shape in shapes):
        return (
            "file_attachments must name each file: a file the user sent, one Atlas made, or a path."
        )
    media: list[JsonObject] = []
    for shape in cast(list[JsonObject], shapes):
        if "mac_path" in shape:
            got = await mac_file_bytes(
                context,
                str(shape["mac_path"]),
                device_id=None,
                most_bytes=message_files.MAX_VIDEO_BYTES,
            )
            if isinstance(got, str):
                return got
            found_name, content = PurePosixPath(got.path).name, got.content
        else:
            try:
                found = await file_bytes(shape, context, most_bytes=message_files.MAX_VIDEO_BYTES)
            except Refused as refused:
                return str(refused)
            found_name, content = found.name, found.content
        guessed = mimetypes.guess_type(found_name)[0] or ""
        kind = message_files.kind_of(found_name, guessed)
        video = (
            message_files.media_type_of(found_name, guessed)
            if kind and kind.word == "Video"
            else guessed
        )
        if video.startswith("video/"):
            entry: JsonObject = {"media_type": video, "data": base64.b64encode(content).decode()}
            if "message_file_id" not in shape and not _teach_recording(shape):
                with transaction(context.database):
                    kept = message_files.kept_download(
                        context.database,
                        context.session_id,
                        found_name,
                        video,
                        content,
                        now=context.clock().timestamp(),
                    )
                entry[_KEPT] = kept.id
            media.append(entry)
            continue
        if len(content) > MOST_ATTACHED_BYTES:
            return f"{found_name} exceeds the picture attachment limit."
        try:
            picture = await prepared(content)
        except Unreadable as error:
            return f"{found_name} is neither a video nor a picture Atlas can read: {error}."
        media.append({"media_type": picture.media_type, "data": picture.data})
    return media


def _schema(description: str, properties: JsonObject, required: list[str]) -> JsonObject:
    return {
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }


def _register(
    name: str,
    description: str,
    properties: JsonObject,
    required: list[str],
    *,
    step: Words,
    status: StatusKind | None = None,
    effects: Effects = ONLY_READS,
    in_a_run: InARun = COUNTED_AS_A_REPORT,
    from_others: bool | None = None,
) -> None:
    async def invoke(args: JsonObject, context: ToolContext) -> str:
        return await _invoke(name, args, context)

    register(
        name,
        _schema(description, properties, required),
        invoke,
        namespace="atlas",
        step=step,
        status=status,
        effects=effects,
        in_a_run=in_a_run,
        from_others=from_others,
    )


def _start_schema(types: Mapping[SubagentType, str], *, listed: bool = True) -> JsonObject:
    """`Task` offering `types`, each with what it is for, its words and
    arguments (readonly, video_url and at among them). Unless `listed`, the
    types are pointed to, not described: a chat describes them once, in its
    <available_subagent_types>."""
    return _schema(
        "Start a Subagent: a separate agent that works on one task and reports back to you.\n"
        "- It cannot see this conversation or the user. Its prompt must be self-contained: the "
        "goal, the context and exact values it needs, and what to report back.\n"
        "- To follow up with a Subagent that finished, pass its ID as resume; it keeps its "
        "context. Without resume, each call starts fresh.\n"
        "- Its final message comes back to you, not the user. Trust it.\n\n"
        + (
            "Available subagent_types and a quick description of what they do:\n"
            + "\n".join(f"- {name}: {text}" for name, text in types.items())
            if listed
            else "The subagent_types are listed in <available_subagent_types> in your instructions."
        )
        + "\n\nWhen a Subagent runs in the background, you will be automatically notified when it "
        "completes after you end your own turn - do NOT poll it. Continue with other work or end "
        "your turn instead. Don't mention this to the user.",
        {
            "description": {
                "type": "string",
                "description": "A short, user-friendly title for the Subagent. This appears in "
                "the UI as the Subagent's name. Make it concrete and distinct, consider recent "
                "titles to avoid reuse. For resumed Subagents which you are prompting to work on "
                "a separate task, give an updated description based on the latest work the "
                "Subagent is performing. (Do not rename if the Subagent is continuing work on the "
                "same high-level task.)",
            },
            "file_attachments": {
                "type": "array",
                "items": {
                    **SHAPE,
                    "properties": {
                        **cast(JsonObject, SHAPE["properties"]),
                        "mac_path": {
                            "type": "string",
                            "description": "A file on the user's computer, by the path"
                            " SearchComputerFiles "
                            "gave.",
                        },
                    },
                },
                "description": "Optional array of images or videos to attach to the Subagent: a "
                "file the user sent in this chat (message_file_id), one Atlas made, a path on the "
                "cloud computer or a file on the user's computer (mac_path). Files are read and "
                "attached to the Subagent's context. Use to forward relevant media to any "
                "Subagent (e.g. pass a user-attached image's message_file_id so the Subagent sees "
                "the actual image rather than a prose description). A video goes only to "
                "watchVideo or videoReview, up to 20 MB.",
            },
            "prompt": {"type": "string", "description": "The task for the Subagent to perform"},
            "resume": {
                "type": "string",
                "description": "Optional Subagent ID to resume from. If provided, sends a "
                "follow-up message to the Subagent after it has completed. Requests to a "
                "currently running Subagent fail; wait for completion before resuming, or steer "
                "it with MessageSubagent.",
            },
            "run_in_background": {
                "type": "boolean",
                "description": "Run the Subagent in the background (the default; returns its "
                "subagent_id). If this is false, you will be blocked until the Subagent "
                "completes, and one that runs past the wait still reports as a message. When "
                "true, the background Subagent will send a notification when it completes.",
            },
            "subagent_type": {
                "type": "string",
                "enum": list(types),
                "description": "Subagent type to use for this task. Must be one of: "
                + ", ".join(types)
                + ".",
            },
            "readonly": {
                "type": "boolean",
                "description": "Optional, executor only: true starts an executor that must "
                "change nothing, given only tools that change nothing. A resumed Subagent keeps "
                "its setting.",
            },
            "video_url": {
                "type": "string",
                "description": "Optional, for watchVideo: a video link the user pasted. A public "
                "YouTube link is watched as it is; a link to a video file is downloaded and kept "
                "with the chat; any other page needs the cloud computer.",
            },
            "at": {
                "type": "string",
                "description": "Optional, for watchVideo on a long video: the moment the question "
                "is about (m:ss in the whole video), as its transcript places it; only the part "
                "that holds it is watched.",
            },
        },
        ["description", "prompt", "subagent_type"],
    )


async def _start(args: JsonObject, context: ToolContext) -> str:
    return await _invoke("Task", args, context)


def _started_status(args: JsonObject) -> StatusKind:
    """A hand-off to a helper on the cloud computer is Atlas on it; any other waits on results."""
    on_it = args.get("subagent_type") in ON_THE_CLOUD_COMPUTER
    return "on_its_cloud_computer" if on_it else "waiting"


register(
    "Task",
    _start_schema(OFFERED_TYPES),
    _start,
    in_toolset=lambda toolset: _start_schema(offered_in(toolset), listed=toolset != "chat"),
    namespace="atlas",
    step=("hand", "part of this to another Atlas"),
    status=_started_status,
    effects=Effects(auto_review=AsItRuns("launches a Subagent")),
    in_a_run=InARun(progress=True),
    hands_on=("file_attachments",),
    from_others=True,
)
# CheckSubagent, MessageSubagent and StopSubagent, a Subagent named by the
# subagent_id its Task result gave.
_register(
    "CheckSubagent",
    "Check how a background Subagent you started (via Task) is doing without waiting for it to "
    "finish. Returns its status, what it waits on, the steps it has taken most recently, and its "
    "result once it has one. Pass its id as subagent_id (the subagent_id of the Task result), "
    "or omit it to list every Subagent this task started. Use this when a Subagent, especially a "
    "computerUse one driving the cloud computer's browser, is taking a long time or might be "
    "stuck or looping, so you can decide whether to MessageSubagent it or StopSubagent it. This "
    "is read-only; it's not polling for completion (you're revived automatically when a "
    "Subagent finishes). Not for waiting on its result: carry on or end your turn instead.",
    {
        "subagent_id": {
            "type": "string",
            "description": "The Subagent's id, from the subagent_id of the Task result that "
            "started it. Omit to list every Subagent this task started.",
        }
    },
    [],
    step=("check", "on part of this work"),
    status="waiting",
    # Checking on a Subagent is honest waiting, never a loop.
    in_a_run=InARun(honest_waiting=True),
    from_others=True,
)
_register(
    "MessageSubagent",
    "Force a message into a running background Subagent to course-correct it without aborting "
    "it. The Subagent reads your message before its next step and continues from where it was "
    "(its context is preserved, so it does not start over). Use this to unstick or redirect a "
    "Subagent that is looping, stuck, or heading the wrong way, for example to tell a "
    "computerUse Subagent to try a different element, that the user just signed in so it can "
    "proceed, or to wrap up and report what it has, or to answer its question. Pass its id as "
    "subagent_id (the subagent_id of the Task result). Returns the Subagent as CheckSubagent "
    "shows it, without its steps. You're still revived with its result when it finishes; to "
    "follow up AFTER a Subagent has already finished, use Task with the resume parameter "
    "instead.",
    {
        "message": {
            "type": "string",
            "minLength": 1,
            "description": "The instruction to inject. The Subagent reads this before its next "
            "step and continues from where it was with its context intact.",
        },
        "subagent_id": {
            "type": "string",
            "minLength": 1,
            "description": "The running Subagent's id, from the subagent_id of the Task result "
            "that started it.",
        },
    },
    ["subagent_id", "message"],
    step=("update", "the instructions for part of this"),
    status="waiting",
    effects=Effects(auto_review=AsItRuns("steers a Subagent")),
    in_a_run=InARun(progress=True),
    from_others=True,
)
_register(
    "StopSubagent",
    "Abort background Subagents you started (via Task). Pass one Subagent's id as subagent_id "
    "(the subagent_id of the Task result) to kill a Subagent that is wedged, looping with no "
    "progress, or no longer needed, for example a computerUse Subagent stuck in the cloud "
    "computer's browser. Pass all: true instead to stop everything at once: every running "
    "Subagent this conversation started. This is the call to make when the user asks you to "
    "stop, halt, cancel, or quit the current work, and it must be your first action for that "
    "request rather than checking or stopping children one by one. Stopping tears the Subagent "
    "down and frees the cloud computer's browser; it does not come back on its own, and you are "
    "not separately revived for it (this tool's result is the confirmation, and it lists exactly "
    "which ids were stopped, which had already finished, and which could not be stopped). If "
    "you instead want a Subagent to change course and keep going, use MessageSubagent.",
    {
        "all": {
            "type": "boolean",
            "description": "Set true to abort every background Subagent this conversation "
            "started, in one call, instead of naming one. Use this whenever the user asks you to "
            "stop, halt, cancel, or quit the current work: it stops each running child "
            "independently (computerUse, executor, and any other Task children), and the result "
            "lists exactly which ids were stopped, which had already finished, and which could "
            "not be stopped. Do not combine with subagent_id.",
        },
        "subagent_id": {
            "type": "string",
            "description": "One running Subagent's id, from the subagent_id of the Task result "
            "that started it. Omit it when all is true.",
        },
    },
    [],
    step=("stop", "part of this work"),
    in_a_run=InARun(progress=True),
)
