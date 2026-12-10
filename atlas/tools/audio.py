"""`ListenToAudio`: universal audio listening and transcription across chat uploads, cloud-computer
files, the user's Mac/PC, connected Drive/OneDrive/Slack/email files, and public HTTPS audio URLs.

Supports both fast speaker-diarized speech-to-text (`context.transcriber`) and native audio
understanding (music, tone, emotion, sound effects, audio quality) via the user's configured Audio
model in Settings › Models › Audio."""

import asyncio
import json
import mimetypes
from pathlib import Path
from typing import Literal, cast

import httpx
from pydantic import BaseModel, Field

from atlas import audio_models, provider_keys
from atlas.connections import file_sources
from atlas.integrations import audio_providers, deepgram, media_fetch
from atlas.store import message_files
from atlas.tools import audio_parts, missing_model
from atlas.tools.arguments import text
from atlas.tools.cloud_computer_asks import Stopped
from atlas.tools.file_shape import file_bytes
from atlas.tools.mac_file_bytes import mac_file_bytes
from atlas.tools.registry import JsonObject, ToolContext, register, schema_from_model, tool_error
from atlas.tools.saved import kept
from atlas.tools.untrusted import FROM_OTHERS
from atlas.tools.wording import counted

_TEXT_CHARS = 30_000
_NO_WORDS = "No words were heard on this recording."
_NO_AUDIO_MODEL = (
    "Atlas has no native audio understanding model configured yet. Add a cloud key or local audio"
    " server in Settings › Models › Audio, or call ListenToAudio with mode='transcript' for speech"
    " transcription."
)


def _clock(seconds: float) -> str:
    return audio_parts.clock(seconds)


def _guess_audio_type(name: str, media_type: str) -> str:
    if media_type and media_type.startswith("audio/"):
        return media_type
    kind = message_files.kind_of(name, media_type)
    if kind is not None and kind.word == "Audio":
        ending = Path(name).suffix.lower()
        return kind.endings.get(ending, media_type or "audio/mpeg")
    guessed = mimetypes.guess_type(name)[0]
    if guessed and guessed.startswith("audio/"):
        return guessed
    return media_type or "audio/mpeg"


async def _fetch_web_audio(url: str) -> tuple[str, str, bytes] | str:
    try:
        fetched = await media_fetch.fetch_media(
            url, mode="audio", max_bytes=message_files.MAX_AUDIO_BYTES
        )
    except media_fetch.MediaFetchError as error:
        return str(error)
    return fetched.name, fetched.media_type, fetched.content


async def _download_or_extract(url: str) -> tuple[str, str, bytes] | str:
    if media_fetch.is_web_media_host(url):
        return await _fetch_web_audio(url)
    try:
        return await audio_providers.download_url(url, message_files.MAX_AUDIO_BYTES)
    except ValueError as error:
        if "does not point to an audio file" in str(error):
            return await _fetch_web_audio(url)
        return f"Atlas couldn't download the audio at {url}: {error}"
    except httpx.HTTPError as error:
        return f"Atlas couldn't download the audio at {url}: {error}"


async def _resolve_source(source: JsonObject, context: ToolContext) -> tuple[str, str, bytes] | str:
    url = text(source, "url")
    if url:
        return await _download_or_extract(url)

    mac_path = text(source, "mac_path")
    if mac_path:
        loaded = await mac_file_bytes(
            context,
            mac_path,
            device_id=text(source, "device_id"),
            most_bytes=message_files.MAX_AUDIO_BYTES,
        )
        if isinstance(loaded, str):
            return loaded
        name = Path(loaded.path).name or "audio.mp3"
        return name, _guess_audio_type(name, ""), loaded.content

    try:
        found = await file_bytes(source, context, most_bytes=message_files.MAX_AUDIO_BYTES)
    except file_sources.Refused as refused:
        return str(refused)
    except Stopped:
        return "Stopped reading the audio file."
    return found.name, _guess_audio_type(found.name, found.mime_type), found.content


async def _listen_native(
    active_audio: audio_models.AudioModel,
    clip: audio_providers.ListenInput,
    result: JsonObject,
) -> str | None:
    if active_audio.provider.id == "model-server":
        local = audio_models.server()
        if local is None:
            return _NO_AUDIO_MODEL
        key = provider_keys.value(audio_models.SERVER_KEY_NAME)
        server_url: str | None = local.address
    else:
        key = provider_keys.value(active_audio.key) if active_audio.key else None
        server_url = None
    listen_type, listen_bytes = clip.media_type, clip.content
    if active_audio.provider.id != "gemini" and len(clip.content) > audio_parts.COMPACT_BYTES:
        try:
            listen_type, listen_bytes = await asyncio.to_thread(
                audio_parts.compact_if_large, clip.content, clip.media_type
            )
        except ValueError as error:
            return str(error)
    try:
        analysis = await audio_providers.listen(
            active_audio,
            key,
            audio_providers.ListenInput(listen_bytes, listen_type, clip.question),
            server_url=server_url,
        )
    except audio_providers.AudioListenFailed as failed:
        return str(failed)
    result["analysis"] = analysis
    result["audio_model"] = active_audio.id
    return None


async def _add_transcript(
    context: ToolContext,
    clip: audio_providers.ListenInput,
    name: str,
    result: JsonObject,
) -> tuple[str | None, str | None]:
    """Return `(summary_part, error_message)` after attempting transcription."""
    transcriber = context.services.transcriber
    if transcriber is None:
        return None, f"Atlas can't listen to audio here, so it can't read {name}."
    try:
        formatted, seconds, speakers = await audio_parts.transcribe_audio(
            transcriber, clip.content, clip.media_type, about=name
        )
    except deepgram.TranscriberUnavailable:
        return None, f"Atlas can't listen to audio here, so it can't read {name}."
    except (deepgram.ListenFailed, ValueError) as failed:
        return None, str(failed)
    length = _clock(seconds)
    shown = kept(context, f"{name} audio transcript", formatted, _TEXT_CHARS)
    result["length"] = length
    result["speakers"] = speakers
    result["text"] = shown.text
    result.update(shown.saved)
    return f"Transcribed {name}: {length}, {counted(speakers, 'speaker')}.", None


def _parse_listen_args(
    args: JsonObject,
) -> tuple[JsonObject, str, str, audio_models.AudioModel | None] | str:
    raw_source = args.get("source")
    if not isinstance(raw_source, dict):
        return "Pass a source object with url, message_file_id, path, mac_path, or file_id."
    mode = (text(args, "mode") or "auto").lower()
    if mode not in {"auto", "transcript", "listen"}:
        return "mode must be 'auto', 'transcript', or 'listen'."
    active_audio = audio_models.in_use()
    if mode == "listen" and active_audio is None:
        return _NO_AUDIO_MODEL
    return cast(JsonObject, raw_source), mode, text(args, "question") or "", active_audio


async def listen_to_audio(args: JsonObject, context: ToolContext) -> str:
    parsed = _parse_listen_args(args)
    if isinstance(parsed, str):
        if (
            parsed == _NO_AUDIO_MODEL
            and (
                asked := missing_model.model_setup_card_instead(
                    context, "audio", "to listen to this audio clip"
                )
            )
            is not None
        ):
            return asked
        return tool_error(parsed)
    source, mode, question, active_audio = parsed
    loaded = await _resolve_source(source, context)
    if isinstance(loaded, str):
        return tool_error(loaded)
    name, media_type, content = loaded

    wants_listen = mode == "listen" or (
        mode == "auto" and bool(question) and active_audio is not None
    )
    clip = audio_providers.ListenInput(content=content, media_type=media_type, question=question)
    result: JsonObject = {"name": name, "media_type": media_type, "note": FROM_OTHERS}
    parts: list[str] = []

    if wants_listen and active_audio is not None:
        if (error := await _listen_native(active_audio, clip, result)) is not None:
            return tool_error(error)
        parts.append(
            f"Listened to {name} with {active_audio.provider.name} ({active_audio.model})."
        )

    if mode != "listen" or not parts:
        part, error = await _add_transcript(context, clip, name, result)
        if part is not None:
            parts.append(part)
        elif not parts and error is not None:
            return tool_error(error)

    result["message"] = " ".join(parts)
    return json.dumps(result, ensure_ascii=False)


class _AudioSourceParams(BaseModel):
    message_file_id: str | None = Field(
        default=None,
        description="A chat-attached audio file's message_file_id.",
    )
    published_id: str | None = Field(
        default=None,
        description="A published file ID produced by Atlas.",
    )
    path: str | None = Field(
        default=None,
        description="A file path on the cloud computer (task folder or ~/...).",
    )
    mac_path: str | None = Field(
        default=None,
        description="A local audio file path on the user's computer.",
    )
    device_id: str | None = Field(
        default=None,
        description="Optional device ID when reading mac_path across multiple computers.",
    )
    file_id: str | None = Field(
        default=None,
        description="A Google Drive, OneDrive, or Slack file ID.",
    )
    message_id: str | None = Field(
        default=None,
        description="With attachment_id: an email attachment's message ID.",
    )
    attachment_id: str | None = Field(
        default=None,
        description="With message_id: an email attachment's attachment ID.",
    )
    account: str | None = Field(
        default=None,
        description="Optional connected account name for file_id or email attachments.",
    )
    url: str | None = Field(
        default=None,
        description=(
            "A public HTTPS audio file (.mp3, .m4a, .wav, ...), podcast enclosure,"
            " or web media URL (YouTube, Vimeo, Loom, X, SoundCloud, podcast page)."
        ),
    )


class _ListenToAudioParams(BaseModel):
    source: _AudioSourceParams = Field(
        description=(
            "Where the audio file lives: one of {url}, {message_file_id}, {path},"
            " {mac_path}, {file_id, account}, or {message_id, attachment_id, account}."
        ),
    )
    question: str | None = Field(
        default=None,
        description=(
            "Optional question about what to hear (tone, music, mood, background sounds,"
            " or specific moments). Uses the configured native Audio model when present."
        ),
    )
    mode: Literal["auto", "transcript", "listen"] | None = Field(
        default=None,
        description="Optional: 'auto' (default), 'transcript' (STT), or 'listen' (native audio).",
    )


_SCHEMA: JsonObject = schema_from_model(
    "Listen to or transcribe an audio file from any source: a chat upload (message_file_id),"
    " cloud computer file (path), user's computer file (mac_path), Google Drive / OneDrive /"
    " Slack / email attachment (file_id or message_id + attachment_id + account), or a public"
    " HTTPS audio or web media URL (url). Use mode='transcript' for fast speaker-diarized"
    " speech transcripts, mode='listen' with a question to hear music, tone, emotion,"
    " background sounds, or audio quality through the user's configured Audio model, or"
    " mode='auto'. Not for visual videos (use watchVideo) or long multi-question podcasts"
    " (use the listenAudio Subagent). Returns the file name, media type, timestamped"
    " transcript text with length and speaker count, and/or native audio analysis.",
    _ListenToAudioParams,
)

register(
    "ListenToAudio",
    _SCHEMA,
    listen_to_audio,
    ends_run=lambda call: call.ok and missing_model.made_a_model_setup_card(call.result),
    namespace="atlas",
    step=("read", "an audio file"),
    status="reading",
    from_others=True,
)
