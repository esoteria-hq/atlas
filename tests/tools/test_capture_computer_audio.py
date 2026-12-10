"""`CaptureComputerAudio`: bounded audio capture on Cloud Computer and Self-Hosted Docker."""

from pathlib import Path

import pytest

import atlas.tools.computer_audio as computer_audio
from atlas.tools.registry import subagent_manifest
from atlas.tools.toolsets import TOOLSETS, drives_the_screen
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def test_capture_computer_audio_is_offered_to_chat_and_computer_use_beside_record_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ATLAS_AUDIO_SINK", raising=False)
    monkeypatch.delenv("PULSE_SINK", raising=False)
    assert not computer_audio.audio_capture_available()

    monkeypatch.setenv("ATLAS_AUDIO_SINK", "atlas_sink")
    assert computer_audio.audio_capture_available()

    monkeypatch.delenv("ATLAS_AUDIO_SINK", raising=False)
    name_cloud_computer()
    assert computer_audio.audio_capture_available()
    assert "CaptureComputerAudio" in set(TOOLSETS["chat"])
    assert "CaptureComputerAudio" in set(TOOLSETS["child"])
    assert "CaptureComputerAudio" in subagent_manifest("computerUse").gives
    assert "CaptureComputerAudio" not in drives_the_screen()


def test_capture_computer_audio_saves_on_cloud_computer_unpublished_by_default(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/audio-clip.opus", b"OggS-captured-audio")

    result = run_tool(
        fake_openai,
        rpc,
        "CaptureComputerAudio",
        {"seconds": 45, "format": "opus", "silence_seconds": 3.5},
    )

    assert "error" not in result.result, result.result
    assert result.result["status"] == "completed"
    assert result.result["path"] == "downloads/audio-clip.opus"
    assert result.result["size"] == len(b"OggS-captured-audio")
    assert result.result["partial"] is False
    assert rpc.call("artifact.list")["files"] == []
    [asked] = [r for r in fake_cloud_computer.asked() if r.path == "/computer/audio"]
    assert asked.body["seconds"] == 45
    assert asked.body["format"] == "opus"
    assert asked.body["silence_seconds"] == 3.5


def test_capture_computer_audio_publishes_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/audio-clip.mp3", b"ID3-captured-audio")

    result = run_tool(
        fake_openai,
        rpc,
        "CaptureComputerAudio",
        {"seconds": 999, "publish": True},
    )

    assert "error" not in result.result, result.result
    assert result.result["path"] == "downloads/audio-clip.mp3"
    assert result.result["file"]["name"] == "audio-clip.mp3"
    assert result.result["retained"]["published_id"] == result.result["file"]["id"]
    [asked] = [r for r in fake_cloud_computer.asked() if r.path == "/computer/audio"]
    assert asked.body["seconds"] == 300
    assert len(rpc.call("artifact.list")["files"]) == 1


def test_capture_computer_audio_stop_flushes_and_retains_partial_when_published(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("downloads/audio-clip.mp3", b"ID3-partial-audio")
    fake_cloud_computer.audio_active = True
    fake_openai.reply(
        ToolCall("CaptureComputerAudio", {"seconds": 120, "publish": True}, call_id="audio-call")
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Capture the playing audio"})
    assert fake_cloud_computer.audio_started.wait(HANG_GUARD)
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    rpc.call("task.stop", {"task_id": task["id"]})
    rpc.events_until_complete()

    assert any(r.path == "/computer/audio/stop" for r in fake_cloud_computer.requests)
    files = rpc.call("artifact.list")["files"]
    assert len(files) == 1 and files[0]["name"] == "audio-clip.mp3"


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({"format": "wav"}, "mp3"),
        ({"silence_seconds": 0}, "greater than 0"),
        ({"silence_seconds": 61}, "at most 60"),
        ({"silence_seconds": True}, "number"),
    ],
)
def test_capture_computer_audio_rejects_invalid_arguments(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    args: dict[str, object],
    expected: str,
) -> None:
    name_cloud_computer()
    result = run_tool(fake_openai, rpc, "CaptureComputerAudio", args)
    assert "error" in result.result
    assert expected in str(result.result.get("error", ""))
    assert not any(r.path == "/computer/audio" for r in fake_cloud_computer.requests)


def test_capture_computer_audio_captures_local_virtual_sink_in_self_hosted_docker(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_AUDIO_SINK", "atlas_sink")

    def fake_local_ffmpeg(
        monitor: str,
        _seconds: int,
        output: Path,
        *,
        audio_format: str,
        silence_seconds: float | None,
    ) -> list[str]:
        assert monitor == "atlas_sink.monitor"
        assert audio_format == "mp3"
        assert silence_seconds is None
        return [
            "/usr/bin/ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.4",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            str(output),
        ]

    monkeypatch.setattr(computer_audio, "_local_ffmpeg_arguments", fake_local_ffmpeg)

    result = run_tool(fake_openai, rpc, "CaptureComputerAudio", {"seconds": 5})

    assert "error" not in result.result, result.result
    assert result.result["status"] == "completed"
    assert result.result["size"] > 0
    assert result.result["file"]["name"] == "computer-audio.mp3"
    assert len(rpc.call("artifact.list")["files"]) == 1
