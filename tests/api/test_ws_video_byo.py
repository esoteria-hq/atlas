"""End-to-end /ws test: watching a video with a local model server (no GEMINI_API_KEY) extracts
keyframes via CompositeVideoTransport and posts them to the user's server."""

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

from atlas.harness import own_model
from atlas.integrations import video_providers
from atlas.integrations.video_providers import KeyCheck
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.fake_model_server import FakeModelServer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _sample_mp4() -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "demo.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=320x240:d=2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out),
            ],
            check=True,
        )
        return out.read_bytes()


def test_watchvideo_runs_on_local_model_server_without_gemini_key(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    async def fake_check_server(
        address: str, model: str, key: str | None = None
    ) -> tuple[KeyCheck, str]:
        return KeyCheck(True, f"Connected to {model}."), "http://127.0.0.1:11434/v1"

    monkeypatch.setattr(video_providers, "check_server", fake_check_server)

    local_llm = FakeOpenAI()
    local_llm.reply("A solid red screen for two seconds.")
    local_server = FakeModelServer(openai=local_llm)
    own_model.use_http(local_server)
    try:
        saved = rpc.call(
            "video.save_server",
            {"address": "http://127.0.0.1:11434", "model": "qwen2.5vl:7b"},
        )
        assert saved["works"] is True

        session = rpc.call("session.create")["session_id"]
        clip = _sample_mp4()
        file_id = upload(rpc, session, "demo.mp4", clip, "video/mp4", chunk=len(clip))
        fake_openai.reply(
            ToolCall(
                "Task",
                {
                    "subagent_type": "watchVideo",
                    "description": "Watch local demo",
                    "prompt": "Describe what is happening in the attached video, in detail.",
                    "file_attachments": [{"message_file_id": file_id}],
                },
                call_id="watch_local",
            ),
            when=lambda body: not is_side_call(body),
        )
        fake_openai.fallback_reply("It is a red screen.", when=lambda b: not is_side_call(b))

        send(rpc, session, "What is in this video?", [file_id])
        deadline = time.monotonic() + HANG_GUARD
        while True:
            listed = rpc.call("task.list")["tasks"]
            if listed and all(
                t["status"] in {"completed", "failed", "error", "stopped", "stuck"} for t in listed
            ):
                break
            assert time.monotonic() < deadline, [
                (t["id"], t["status"], t.get("error"), t.get("result")) for t in listed
            ]
            time.sleep(0.05)
        assert all(t["status"] == "completed" for t in listed), [
            (t["id"], t["status"], t.get("error"), t.get("result")) for t in listed
        ]

        assert len(local_llm.requests) == 1
        assert local_llm.requests[0]["model"] == "qwen2.5vl:7b"
        serialized = json.dumps(local_llm.requests[0])
        assert "data:image/jpeg;base64," in serialized
        assert "Frame timeline:" in serialized
        [child] = [t for t in listed if t["parent_id"]]
        assert child["result"] == "A solid red screen for two seconds."
    finally:
        own_model.use_http(None)
