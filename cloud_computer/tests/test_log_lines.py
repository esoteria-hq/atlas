"""The cloud computer service's log lines: one timestamped JSON object each."""

import io
import json
import logging
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import httpx
import pytest
import uvicorn
from pydantic import SecretStr

import cloud_computer.app as app_module
from cloud_computer import log_lines
from cloud_computer.cli import main
from cloud_computer.held_fills import HeldFills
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


def _parse_lines(raw: str) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        parsed: object = json.loads(line)
        assert isinstance(parsed, dict), line
        records.append(cast(dict[str, object], parsed))
    return records


@pytest.fixture
def written() -> Iterator[io.StringIO]:
    lines = io.StringIO()
    restore = log_lines.configure(lines)
    try:
        yield lines
    finally:
        restore()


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
    records = _parse_lines(stderr)
    assert records, "expected startup and shutdown log lines on stderr"
    for record in records:
        at = datetime.fromisoformat(str(record["at"]))
        assert at.tzinfo == UTC, record
        assert started <= at <= stopped, (started, at, stopped)
        assert {"at", "level", "logger", "message"} <= record.keys(), record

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


def test_a_line_carries_its_utc_timestamp_level_logger_and_message(written: io.StringIO) -> None:
    before = datetime.now(UTC) - timedelta(seconds=1)
    logging.getLogger("cloud_computer.browsers").warning("Chrome exited with %d", 137)
    after = datetime.now(UTC) + timedelta(seconds=1)

    [line] = _parse_lines(written.getvalue())
    at = datetime.fromisoformat(str(line["at"]))
    assert at.tzinfo == UTC and before <= at <= after
    assert {key: line[key] for key in ("logger", "level", "message")} == {
        "logger": "cloud_computer.browsers",
        "level": "WARNING",
        "message": "Chrome exited with 137",
    }


def test_an_exception_goes_with_its_line(written: io.StringIO) -> None:
    try:
        raise ValueError("target closed")
    except ValueError:
        logging.getLogger("cloud_computer.browsers").exception("Chrome disconnected")

    [line] = _parse_lines(written.getvalue())
    assert line["level"] == "ERROR"
    assert line["message"] == "Chrome disconnected"
    assert "ValueError: target closed" in str(line["exception"])


def test_http_clients_say_only_what_went_wrong_and_service_info_stays(
    written: io.StringIO,
) -> None:
    for name in ("httpx", "httpx2", "httpcore", "httpcore2"):
        logging.getLogger(name).info("HTTP Request: GET http://127.0.0.1/json/version 200 OK")
        logging.getLogger(name).warning("%s failed", name)
    logging.getLogger("cloud_computer.browsers").info("Closed idle browser for task-1")

    assert [(line["logger"], line["message"]) for line in _parse_lines(written.getvalue())] == [
        ("httpx", "httpx failed"),
        ("httpx2", "httpx2 failed"),
        ("httpcore", "httpcore failed"),
        ("httpcore2", "httpcore2 failed"),
        ("cloud_computer.browsers", "Closed idle browser for task-1"),
    ]


def test_held_fills_still_suppresses_protocol_logs_when_configured(written: io.StringIO) -> None:
    fills = HeldFills()
    try:
        with fills.typing("target-1"):
            logging.getLogger("websockets.client").warning("secret-typing-729")
            logging.getLogger("cdp_use.client").warning("secret-typing-729")
        fills.filled("target-1", 1, SecretStr("secret-filled-729"))
        logging.getLogger("websockets.client").warning("secret-filled-729")
        logging.getLogger("cdp_use.client").warning("secret-filled-729")
    finally:
        fills.close()

    assert "secret-typing-729" not in written.getvalue()
    assert "secret-filled-729" not in written.getvalue()


def test_only_cloud_computer_and_uvicorn_error_emit_info_while_third_party_stays_at_warning(
    written: io.StringIO,
) -> None:
    allowed = ("cloud_computer.browsers", "uvicorn.error")
    third_party = (
        "browser_use.BrowserSession",
        "cdp_use.client",
        "bubus.service",
        "websockets.client",
        "httpx",
        "httpcore",
    )

    for name in allowed:
        logging.getLogger(name).info("%s info", name)
        logging.getLogger(name).warning("%s warning", name)
    for name in third_party:
        logging.getLogger(name).info('%s private info "PRIVATE-VALUE-XYZ"', name)
        logging.getLogger(name).warning("%s warning", name)

    records = _parse_lines(written.getvalue())
    for record in records:
        at = datetime.fromisoformat(str(record["at"]))
        assert at.tzinfo == UTC, record

    assert [(r["level"], r["message"]) for r in records] == [
        ("INFO", "cloud_computer.browsers info"),
        ("WARNING", "cloud_computer.browsers warning"),
        ("INFO", "uvicorn.error info"),
        ("WARNING", "uvicorn.error warning"),
        ("WARNING", "browser_use.BrowserSession warning"),
        ("WARNING", "cdp_use.client warning"),
        ("WARNING", "bubus.service warning"),
        ("WARNING", "websockets.client warning"),
        ("WARNING", "httpx warning"),
        ("WARNING", "httpcore warning"),
    ]
    assert {r["logger"] for r in records if r["level"] == "INFO"} == set(allowed)


def test_serve_restores_logger_levels_and_removes_handler_on_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = logging.getLogger()
    cloud_computer_logger = logging.getLogger("cloud_computer")
    uvicorn_error = logging.getLogger("uvicorn.error")
    original_levels = {
        root: root.level,
        cloud_computer_logger: cloud_computer_logger.level,
        uvicorn_error: uvicorn_error.level,
    }
    observed: dict[str, object] = {}

    def create_app(**_: object) -> object:
        return object()

    def run(*_: object, **__: object) -> None:
        observed["root_level"] = root.level
        observed["cloud_computer_level"] = cloud_computer_logger.level
        observed["uvicorn_error_level"] = uvicorn_error.level
        observed["handler_count"] = len(root.handlers)

    monkeypatch.setattr(app_module, "create_app", create_app)
    monkeypatch.setattr(uvicorn, "run", run)
    key = tmp_path / "key.sha256"
    key.write_text(hash_of(KEY))

    try:
        root.setLevel(logging.ERROR)
        cloud_computer_logger.setLevel(logging.DEBUG)
        uvicorn_error.setLevel(logging.CRITICAL)
        handlers_before = list(root.handlers)

        main(
            [
                "serve",
                "--this-computer",
                "--data-dir",
                str(tmp_path / "data"),
                "--key-hash-file",
                str(key),
            ]
        )

        assert observed == {
            "root_level": logging.WARNING,
            "cloud_computer_level": logging.INFO,
            "uvicorn_error_level": logging.INFO,
            "handler_count": len(handlers_before) + 1,
        }
        assert root.handlers == handlers_before
        assert root.level == logging.ERROR
        assert cloud_computer_logger.level == logging.DEBUG
        assert uvicorn_error.level == logging.CRITICAL
    finally:
        for logger, level in original_levels.items():
            logger.setLevel(level)


def test_configure_restore_resets_logger_levels_and_removes_handler() -> None:
    root = logging.getLogger()
    cloud_computer_logger = logging.getLogger("cloud_computer")
    uvicorn_error = logging.getLogger("uvicorn.error")
    original_levels = {
        root: root.level,
        cloud_computer_logger: cloud_computer_logger.level,
        uvicorn_error: uvicorn_error.level,
    }
    lines = io.StringIO()

    try:
        root.setLevel(logging.ERROR)
        cloud_computer_logger.setLevel(logging.WARNING)
        uvicorn_error.setLevel(logging.CRITICAL)
        handlers_before = list(root.handlers)

        restore = log_lines.configure(lines)
        try:
            assert root.level == logging.WARNING
            assert cloud_computer_logger.level == logging.INFO
            assert uvicorn_error.level == logging.INFO
            assert len(root.handlers) == len(handlers_before) + 1
        finally:
            restore()

        assert root.handlers == handlers_before
        assert root.level == logging.ERROR
        assert cloud_computer_logger.level == logging.WARNING
        assert uvicorn_error.level == logging.CRITICAL
        logging.getLogger("cloud_computer.browsers").error("after restore")
        assert lines.getvalue() == ""
    finally:
        for logger, level in original_levels.items():
            logger.setLevel(level)
