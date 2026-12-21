"""The tools that start and steer Subagents, run by the engine-owned task executor
(`harness.delegation`)."""

import asyncio
import base64
import json
import mimetypes
from collections.abc import Mapping
from dataclasses import replace
from functools import lru_cache
from pathlib import PurePosixPath
from typing import cast

import httpx
from pydantic import BaseModel, Field, JsonValue

from atlas import video_models
from atlas.browsing_place import has_browser
from atlas.connections.file_sources import Refused
from atlas.integrations import audio_providers, media_fetch, video_links
from atlas.pictures import Unreadable, prepared
from atlas.store import message_files, task_inputs, tasks, video_answers
from atlas.store.db import transaction
from atlas.store.message_files import MessageFile
from atlas.tools import audio_parts, connect_first, video_parts
from atlas.tools.file_shape import file_bytes, named
from atlas.tools.mac_file_bytes import mac_file_bytes
from atlas.tools.message_files import transcript
from atlas.tools.registry import (
    COUNTED_AS_A_REPORT,
    InARun,
    JsonObject,
    StatusKind,
    ToolContext,
    Words,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.subagent_types import (
    AUDIO_TYPES,
    CODE_SUBAGENT_DESC,
    MEDIA,
    MOST_ATTACHED_BYTES,
    OFFERED_TYPES,
    ON_THE_CLOUD_COMPUTER,
    VIDEO_TYPES,
    SubagentType,
    offered_in,
)


async def _resolve_task_links(
    args: JsonObject, context: ToolContext
) -> tuple[list[JsonObject], list[MessageFile]] | str:
    media: list[JsonObject] = []
    videos: list[MessageFile] = []
    if isinstance(args.get("video_url"), str):
        found = await _from_link(str(args["video_url"]), context)
        if isinstance(found, str):
            return found
        media.extend(found[0])
        videos.extend(found[1])
    if isinstance(args.get("audio_url"), str):
        audio_found = await _from_audio_link(str(args["audio_url"]))
        if isinstance(audio_found, str):
            return audio_found
        media.extend(audio_found)
    return media, videos


async def _maybe_watch_in_parts(
    args: JsonObject,
    media: list[JsonObject],
    videos: list[MessageFile],
    context: ToolContext,
) -> str | None:
    if args.get("subagent_type") in VIDEO_TYPES and len(media) == 1 and video_parts.cuts():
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
    if video_models.in_use() is None and any(
        len(base64.b64decode(str(each["data"]))) > MOST_ATTACHED_BYTES
        for each in media
        if _is_video_file(str(each["media_type"]))
    ):
        return tool_error(
            "This video exceeds the model's inline limit. Watch one video at a time with"
            " ffmpeg available to split it."
        )
    return None


async def _invoke(name: str, args: JsonObject, context: ToolContext) -> str:
    if context.decision.delegate is None:
        return tool_error("Delegation is unavailable outside a task execution.")
    videos: list[MessageFile] = []
    question = str(args.get("prompt") or "")
    if name == "Task":
        if (
            args.get("subagent_type") == "computerUse"
            and has_browser()
            and (refusal := connect_first.instead_of_browsing(context, question, is_url=False))
        ):
            return tool_error(refusal)
        linked = await _resolve_task_links(args, context)
        if isinstance(linked, str):
            return tool_error(linked)
        attached = args.get("file_attachments")
        if attached or linked[0]:
            media = (
                await _attached(attached, context, subagent_type=args.get("subagent_type"))
                if attached
                else []
            )
            if isinstance(media, str):
                return tool_error(media)
            media = [*media, *linked[0]]
            videos = [*_sent_videos(attached, context), *linked[1], *_kept_videos(media, context)]
            args = {
                **{k: v for k, v in args.items() if k not in {"video_url", "audio_url"}},
                MEDIA: [_without_kept(each) for each in media],
            }
            if (parted := await _maybe_watch_in_parts(args, media, videos, context)) is not None:
                return parted
            if heard := await _heard(videos, context):
                args = {**args, "prompt": f"{question}\n\n{heard}"}
    args = {key: value for key, value in args.items() if key != "at"}
    started = await context.decision.delegate(name, args, context)
    _keep_asked(started, videos, question, context)
    return started


def _is_video_file(media_type: str) -> bool:
    return media_type.startswith("video/") and media_type != video_links.YOUTUBE


def _ending(media_type: str) -> str:
    kind = message_files.kind_of("", media_type)
    endings = [end for end, kept in kind.endings.items() if kept == media_type] if kind else []
    return endings[0] if endings else mimetypes.guess_extension(media_type) or ".mp4"


_PAGE_FALLBACK = (
    "That link is a page, not a video file or a YouTube link. Start a computerUse "
    "Subagent to open it on the cloud computer and download the video if the page offers "
    "a download, then attach its path. With no download, read the page's transcript "
    "instead and say the answer comes from it. A page that needs a sign-in hands the user "
    "Take over."
)


def _keep_video_download(
    context: ToolContext, name: str, media_type: str, content: bytes
) -> tuple[list[JsonObject], list[MessageFile]]:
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


async def _fetch_audio_attachment(url: str) -> list[JsonObject] | str:
    try:
        fetched = await media_fetch.fetch_media(
            url, mode="audio", max_bytes=message_files.MAX_AUDIO_BYTES
        )
    except media_fetch.MediaFetchError as error:
        return str(error)
    return [
        {
            "media_type": fetched.media_type,
            "data": base64.b64encode(fetched.content).decode(),
        }
    ]


async def _from_audio_link(url: str) -> list[JsonObject] | str:
    if media_fetch.is_web_media_host(url):
        return await _fetch_audio_attachment(url)
    try:
        _, media_type, content = await audio_providers.download_url(
            url, message_files.MAX_AUDIO_BYTES
        )
    except ValueError as error:
        if "does not point to an audio file" in str(error):
            return await _fetch_audio_attachment(url)
        return f"Atlas couldn't download the audio at {url}: {error}"
    except httpx.HTTPError as error:
        return f"Atlas couldn't download the audio at {url}: {error}"
    return [{"media_type": media_type, "data": base64.b64encode(content).decode()}]


async def _from_link(
    url: str, context: ToolContext
) -> tuple[list[JsonObject], list[MessageFile]] | str:
    kind = video_links.kind_of(url)
    if kind == "youtube":
        active_video = video_models.in_use()
        if active_video is None or active_video.provider.id == "gemini":
            return [{"media_type": video_links.YOUTUBE, "data": url}], []
    if kind in {"youtube", "page"}:
        try:
            fetched = await media_fetch.fetch_media(
                url, mode="video", max_bytes=message_files.MAX_VIDEO_BYTES
            )
        except media_fetch.MediaFetchError as error:
            return (
                _PAGE_FALLBACK
                if kind == "page"
                else f"Atlas couldn't fetch the YouTube video at {url}: {error}"
            )
        return _keep_video_download(context, fetched.name, fetched.media_type, fetched.content)
    try:
        name, media_type, content = await video_links.download(url, message_files.MAX_VIDEO_BYTES)
    except (ValueError, httpx.HTTPError) as error:
        return f"Atlas couldn't download the video at {url}: {error}"
    return _keep_video_download(context, name, media_type, content)


async def _watched_in_parts(
    args: JsonObject,
    cut: list[video_parts.Part],
    media_type: str,
    videos: list[MessageFile],
    context: ToolContext,
) -> str:
    assert context.decision.delegate is not None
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
        own = replace(
            context,
            run_state=replace(
                context.run_state, tool_call_id=f"{context.run_state.tool_call_id}:part{number}"
            ),
        )
        started = await context.decision.delegate("Task", part_args, own)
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


_KEPT = "_kept_copy"
TEACH_SESSIONS = "teach-sessions"


def _mac(given: object) -> JsonObject | None:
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
    path = shape.get("path")
    return isinstance(path, str) and TEACH_SESSIONS in PurePosixPath(path.strip()).parts


def _without_kept(entry: JsonObject) -> JsonObject:
    return {key: value for key, value in entry.items() if key != _KEPT}


def _sent_videos(given: object, context: ToolContext) -> list[MessageFile]:
    found: list[MessageFile] = []
    for each in cast(list[object], given) if isinstance(given, list) else []:
        shape = named(each)
        file_id = shape.get("message_file_id") if shape else None
        if not isinstance(file_id, str):
            continue
        file = message_files.in_session(context.database, context.session_id, file_id)
        if file is None and context.run_state.task is not None:
            file = task_inputs.readable_for_task(context.database, context.run_state.task, file_id)
        if file is not None and file.is_video:
            found.append(file)
    return found


async def _heard(videos: list[MessageFile], context: ToolContext) -> str:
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


async def _load_attachment_bytes(
    shape: JsonObject, context: ToolContext
) -> tuple[str, bytes] | str:
    if "mac_path" in shape:
        got = await mac_file_bytes(
            context,
            str(shape["mac_path"]),
            device_id=None,
            most_bytes=message_files.MAX_VIDEO_BYTES,
        )
        if isinstance(got, str):
            return got
        return PurePosixPath(got.path).name, got.content
    try:
        found = await file_bytes(shape, context, most_bytes=message_files.MAX_VIDEO_BYTES)
    except Refused as refused:
        return str(refused)
    return found.name, found.content


async def _attached_video_entry(
    shape: JsonObject,
    found_name: str,
    resolved_type: str,
    content: bytes,
    context: ToolContext,
) -> JsonObject:
    entry: JsonObject = {
        "media_type": resolved_type,
        "data": base64.b64encode(content).decode(),
    }
    if "message_file_id" not in shape and not _teach_recording(shape):
        with transaction(context.database):
            kept = message_files.kept_download(
                context.database,
                context.session_id,
                found_name,
                resolved_type,
                content,
                now=context.clock().timestamp(),
            )
        entry[_KEPT] = kept.id
    return entry


async def _attached_entry(
    shape: JsonObject, context: ToolContext, *, subagent_type: object
) -> JsonObject | str:
    loaded = await _load_attachment_bytes(shape, context)
    if isinstance(loaded, str):
        return loaded
    found_name, content = loaded
    guessed = mimetypes.guess_type(found_name)[0] or ""
    kind = message_files.kind_of(found_name, guessed)
    resolved_type = (
        message_files.media_type_of(found_name, guessed)
        if kind and kind.word in {"Video", "Audio"}
        else guessed
    )
    if resolved_type.startswith("audio/"):
        return {"media_type": resolved_type, "data": base64.b64encode(content).decode()}
    if resolved_type.startswith("video/"):
        if subagent_type in AUDIO_TYPES:
            try:
                audio_type, audio_bytes = await asyncio.to_thread(
                    audio_parts.compact_if_large, content, resolved_type
                )
            except ValueError as error:
                return str(error)
            return {"media_type": audio_type, "data": base64.b64encode(audio_bytes).decode()}
        return await _attached_video_entry(shape, found_name, resolved_type, content, context)
    if len(content) > MOST_ATTACHED_BYTES:
        return f"{found_name} exceeds the picture attachment limit."
    try:
        picture = await prepared(content)
    except Unreadable as error:
        return f"{found_name} is neither audio, a video, nor a picture Atlas can read: {error}."
    return {"media_type": picture.media_type, "data": picture.data}


async def _attached(
    given: object, context: ToolContext, *, subagent_type: object = None
) -> list[JsonObject] | str:
    listed = cast(list[object], given) if isinstance(given, list) else []
    shapes = [_mac(each) or named(each) for each in listed]
    if not shapes or any(shape is None for shape in shapes):
        return (
            "file_attachments must name each file: a file the user sent, one Atlas made, or a path."
        )
    media: list[JsonObject] = []
    for shape in cast(list[JsonObject], shapes):
        entry = await _attached_entry(shape, context, subagent_type=subagent_type)
        if isinstance(entry, str):
            return entry
        media.append(entry)
    return media


class SubagentAttachmentParams(BaseModel):
    message_file_id: str | None = Field(
        default=None,
        description="A file the user sent in this chat, or with an answer to this card's"
        " question: the id its message names.",
    )
    published_id: str | None = Field(
        default=None,
        description="A file Atlas made: its id, as WriteDocument or PublishFile gave it.",
    )
    path: str | None = Field(
        default=None,
        description="A file on your cloud computer: a path in the task folder, or ~/…"
        " anywhere in its home folder.",
    )
    file_id: str | None = Field(
        default=None,
        description="A Drive or OneDrive file's id from SearchConnectedFiles, or a Slack"
        " file's id (F…) or link from SearchSlack or ReadSlackConversation.",
    )
    message_id: str | None = Field(
        default=None,
        description="With attachment_id: an email's attachment, from ReadEmailThread.",
    )
    attachment_id: str | None = Field(default=None)
    inside: str | None = Field(
        default=None,
        description="With a saved email file (.eml or .msg) named any other way: the name"
        " of a file attached in it, to take that file instead.",
    )
    account: str | None = Field(
        default=None,
        description="With file_id or message_id: the account or Slack workspace the file"
        " is in, when more than one could hold it.",
    )
    mac_path: str | None = Field(
        default=None,
        description="A file on the user's computer, by the path SearchComputerFiles gave.",
    )


class CheckSubagentParams(BaseModel):
    subagent_id: str | None = Field(
        default=None,
        description="The Subagent's id, from the subagent_id of the Task result that "
        "started it. Omit to list every Subagent this task started.",
    )


class MessageSubagentParams(BaseModel):
    message: str = Field(
        min_length=1,
        description="The instruction to inject. The Subagent reads this before its next "
        "step and continues from where it was with its context intact.",
    )
    subagent_id: str = Field(
        min_length=1,
        description="The running Subagent's id, from the subagent_id of the Task result "
        "that started it.",
    )


class StopSubagentParams(BaseModel):
    all: bool | None = Field(
        default=None,
        description="Set true to abort every background Subagent this conversation "
        "started, in one call, instead of naming one. Use this whenever the user asks you to "
        "stop, halt, cancel, or quit the current work: it stops each running child "
        "independently (computerUse, executor, and any other Task children), and the result "
        "lists exactly which ids were stopped, which had already finished, and which could "
        "not be stopped. Do not combine with subagent_id.",
    )
    subagent_id: str | None = Field(
        default=None,
        description="One running Subagent's id, from the subagent_id of the Task result "
        "that started it. Omit it when all is true.",
    )


def _register(
    name: str,
    description: str,
    params: type[BaseModel],
    *,
    step: Words,
    status: StatusKind | None = None,
    in_a_run: InARun = COUNTED_AS_A_REPORT,
    from_others: bool | None = None,
) -> None:
    async def invoke(args: JsonObject, context: ToolContext) -> str:
        return await _invoke(name, args, context)

    full = schema_from_model(description, params)
    code_desc = CODE_SUBAGENT_DESC.get(name)
    code_schema = schema_from_model(code_desc, params) if code_desc else None
    register(
        name,
        full,
        invoke,
        in_toolset=(lambda ts: code_schema if ts == "code" else full) if code_schema else None,
        namespace="atlas",
        step=step,
        status=status,
        in_a_run=in_a_run,
        from_others=from_others,
    )


def _start_params(types: Mapping[SubagentType, str]) -> type[BaseModel]:
    allowed = list(types)
    enum_values: list[JsonValue] = list(allowed)

    class TaskParams(BaseModel):
        description: str = Field(
            description="A short, user-friendly title for the Subagent. This appears in "
            "the UI as the Subagent's name. Make it concrete and distinct, consider recent "
            "titles to avoid reuse. For resumed Subagents which you are prompting to work on "
            "a separate task, give an updated description based on the latest work the "
            "Subagent is performing. (Do not rename if the Subagent is continuing work on the "
            "same high-level task.)"
        )
        file_attachments: list[SubagentAttachmentParams] | None = Field(
            default=None,
            description="Optional array of images, audio, or videos to attach to the Subagent: a "
            "file the user sent in this chat (message_file_id), one Atlas made, a path on the "
            "cloud computer or a file on the user's computer (mac_path). Files are read and "
            "attached to the Subagent's context. Use to forward relevant media to any "
            "Subagent (e.g. pass a user-attached image's message_file_id so the Subagent sees "
            "the actual image rather than a prose description). A video goes only to "
            "watchVideo or videoReview; an audio file goes only to listenAudio.",
        )
        prompt: str = Field(description="The task for the Subagent to perform")
        resume: str | None = Field(
            default=None,
            description="Optional Subagent ID to resume from. If provided, sends a "
            "follow-up message to the Subagent after it has completed. Requests to a "
            "currently running Subagent fail; wait for completion before resuming, or steer "
            "it with MessageSubagent.",
        )
        run_in_background: bool | None = Field(
            default=None,
            description="Run the Subagent in the background (the default; returns its "
            "subagent_id). If this is false, you will be blocked until the Subagent "
            "completes, and one that runs past the wait still reports as a message. When "
            "true, the background Subagent will send a notification when it completes.",
        )
        subagent_type: str = Field(
            description="Subagent type to use for this task. Must be one of: "
            + ", ".join(allowed)
            + ".",
            json_schema_extra={"enum": enum_values},
        )
        isolated_worktree: bool | None = Field(
            default=None,
            description="Optional, for Atlas Code sessions: true gives this Subagent its own "
            "isolated git worktree and branch so parallel coding Subagents never overwrite each "
            "other's edits; omit for non-coding or readonly tasks.",
        )
        verification_criteria: str | None = Field(
            default=None,
            description="Optional concrete checks the executor should run and prove before "
            "finishing (for example: command or test output, file paths and row counts, HTTP "
            "status, or exact fields to quote back). Include for medium or hard tasks where "
            "missing an edge case would matter; omit for trivial lookups.",
        )
        video_url: str | None = Field(
            default=None,
            description="Optional, for watchVideo: a video link the user pasted. A public "
            "YouTube link is watched as it is on Gemini (or extracted for other video models); "
            "a link to a video file or web media page is downloaded and kept with the chat.",
        )
        audio_url: str | None = Field(
            default=None,
            description="Optional, for listenAudio: a public HTTPS audio file, podcast enclosure "
            "URL, or web media link (YouTube, SoundCloud, Vimeo, Loom, X, podcast page) to "
            "extract audio from and listen to.",
        )
        at: str | None = Field(
            default=None,
            description="Optional, for watchVideo on a long video: the moment the question "
            "is about (m:ss in the whole video), as its transcript places it; only the part "
            "that holds it is watched.",
        )

    return TaskParams


def _code_start_params(types: Mapping[SubagentType, str]) -> type[BaseModel]:
    enum_values: list[JsonValue] = list(types)

    class CodeTaskParams(BaseModel):
        description: str = Field(description="Short distinct title for the Subagent.")
        prompt: str = Field(description="Task assignment and what to report back.")
        subagent_type: str = Field(
            description=f"Subagent type: {', '.join(types)}.",
            json_schema_extra={"enum": enum_values},
        )
        isolated_worktree: bool | None = Field(default=None, description="Isolated git worktree.")
        resume: str | None = Field(default=None, description="Completed Subagent ID to resume.")
        run_in_background: bool | None = Field(
            default=None, description="Default true; false waits."
        )
        verification_criteria: str | None = Field(default=None, description="Checks to run.")

    return CodeTaskParams


@lru_cache(maxsize=64)
def _cached_start_schema(
    entries: tuple[tuple[SubagentType, str], ...], *, listed: bool, code: bool = False
) -> JsonObject:
    types = dict(entries)
    if code:
        return schema_from_model(
            "Start a coding Subagent for parallel repository work and receive its final report.\n"
            + "\n".join(f"- {name}: {text}" for name, text in types.items())
            + "\nBackground Subagents notify you automatically on completion; do not poll.",
            _code_start_params(types),
        )
    return schema_from_model(
        "Start a Subagent: a separate agent that works on one task and reports back to you.\n"
        "- It cannot see this conversation or the user. Its prompt must be self-contained: the "
        "goal, the context and exact values it needs, and what to report back.\n"
        "- Use subagent_type 'clone' instead when you want a Subagent forked from this "
        "conversation with its full history and prompt-cache prefix. A clone cannot call Skill: "
        "load any needed skills before spawning clone, or use knowledgeWork.\n"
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
        _start_params(types),
    )


def _start_schema(
    types: Mapping[SubagentType, str], *, listed: bool = True, code: bool = False
) -> JsonObject:
    return _cached_start_schema(tuple(types.items()), listed=listed, code=code)


async def _start(args: JsonObject, context: ToolContext) -> str:
    return await _invoke("Task", args, context)


def _started_status(args: JsonObject) -> StatusKind:
    return (
        "on_its_cloud_computer" if args.get("subagent_type") in ON_THE_CLOUD_COMPUTER else "waiting"
    )


register(
    "Task",
    _start_schema(OFFERED_TYPES),
    _start,
    in_toolset=lambda ts: _start_schema(offered_in(ts), listed=ts != "chat", code=ts == "code"),
    in_slim=lambda ts: _start_schema(offered_in(ts), listed=True, code=ts == "code"),
    namespace="atlas",
    step=("hand", "part of this to another Atlas"),
    status=_started_status,
    in_a_run=InARun(progress=True),
    hands_on=("file_attachments",),
    from_others=True,
)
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
    CheckSubagentParams,
    step=("check", "on part of this work"),
    status="waiting",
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
    MessageSubagentParams,
    step=("update", "the instructions for part of this"),
    status="waiting",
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
    StopSubagentParams,
    step=("stop", "part of this work"),
    in_a_run=InARun(progress=True),
)
