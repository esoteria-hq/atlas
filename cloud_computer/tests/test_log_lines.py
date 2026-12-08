"""The cloud computer service's log lines: one timestamped JSON object each."""

import json
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import httpx

from cloud_computer.keys import hash_of
from tests.conftest import KEY


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _wait_for_activity(port: int, process: subprocess.Popen[str]) -> None:
    activity = f"http://127.0.0.1:{port}/activity"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and process.poll() is None:
        try:
            answer = httpx.get(activity, headers={"Authorization": f"Bearer {KEY}"})
        except httpx.TransportError:
            time.sleep(0.2)
            continue
        assert answer.status_code == 200, answer.text
        return
    raise AssertionError(f"the service never answered on port {port} (exit {process.poll()})")


def test_serve_emits_timestamped_json_lines_for_uvicorn_and_app_logs(tmp_path: Path) -> None:
    key_hash = tmp_path / "key.sha256"
    key_hash.write_text(hash_of(KEY))
    bad_signer = tmp_path / "bad-signer.json"
    bad_signer.write_text("not-json")
    port = _free_port()
    started = datetime.now(UTC) - timedelta(seconds=1)
    served = subprocess.Popen(
        [
            *(sys.executable, "-c", "from cloud_computer.cli import main; main()"),
            *("serve", "--this-computer", "--port", str(port)),
            *("--data-dir", str(tmp_path / "atlas-chrome"), "--key-hash-file", str(key_hash)),
            *("--web-bot-auth-file", str(bad_signer)),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_activity(port, served)
        assert httpx.get(f"http://127.0.0.1:{port}/activity").status_code == 401
    finally:
        served.terminate()
        stdout, stderr = served.communicate(timeout=30)
    stopped = datetime.now(UTC) + timedelta(seconds=1)

    assert stdout == "", stdout
    raw_lines = [line for line in stderr.splitlines() if line.strip()]
    assert raw_lines, "expected startup and shutdown log lines on stderr"
    records: list[dict[str, object]] = []
    for raw in raw_lines:
        parsed: object = json.loads(raw)
        assert isinstance(parsed, dict), raw
        record = cast(dict[str, object], parsed)
        at = datetime.fromisoformat(str(record["at"]))
        assert at.tzinfo == UTC, record
        assert started <= at <= stopped, (started, at, stopped)
        assert {"at", "level", "logger", "message"} <= record.keys(), record
        records.append(record)

    assert any(
        record["logger"] == "uvicorn.error"
        and "Application startup complete." in str(record["message"])
        for record in records
    ), records
    assert any(
        record["logger"] == "cloud_computer.web_bot_auth"
        and record["level"] == "WARNING"
        and "Web Bot Auth is off" in str(record["message"])
        for record in records
    ), records
    assert not any(record["logger"] == "uvicorn.access" for record in records), records
