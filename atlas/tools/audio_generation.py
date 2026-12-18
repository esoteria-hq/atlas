"""`GenerateAudio`: synthesize spoken audio (MP3 or WAV narration or voiceover) from a text
script using Atlas's local or cloud TTS providers, published as a task file."""

import hashlib
import json
import math
from dataclasses import asdict
from datetime import UTC
from pathlib import Path

from pydantic import BaseModel, Field

from atlas.integrations import audio_gen_providers
from atlas.integrations.audio_gen_providers import (
    AUDIO_FORMATS,
    MAX_SCRIPT_CHARS,
    MAX_SPEED,
    MIN_SPEED,
    AudioFormat,
    AudioNotGenerated,
    AudioRequest,
)
from atlas.store import published_files, tasks
from atlas.tools.arguments import text
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)


async def audio_generate(args: JsonObject, context: ToolContext) -> str:
    parsed = _parse_request(args)
    if isinstance(parsed, str):
        return tool_error(parsed)
    task = context.run_state.task
    if task is None:
        return tool_error("Generate audio within a task so its file can be kept.")
    try:
        made = await audio_gen_providers.generate(parsed)
    except AudioNotGenerated as failed:
        return tool_error(str(failed))
    if not tasks.owned(context.database, task, now=context.clock().timestamp()) or (
        context.run_state.stopped and context.run_state.stopped.is_set()
    ):
        return tool_error("The task stopped before the audio could be kept.")
    return _publish_audio(args, context, task, made)


def _publish_audio(
    args: JsonObject,
    context: ToolContext,
    task: tasks.Task,
    made: audio_gen_providers.GeneratedAudio,
) -> str:
    name = _file_name(text(args, "filename"), made.format, context)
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
        return tool_error(f"The audio was generated but couldn't be kept: {error}")
    return json.dumps(
        {
            "file_id": file.id,
            "file": asdict(file),
            "name": file.name,
            "size": file.size,
            "provider": made.provider,
            "model": made.model,
            "format": made.format,
            "voice": made.voice,
            "message": f"Made {file.name} ({made.provider}, {made.voice}).",
            "note": (
                f"Deliver this audio file to the user by attaching file_id {file.id!r} "
                "in SendToUser."
            ),
        },
        ensure_ascii=False,
    )


def _parse_request(args: JsonObject) -> AudioRequest | str:
    script = text(args, "script") or text(args, "prompt")
    if not script:
        return "Provide the spoken text to synthesize in script."
    if len(script) > MAX_SCRIPT_CHARS:
        return f"script is {len(script)} characters; keep it at most {MAX_SCRIPT_CHARS} characters."
    asked_format = (text(args, "format") or "mp3").lower()
    fmt = _parse_format(asked_format)
    if fmt is None:
        return f"format must be one of {', '.join(AUDIO_FORMATS)}, not {asked_format!r}."
    speed = _parse_speed(args.get("speed"))
    if isinstance(speed, str):
        return speed
    return AudioRequest(script=script, voice=text(args, "voice"), speed=speed, format=fmt)


def _parse_format(chosen: str) -> AudioFormat | None:
    for valid in AUDIO_FORMATS:
        if valid == chosen:
            return valid
    return None


def _parse_speed(raw: object) -> float | str:
    if raw is None:
        return 1.0
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return f"speed must be a number between {MIN_SPEED} and {MAX_SPEED}."
    value = float(raw)
    if not math.isfinite(value) or value < MIN_SPEED or value > MAX_SPEED:
        return f"speed must be between {MIN_SPEED} and {MAX_SPEED}, not {value}."
    return value


def _file_name(asked: str | None, fmt: AudioFormat, context: ToolContext) -> str:
    stem = Path(Path(asked or "").name).stem.strip(" .")
    if not stem:
        stem = "audio-" + context.clock().astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{stem}.{fmt}"


class GenerateAudioParams(BaseModel):
    script: str = Field(
        min_length=1,
        max_length=MAX_SCRIPT_CHARS,
        description="The spoken text or narration to synthesize into an audio file.",
    )
    voice: str | None = Field(
        default=None,
        description=(
            "Optional voice name or id for the active TTS provider (for example alloy, nova, "
            "aura-2-thalia-en, rachel, or af_heart). Uses the provider's default when omitted."
        ),
    )
    speed: float = Field(
        default=1.0,
        ge=MIN_SPEED,
        le=MAX_SPEED,
        description="Speaking speed multiplier from 0.5 to 2.0. Defaults to 1.0.",
    )
    format: AudioFormat = Field(
        default="mp3",
        description="Output audio format: mp3 or wav. Defaults to mp3.",
    )
    filename: str | None = Field(
        default=None,
        description=(
            "Optional filename without a folder, such as briefing.mp3. "
            "Defaults to a timestamped audio filename."
        ),
    )


_SCHEMA: JsonObject = schema_from_model(
    "Generate a spoken MP3 or WAV audio file from a text script, published as a task file.\n"
    "Only when the user explicitly asks to create an audio file (narration, voiceover, or spoken "
    "clip); not for listening to or transcribing existing audio (use ListenToAudio instead) and "
    "not for ordinary text answers.\n"
    "Returns the published file_id, name, size, provider, format, and voice.",
    GenerateAudioParams,
)

register(
    "GenerateAudio",
    _SCHEMA,
    audio_generate,
    makes_file=True,
    namespace="atlas",
    step=("make", "an audio clip"),
    effects=Effects(acts=True, made_or_sent=True),
)
