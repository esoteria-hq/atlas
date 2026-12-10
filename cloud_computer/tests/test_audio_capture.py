"""Virtual audio sink detection, unmuted Chrome, video+audio args, and /computer/audio routes."""

import asyncio
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import cloud_computer.audio_capture as audio_capture
import cloud_computer.captures as captures_module
from cloud_computer.audio_capture import (
    AudioCaptureOptions,
    AudioSink,
    active_audio_sink,
    audio_capture_arguments,
    audio_seconds,
    stop_audio_process,
    valid_audio,
)
from cloud_computer.capture_video import screen_recording_arguments
from cloud_computer.chrome import Chrome

_HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _non_empty(data: bytes) -> bool:
    return bool(data)


def _make_sine_audio(path: Path, *, audio_format: str) -> bytes:
    codec = (
        ["-c:a", "libopus", "-b:a", "48k", "-f", "ogg"]
        if audio_format == "opus"
        else [
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "mp3",
        ]
    )
    subprocess.run(
        [
            "/usr/bin/ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.6",
            *codec,
            str(path),
        ],
        check=True,
    )
    return path.read_bytes()


def test_active_audio_sink_prefers_atlas_env_then_pulse_sink_and_normalizes_monitor() -> None:
    assert active_audio_sink(
        {"ATLAS_AUDIO_SINK": "atlas_sink", "PULSE_SINK": "other"}, probe_pactl=False
    ) == AudioSink(name="atlas_sink", monitor="atlas_sink.monitor")
    assert active_audio_sink({"PULSE_SINK": "virtual.monitor"}, probe_pactl=False) == AudioSink(
        name="virtual", monitor="virtual.monitor"
    )
    assert active_audio_sink({"ATLAS_AUDIO_SINK": "  "}, probe_pactl=False) is None
    assert active_audio_sink({"ATLAS_AUDIO_SINK": "-bad-flag"}, probe_pactl=False) is None
    assert active_audio_sink({"ATLAS_AUDIO_SINK": "bad sink name"}, probe_pactl=False) is None


def test_active_audio_sink_probes_pactl_for_atlas_or_null_sink_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_which(_name: str) -> str:
        return "/usr/bin/pactl"

    monkeypatch.setattr(audio_capture.shutil, "which", fake_which)
    outputs = iter(
        [
            "0\talsa_output.pci\tmodule-alsa-card.c\ts16le\tSUSPENDED\n"
            "1\tatlas_sink\tmodule-null-sink.c\ts16le\tIDLE\n",
            "0\talsa_output.pci\tmodule-alsa-card.c\ts16le\tSUSPENDED\n"
            "2\tcustom_null\tmodule-null-sink.c\ts16le\tIDLE\n",
            "0\talsa_output.pci\tmodule-alsa-card.c\ts16le\tSUSPENDED\n",
        ]
    )

    def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=["pactl"], returncode=0, stdout=next(outputs))

    monkeypatch.setattr(audio_capture.subprocess, "run", fake_run)

    assert active_audio_sink({}, probe_pactl=True) == AudioSink("atlas_sink", "atlas_sink.monitor")
    assert active_audio_sink({}, probe_pactl=True) == AudioSink(
        "custom_null", "custom_null.monitor"
    )
    assert active_audio_sink({}, probe_pactl=True) is None


def test_audio_capture_arguments_for_mp3_opus_and_silence_stop(tmp_path: Path) -> None:
    mp3 = audio_capture_arguments(
        "atlas_sink.monitor",
        45,
        tmp_path / "clip.mp3",
        AudioCaptureOptions(audio_format="mp3", max_bytes=1_000_000),
    )
    assert mp3[:8] == [
        "/usr/bin/ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "pulse",
        "-i",
        "atlas_sink.monitor",
    ]
    assert "-t" in mp3 and mp3[mp3.index("-t") + 1] == "45"
    assert "libmp3lame" in mp3 and "-fs" in mp3 and mp3[mp3.index("-fs") + 1] == "1000000"
    assert "-af" not in mp3

    opus = audio_capture_arguments(
        "atlas_sink.monitor",
        30,
        tmp_path / "clip.opus",
        AudioCaptureOptions(audio_format="opus", silence_seconds=3.5),
    )
    assert "libopus" in opus and "ogg" in opus
    assert "-af" in opus
    assert "silenceremove=stop_periods=1:stop_duration=3.5:stop_threshold=-50dB" in opus

    with pytest.raises(ValueError, match="duration"):
        audio_capture_arguments("atlas_sink.monitor", 301, tmp_path / "bad.mp3")
    with pytest.raises(ValueError, match="monitor"):
        audio_capture_arguments("-invalid", 10, tmp_path / "bad.mp3")


@pytest.mark.skipif(not _HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_valid_audio_and_audio_seconds_with_real_ffmpeg_outputs(tmp_path: Path) -> None:
    mp3_path = tmp_path / "tone.mp3"
    opus_path = tmp_path / "tone.opus"
    mp3_bytes = _make_sine_audio(mp3_path, audio_format="mp3")
    opus_bytes = _make_sine_audio(opus_path, audio_format="opus")

    assert valid_audio(mp3_bytes)
    assert valid_audio(opus_bytes)
    assert not valid_audio(b"")
    assert not valid_audio(b"not-real-audio-bytes")
    assert (audio_seconds(mp3_path) or 0) >= 0.4
    assert (audio_seconds(opus_path) or 0) >= 0.4
    assert audio_seconds(tmp_path / "missing.mp3") is None


def test_stop_audio_process_sends_sigint_and_kills_stuck_process() -> None:
    async def check() -> tuple[bool, bool]:
        graceful = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import signal, time; signal.signal(signal.SIGINT, lambda *_: exit(0)); time.sleep(10)",
        )
        await asyncio.sleep(0.1)
        clean = await stop_audio_process(graceful, grace_seconds=2.0)

        stubborn = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN); time.sleep(10)",
        )
        await asyncio.sleep(0.1)
        forced = await stop_audio_process(stubborn, grace_seconds=0.2)
        return clean, forced

    clean, forced = asyncio.run(check())
    assert clean is True
    assert forced is False


def test_chrome_unmutes_and_passes_pulse_sink_when_virtual_sink_is_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_AUDIO_SINK", raising=False)
    monkeypatch.delenv("PULSE_SINK", raising=False)

    muted_args, muted_env = Chrome(
        tmp_path / "p1", headless=True, executable=Path("chrome")
    ).command("linux")
    assert "--headless=new" in muted_args
    assert "--mute-audio" in muted_args
    assert "PULSE_SINK" not in muted_env

    monkeypatch.setenv("ATLAS_AUDIO_SINK", "atlas_sink")
    unmuted_args, unmuted_env = Chrome(
        tmp_path / "p2", headless=True, executable=Path("chrome")
    ).command("linux")
    assert "--headless=new" in unmuted_args
    assert "--mute-audio" not in unmuted_args
    assert unmuted_env["PULSE_SINK"] == "atlas_sink"
    assert unmuted_env["ATLAS_AUDIO_SINK"] == "atlas_sink"


def test_screen_recording_arguments_include_pulse_audio_when_sink_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "demo.mp4"
    monkeypatch.setenv("ATLAS_AUDIO_SINK", "atlas_sink")
    with_audio = screen_recording_arguments(":99", 15, output)
    assert "-f" in with_audio and "pulse" in with_audio
    assert "atlas_sink.monitor" in with_audio
    assert "-c:a" in with_audio and "aac" in with_audio and "96k" in with_audio
    assert "-an" not in with_audio

    monkeypatch.delenv("ATLAS_AUDIO_SINK", raising=False)
    monkeypatch.delenv("PULSE_SINK", raising=False)
    monkeypatch.setattr("cloud_computer.capture_video.active_audio_sink", lambda: None)
    silent = screen_recording_arguments(":99", 15, output)
    assert "-an" in silent
    assert "pulse" not in silent


def test_computer_audio_route_validates_bounds_and_requires_sink(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = {"session_id": "audio-s", "task_id": "audio-task", "trigger": "chat"}
    too_long = service.post(
        "/computer/audio", json={**owner, "recording_id": "rec-1", "seconds": 301}
    )
    assert too_long.status_code == 422

    monkeypatch.setattr(captures_module, "active_audio_sink", lambda: None)
    no_sink = service.post("/computer/audio", json={**owner, "recording_id": "rec-2", "seconds": 5})
    assert no_sink.status_code == 400
    assert "virtual audio sink" in no_sink.json()["error"]


def test_computer_audio_route_records_and_retains_valid_mp3(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = {"session_id": "audio-s", "task_id": "audio-task", "trigger": "chat"}
    monkeypatch.setattr(
        captures_module,
        "active_audio_sink",
        lambda: AudioSink("atlas_sink", "atlas_sink.monitor"),
    )

    def synthetic_ffmpeg(
        _monitor: str,
        seconds: int,
        descriptor: int,
        **_kwargs: Any,
    ) -> list[str]:
        if not _HAS_FFMPEG:
            return [
                sys.executable,
                "-c",
                f"import os; os.write({descriptor}, b'ID3stub-mp3-audio-payload')",
            ]
        return [
            "/usr/bin/ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={min(seconds, 1)}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            f"/proc/self/fd/{descriptor}",
        ]

    monkeypatch.setattr(captures_module, "audio_capture_fd_arguments", synthetic_ffmpeg)
    if not _HAS_FFMPEG:
        monkeypatch.setattr(captures_module, "valid_audio", _non_empty)

    started = service.post(
        "/computer/audio",
        json={**owner, "recording_id": "audio-clip-1", "seconds": 2, "format": "mp3"},
    )
    assert started.status_code == 200, started.text
    conflict = service.post(
        "/computer/audio",
        json={**owner, "recording_id": "audio-clip-1", "seconds": 5, "format": "mp3"},
    )
    assert conflict.status_code == 409

    deadline = time.monotonic() + 10.0
    status = started.json()
    while status["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.1)
        status = service.post(
            "/computer/audio/status", json={**owner, "recording_id": "audio-clip-1"}
        ).json()

    assert status["status"] == "completed", status
    assert status["path"].startswith("downloads/audio-") and status["path"].endswith(".mp3")
    assert status["size"] > 0 and status["digest"]

    read = service.post("/files/read", json={"task_id": "audio-task", "path": status["path"]})
    assert read.status_code == 200
    assert valid_audio(read.content) if _HAS_FFMPEG else bool(read.content)


def test_computer_audio_route_stop_flushes_and_retains_partial_mp3(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = {"session_id": "audio-s", "task_id": "audio-task", "trigger": "chat"}
    monkeypatch.setattr(
        captures_module,
        "active_audio_sink",
        lambda: AudioSink("atlas_sink", "atlas_sink.monitor"),
    )

    def realtime_ffmpeg(
        _monitor: str,
        _seconds: int,
        descriptor: int,
        **_kwargs: Any,
    ) -> list[str]:
        if not _HAS_FFMPEG:
            script = (
                "import os, signal, time; "
                f"os.write({descriptor}, b'ID3stub-partial-mp3-audio'); "
                "signal.signal(signal.SIGINT, lambda *_: exit(0)); "
                "time.sleep(10)"
            )
            return [sys.executable, "-c", script]
        return [
            "/usr/bin/ffmpeg",
            "-y",
            "-v",
            "error",
            "-re",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=520:duration=10",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            f"/proc/self/fd/{descriptor}",
        ]

    monkeypatch.setattr(captures_module, "audio_capture_fd_arguments", realtime_ffmpeg)
    if not _HAS_FFMPEG:
        monkeypatch.setattr(captures_module, "valid_audio", _non_empty)
    started_stop = service.post(
        "/computer/audio",
        json={**owner, "recording_id": "audio-clip-stop", "seconds": 10, "format": "mp3"},
    )
    assert started_stop.status_code == 200, started_stop.text
    time.sleep(0.8)
    stopped = service.post(
        "/computer/audio/stop", json={**owner, "recording_id": "audio-clip-stop"}
    )
    assert stopped.status_code == 200, stopped.text
    body = stopped.json()
    assert body["status"] == "partial" and body["partial"] is True, body
    assert body["size"] > 0 and body["digest"]
    partial_read = service.post("/files/read", json={"task_id": "audio-task", "path": body["path"]})
    assert partial_read.status_code == 200 and (
        valid_audio(partial_read.content) if _HAS_FFMPEG else bool(partial_read.content)
    )
