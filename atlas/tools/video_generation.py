"""`GenerateVideo`: generate a short MP4 video clip from a text prompt (and an optional reference
image for image-to-video) via Google Gemini Veo or OpenAI Videos, published as a task file."""

import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import UTC
from pathlib import Path

from pydantic import BaseModel, Field

from atlas.integrations import video_gen_providers
from atlas.integrations.video_gen_providers import (
    ASPECT_RATIOS,
    MAX_DURATION_SECONDS,
    MIN_DURATION_SECONDS,
    MOST_REFERENCE_BYTES,
    NO_VIDEO_PROVIDER,
    REFERENCE_TYPES,
    VideoAspectRatio,
    VideoNotGenerated,
    VideoReference,
    VideoRequest,
)
from atlas.store import published_files, tasks
from atlas.tools.arguments import text
from atlas.tools.chat_pictures import reached
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


async def video_generate(args: JsonObject, context: ToolContext) -> str:
    parsed = _parse_request(args)
    if isinstance(parsed, str):
        return tool_error(parsed)
    task = context.run_state.task
    if task is None:
        return tool_error("Generate a video within a task so its file can be kept.")
    if video_gen_providers.configured_provider() is None:
        return tool_error(NO_VIDEO_PROVIDER)
    reference = await _reference(text(args, "reference_image_id"), context)
    if isinstance(reference, str):
        return tool_error(reference)
    request = VideoRequest(
        prompt=parsed.prompt,
        aspect_ratio=parsed.aspect_ratio,
        duration_seconds=parsed.duration_seconds,
        reference_image=reference,
    )
    return await _generate_and_publish(args, context, task, request)


async def _generate_and_publish(
    args: JsonObject,
    context: ToolContext,
    task: tasks.Task,
    request: VideoRequest,
) -> str:
    try:
        made = await video_gen_providers.generate(request)
    except VideoNotGenerated as failed:
        return tool_error(str(failed))
    if not tasks.owned(context.database, task, now=context.clock().timestamp()) or (
        context.run_state.stopped and context.run_state.stopped.is_set()
    ):
        return tool_error("The task stopped before the video could be kept.")
    name = _file_name(text(args, "filename"), context)
    try:
        file = published_files.publish(
            context.database,
            task_id=task.id,
            session_id=context.session_id,
            name=name,
            content=made.content,
            digest=hashlib.sha256(made.content).hexdigest(),
            now=context.clock().timestamp(),
        )
    except (ValueError, OSError) as error:
        return tool_error(f"The video was generated but couldn't be kept: {error}")
    return json.dumps(
        {
            "file_id": file.id,
            "file": asdict(file),
            "name": file.name,
            "size": file.size,
            "provider": made.provider,
            "model": made.model,
            "aspect_ratio": request.aspect_ratio,
            "duration_seconds": request.duration_seconds,
            "message": (
                f"Made {file.name} ({made.provider}, "
                f"{request.duration_seconds}s {request.aspect_ratio})."
            ),
            "note": (
                f"Deliver this video to the user by attaching file_id {file.id!r} in SendToUser."
            ),
        },
        ensure_ascii=False,
    )


def _parse_request(args: JsonObject) -> VideoRequest | str:
    prompt = text(args, "prompt")
    if not prompt:
        return "Describe the video to generate in prompt."
    asked_ratio = text(args, "aspect_ratio") or "16:9"
    ratio = _parse_ratio(asked_ratio)
    if ratio is None:
        return f"aspect_ratio must be one of {', '.join(ASPECT_RATIOS)}, not {asked_ratio!r}."
    duration = _parse_duration(args.get("duration_seconds"))
    if isinstance(duration, str):
        return duration
    return VideoRequest(prompt=prompt, aspect_ratio=ratio, duration_seconds=duration)


def _parse_ratio(chosen: str) -> VideoAspectRatio | None:
    for valid in ASPECT_RATIOS:
        if valid == chosen:
            return valid
    return None


def _parse_duration(raw: object) -> int | str:
    if raw is None:
        return 5
    if isinstance(raw, bool):
        return (
            f"duration_seconds must be an integer from {MIN_DURATION_SECONDS} "
            f"to {MAX_DURATION_SECONDS}."
        )
    if isinstance(raw, float) and raw.is_integer():
        value = int(raw)
    elif isinstance(raw, int):
        value = raw
    else:
        return (
            f"duration_seconds must be an integer from {MIN_DURATION_SECONDS} "
            f"to {MAX_DURATION_SECONDS}."
        )
    if value < MIN_DURATION_SECONDS or value > MAX_DURATION_SECONDS:
        return (
            f"duration_seconds must be between {MIN_DURATION_SECONDS} and "
            f"{MAX_DURATION_SECONDS}, not {value}."
        )
    return value


async def _reference(file_id: str | None, context: ToolContext) -> VideoReference | None | str:
    if file_id is None:
        return None
    found = reached(file_id, context)
    if found is None:
        return (
            f"No picture {file_id!r} the user sent in this chat or Atlas made: name one by "
            "the file_id its message or made file gives."
        )
    if found.media_type not in REFERENCE_TYPES:
        return f"{found.name} isn't a PNG, JPEG or WebP picture, so a video can't be made from it."
    if found.size > MOST_REFERENCE_BYTES:
        return f"{found.name} is over 50 MB, too big to use as a video reference picture."
    return VideoReference(found.name, found.media_type, await asyncio.to_thread(found.read))


def _file_name(asked: str | None, context: ToolContext) -> str:
    stem = Path(Path(asked or "").name).stem.strip(" .")
    if not stem:
        stem = "video-" + context.clock().astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    return stem + ".mp4"


class GenerateVideoParams(BaseModel):
    prompt: str = Field(
        min_length=1,
        description=(
            "A detailed visual description of the scene, motion, camera movement, and lighting."
        ),
    )
    aspect_ratio: VideoAspectRatio = Field(
        default="16:9",
        description=(
            "Video frame ratio: 16:9 (landscape), 9:16 (vertical), or 1:1 (square). "
            "Defaults to 16:9."
        ),
    )
    duration_seconds: int = Field(
        default=5,
        ge=MIN_DURATION_SECONDS,
        le=MAX_DURATION_SECONDS,
        description="Clip length in seconds, from 4 to 10. Defaults to 5.",
    )
    reference_image_id: str | None = Field(
        default=None,
        description=(
            "Optional PNG, JPEG, or WebP file id (a message_file_id the user sent or a published "
            "file id Atlas made) to animate as image-to-video."
        ),
    )
    filename: str | None = Field(
        default=None,
        description=(
            "Optional filename without a folder, such as launch-teaser.mp4. "
            "Defaults to a timestamped .mp4 filename."
        ),
    )


_SCHEMA: JsonObject = schema_from_model(
    "Generate a short MP4 video clip from a text prompt (and an optional reference image for "
    "image-to-video), published as a task file.\n"
    "Only when the user explicitly asks to generate a video; not for screen recordings (use "
    "RecordScreen instead) and not for still pictures (use GenerateImage instead).\n"
    "Returns the published file_id, name, size, provider, model, aspect_ratio, duration_seconds, "
    "and a note reminding you to attach the video in SendToUser.",
    GenerateVideoParams,
)

register(
    "GenerateVideo",
    _SCHEMA,
    video_generate,
    makes_file=True,
    namespace="atlas",
    step=("make", "a video"),
    effects=Effects(acts=True, made_or_sent=True),
)
