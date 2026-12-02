"""Real graphical teaching: video capture of the task's display, publishing and deletion."""

import hashlib
import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


def verify_teaching(ask: Callable[..., tuple[int, dict[str, Any]]], key: str) -> None:
    """A demonstration excludes automation, records the task's screen as real video, logs the
    browser's pages, publishes both to ~/teach-sessions on Stop and deletes them on Discard,
    which leaves the user holding the task (`verify_discard_keeps_control`)."""
    identity = f"teaching-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat", "epoch": 1}
    request = {"id": identity, "task_id": identity, "epoch": 1}
    ask("/tasks/claim", owner, key, expect=200)
    ask("/browser/navigate", {**owner, "url": "https://example.com/"}, key, expect=200)
    try:
        answer = ask("/screen/teaching/start", {**request, "seconds": 3}, key, expect=200)[1]
        assert answer["status"] == "recording", answer
        ask("/computer/screenshot", owner, key, expect=409)
        deadline = time.monotonic() + 20
        while True:
            status, captured = ask("/screen/teaching/status", request, key)
            if status != 200 or captured.get("status") != "recording":
                break
            if time.monotonic() >= deadline:
                break
            time.sleep(0.25)
        assert status == 200 and captured["status"] == "captured", (status, captured)
        assert not captured["partial"], captured.get("detail")
        root = Path("/data/demonstrations") / hashlib.sha256(identity.encode()).hexdigest()
        assert root.stat().st_mode & 0o777 == 0o700
        finished = ask("/screen/teaching/finish", request, key, expect=200)[1]
        session = finished["session"]
        assert session and session.startswith("~/teach-sessions/teach-"), finished
        folder = Path("/data/home") / session.removeprefix("~/")
        video = folder / "demo.mp4"
        probe = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,codec_name,r_frame_rate:format=duration",
                "-of",
                "json",
                str(video),
            ],
            text=True,
        )
        streams = json.loads(probe)
        assert [s["codec_type"] for s in streams["streams"]] == ["video"], streams
        assert streams["streams"][0]["codec_name"] == "h264", streams
        assert streams["streams"][0]["r_frame_rate"] == "15/1", streams
        assert float(streams["format"]["duration"]) >= 2, streams
        told = json.loads((folder / "session.json").read_text())
        assert told["videoPath"] == f"{session}/demo.mp4", told
        assert any(page["url"].startswith("https://example.com") for page in told["pages"]), told
        assert ask("/screen/teaching/finish", request, key, expect=200)[1]["session"] == session
        ask("/screen/teaching/delete", request, key, expect=200)
        assert not folder.exists()
        assert sorted(p.name for p in root.iterdir()) == ["state.json"]
        ask("/screen/teaching/delete", request, key, expect=200)
    finally:
        ask("/tasks/delete", {**owner, "epoch": 0}, key)
    verify_discard_keeps_control(ask, key)


def verify_discard_keeps_control(ask: Callable[..., tuple[int, dict[str, Any]]], key: str) -> None:
    """Discard while recording deletes the video and leaves the user holding the task, as Grok
    Bot's Discard does; the engine's restart delete (`give_back`) gives it back to Atlas."""
    identity = f"discard-{time.time_ns()}"
    owner = {"session_id": identity, "task_id": identity, "trigger": "chat", "epoch": 1}
    ask("/tasks/claim", owner, key, expect=200)
    ask("/browser/navigate", {**owner, "url": "https://example.com/"}, key, expect=200)
    try:
        for name, give_back, holder in (("discard", False, "rep"), ("restart", True, "atlas")):
            demo = f"{identity}-{name}"
            request = {"id": demo, "task_id": identity, "epoch": 1}
            started = ask("/screen/teaching/start", request, key, expect=200)[1]
            assert started["control"]["holder"] == "rep", started
            root = Path("/data/demonstrations") / hashlib.sha256(demo.encode()).hexdigest()
            deadline = time.monotonic() + 20
            while not (root / "demo.mp4").exists() and time.monotonic() < deadline:
                time.sleep(0.25)
            before = sorted(p.name for p in root.iterdir())
            assert "demo.mp4" in before, before
            body = {**request, "give_back": True} if give_back else request
            ask("/screen/teaching/delete", body, key, expect=200)
            control = ask(f"/screen/control?task_id={identity}", None, key, expect=200)[1]
            status = ask("/screen/teaching/status", request, key, expect=200)[1]
            after = sorted(p.name for p in root.iterdir())
            print(f"      {name}: files {before} -> {after}, {started['control']} -> {control}")
            assert status["status"] == "cancelled", status
            assert after == ["state.json"], after
            assert control["holder"] == holder, (name, control)
            if holder == "rep":
                assert control["epoch"] == started["control"]["epoch"], (control, started)
                ask("/screen/hand-back", {"task_id": identity}, key, expect=200)
    finally:
        ask("/tasks/delete", {**owner, "epoch": 0}, key)
