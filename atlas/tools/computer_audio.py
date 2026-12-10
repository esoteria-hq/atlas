"""Bounded computer audio capture from a virtual audio sink on the cloud computer or Docker."""

import asyncio
import hashlib
import json
import os
import re
import shutil
import signal
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from atlas import paths
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    NoAnswer,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_types import AudioCapture, audio_capture_from_response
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
from atlas.tools.cloud_computer_schemas import CAPTURE_COMPUTER_AUDIO
from atlas.tools.registry import (
    Effects,
    InARun,
    JsonObject,
    ToolContext,
    register,
    tool_error,
)

type AudioFormat = Literal["mp3", "opus"]

DEFAULT_SECONDS = 30
MAX_SECONDS = 300
MAX_SILENCE_SECONDS = 60.0
LOCAL_MAX_BYTES = 25_000_000
_SINK_NAME = re.compile(r"^[A-Za-z0-9_.:@-]+$")


def _local_audio_sink() -> str | None:
    for variable in ("ATLAS_AUDIO_SINK", "PULSE_SINK"):
        raw = os.environ.get(variable)
        if not raw:
            continue
        cleaned = raw.strip()
        if cleaned and not cleaned.startswith("-") and _SINK_NAME.fullmatch(cleaned):
            return cleaned if cleaned.endswith(".monitor") else f"{cleaned}.monitor"
    return None


def audio_capture_available() -> bool:
    """Offered whenever a cloud computer is configured or a local virtual audio sink is active."""
    return cloud_computer_configured() or _local_audio_sink() is not None


def _audio_format(args: JsonObject) -> AudioFormat:
    raw = text(args, "format")
    if raw is None:
        return "mp3"
    lowered = raw.lower()
    if lowered == "mp3":
        return "mp3"
    if lowered == "opus":
        return "opus"
    raise ValueError("format must be 'mp3' or 'opus'.")


def _silence_seconds(args: JsonObject) -> float | None:
    raw = args.get("silence_seconds")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise ValueError("silence_seconds must be a number between 0 and 60.")
    value = float(raw)
    if not 0 < value <= MAX_SILENCE_SECONDS:
        raise ValueError("silence_seconds must be greater than 0 and at most 60.")
    return value


def _local_ffmpeg_arguments(
    monitor: str,
    seconds: int,
    output: Path,
    *,
    audio_format: AudioFormat,
    silence_seconds: float | None,
) -> list[str]:
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    argv = [
        ffmpeg,
        "-y",
        "-v",
        "error",
        "-f",
        "pulse",
        "-i",
        monitor,
        "-t",
        str(seconds),
        "-ac",
        "1",
    ]
    if silence_seconds is not None:
        argv.extend(
            [
                "-af",
                f"silenceremove=stop_periods=1:stop_duration={silence_seconds:g}:stop_threshold=-50dB",
            ]
        )
    if audio_format == "opus":
        argv.extend(
            [
                "-ar",
                "48000",
                "-c:a",
                "libopus",
                "-b:a",
                "48k",
                "-fs",
                str(LOCAL_MAX_BYTES),
                "-f",
                "ogg",
            ]
        )
    else:
        argv.extend(
            [
                "-ar",
                "44100",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "64k",
                "-fs",
                str(LOCAL_MAX_BYTES),
                "-f",
                "mp3",
            ]
        )
    argv.append(str(output))
    return argv


async def _stop_local_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    try:
        process.send_signal(signal.SIGINT)
    except ProcessLookupError:
        return
    try:
        async with asyncio.timeout(10.0):
            await process.wait()
    except TimeoutError:
        process.kill()
        await process.wait()


def _local_ffmpeg_env() -> dict[str, str]:
    env = paths.program_environment()
    for name in ("PULSE_SINK", "PULSE_SERVER", "XDG_RUNTIME_DIR", "ATLAS_AUDIO_SINK"):
        if (value := os.environ.get(name)) is not None:
            env[name] = value
    return env


async def _capture_local_sink(
    monitor: str,
    seconds: int,
    audio_format: AudioFormat,
    silence_seconds: float | None,
    context: ToolContext,
) -> str:
    if context.run_state.task is None:
        return tool_error("Choose an active task to record audio.")
    partial = False
    with tempfile.TemporaryDirectory(prefix="atlas-audio-") as folder:
        output = Path(folder) / f"computer-audio.{audio_format}"
        argv = _local_ffmpeg_arguments(
            monitor, seconds, output, audio_format=audio_format, silence_seconds=silence_seconds
        )
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                env=_local_ffmpeg_env(),
            )
        except OSError as error:
            return tool_error(f"Couldn't start ffmpeg audio capture: {error}")
        try:
            await or_stop(context, process.wait())
        except (Stopped, asyncio.CancelledError):
            partial = True
            await asyncio.shield(_stop_local_process(process))
        if not output.is_file() or output.stat().st_size == 0:
            return tool_error("No playable audio was captured from the virtual audio sink.")
        content = output.read_bytes()
    file = published_files.publish(
        context.database,
        task_id=context.run_state.task.id,
        session_id=context.session_id,
        name=f"computer-audio.{audio_format}",
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=context.clock().timestamp(),
    )
    return json.dumps(
        {
            "status": "partial" if partial else "completed",
            "file": asdict(file),
            "retained": {"published_id": file.id, "expected_digest": file.digest},
            "size": len(content),
            "digest": file.digest,
            "partial": partial,
            "message": (
                f"Captured computer audio as {file.name} (published_id {file.id}; pass "
                "source={'published_id': ...} to ListenToAudio or listenAudio)."
            ),
        }
    )


async def _finish_cloud_audio(capture: AudioCapture, context: ToolContext, *, publish: bool) -> str:
    if (
        not capture.path
        or not capture.digest
        or capture.status == "failed"
        or context.run_state.task is None
    ):
        return tool_error(capture.detail or "No playable audio was saved.")
    if not publish:
        return json.dumps(
            {
                "status": capture.status,
                "path": capture.path,
                "size": capture.size,
                "digest": capture.digest,
                "partial": capture.partial,
                "message": capture.detail
                or (
                    f"Saved computer audio on the cloud computer at {capture.path}. "
                    "Pass this path to ListenToAudio or listenAudio."
                ),
            }
        )
    computer = computer_client(context)
    assert computer is not None
    current = tasks.find(context.database, context.run_state.task.id)
    if current is None:
        return tool_error("This task was deleted before audio publication.")
    owner = tasks.browser_owner(context.database, current)
    file = await publish_cloud_file(
        context.database,
        computer,
        current,
        capture.path,
        capture.digest,
        context.clock().timestamp(),
        source_task_id=owner.id,
        source_epoch=capture.epoch if capture.epoch is not None else owner.epoch,
    )
    return json.dumps(
        {
            "status": capture.status,
            "path": capture.path,
            "file": asdict(file),
            "retained": {"published_id": file.id, "expected_digest": file.digest},
            "size": capture.size,
            "digest": capture.digest,
            "partial": capture.partial,
            "message": capture.detail
            or (
                f"Published {file.name} (attach file.id {file.id} in SendToUser or pass "
                f"path {capture.path} to ListenToAudio)."
            ),
        }
    )


async def _collect_cloud_audio(
    answer: JsonObject, context: ToolContext, identity: str, *, publish: bool
) -> str:
    assert context.run_state.task is not None
    computer = computer_client(context)
    assert computer is not None
    owner = tasks.browser_owner(context.database, context.run_state.task)
    while answer["status"] == "running":
        await or_stop(
            context,
            asyncio.sleep(0.5),  # noqa: TID251 - polls the cloud computer's running audio capture
        )
        answer = await or_stop(
            context,
            computer.recordings.audio_retained(
                owner.id, owner.epoch, identity, session_id=owner.session_id
            ),
        )
    return await _finish_cloud_audio(audio_capture_from_response(answer), context, publish=publish)


async def _finalize_cloud_audio(
    computer: CloudComputer, context: ToolContext, identity: str, *, publish: bool
) -> str:
    async def finish() -> str:
        assert context.run_state.task is not None
        owner = tasks.browser_owner(context.database, context.run_state.task)
        answer = await computer.recordings.audio_retained(
            owner.id, owner.epoch, identity, session_id=owner.session_id, stop=True
        )
        return await _finish_cloud_audio(
            audio_capture_from_response(answer), context, publish=publish
        )

    try:
        return await asyncio.shield(finish())
    except (CloudComputerError, ValueError, OSError):
        return tool_error("Audio capture stopped. Saved cloud audio remains pending.")


async def _capture_cloud_audio(
    context: ToolContext,
    body: JsonObject,
    *,
    publish: bool,
) -> str:
    if context.run_state.task is None:
        return tool_error("Choose an active task to record audio.")
    computer = computer_client(context)
    if computer is None:
        return tool_error(NO_CLOUD_COMPUTER)
    identity = hashlib.sha256(
        f"{context.run_state.task.id}\0{context.run_state.tool_call_id}".encode()
    ).hexdigest()
    payload: JsonObject = {"recording_id": identity, **body}
    try:
        answer = await ask_cloud_computer(
            context, lambda client, asker: client.computer("audio", payload, asker)
        )
        return await _collect_cloud_audio(answer, context, identity, publish=publish)
    except (Stopped, asyncio.CancelledError):
        return await _finalize_cloud_audio(computer, context, identity, publish=publish)
    except NoAnswer as error:
        return tool_error(
            str(error), uncertain=True, task_id=context.run_state.task.id, recording_id=identity
        )
    except (CloudComputerError, ValueError, OSError) as error:
        return tool_error(str(error))


async def capture_computer_audio(args: JsonObject, context: ToolContext) -> str:
    """Capture bounded audio from the computer's virtual audio sink."""
    try:
        audio_format = _audio_format(args)
        silence_seconds = _silence_seconds(args)
    except ValueError as error:
        return tool_error(str(error))
    seconds = count(args, "seconds", DEFAULT_SECONDS, at_most=MAX_SECONDS)
    publish = args.get("publish") is True

    if not cloud_computer_configured():
        monitor = _local_audio_sink()
        if monitor is not None:
            return await _capture_local_sink(
                monitor, seconds, audio_format, silence_seconds, context
            )
        return tool_error(NO_CLOUD_COMPUTER)

    body: JsonObject = {"seconds": seconds, "format": audio_format}
    if silence_seconds is not None:
        body["silence_seconds"] = silence_seconds
    return await _capture_cloud_audio(context, body, publish=publish)


register(
    "CaptureComputerAudio",
    CAPTURE_COMPUTER_AUDIO,
    capture_computer_audio,
    check_fn=audio_capture_available,
    device="cloud computer",
    makes_file=True,
    namespace="cloud-computer",
    step=("record", "audio from the computer"),
    effects=Effects(scope_checked=True),
    in_a_run=InARun(honest_waiting=True),
    screen="screenshot",
)
