"""The desktop's log reaches the user's own Atlas server when the user sends it (Help, Send logs to
Esoteria), kept privately beside the crash reports, the newest few only."""

import gzip
import logging
import stat

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.api.desktop_logs import KEPT_LOGS, MAX_LOGS_BYTES

DESKTOP = {"X-Atlas-Client-Version": "0.1.5", "Content-Type": "application/gzip"}
LOG = gzip.compress(b"2026-11-16T09:00:00.000Z error [window] TypeError: rows\n")


def kept() -> list[str]:
    return sorted(path.name for path in paths.desktop_logs_dir().glob("*.log.gz"))


def test_the_desktop_sends_its_log_and_the_server_keeps_it_privately(
    client: TestClient, browser: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    assert browser.post("/client/logs", content=LOG).status_code == 401

    with caplog.at_level(logging.INFO, logger="atlas.api.desktop_logs"):
        response = client.post("/client/logs", content=LOG, headers=DESKTOP)

    assert response.status_code == 200
    [name] = kept()
    assert response.json() == {"id": name.removesuffix(".log.gz")}
    assert name.endswith("-0.1.5.log.gz")
    upload = paths.desktop_logs_dir() / name
    assert upload.read_bytes() == LOG
    assert stat.S_IMODE(upload.stat().st_mode) == 0o600
    assert stat.S_IMODE(paths.desktop_logs_dir().stat().st_mode) == 0o700
    [arrived] = [r for r in caplog.records if r.name == "atlas.api.desktop_logs"]
    assert arrived.levelno == logging.INFO
    said = arrived.getMessage()
    assert f"profile {config.profile_name()}" in said and f"{len(LOG)} bytes" in said


def test_logs_too_big_empty_or_not_gzipped_are_refused_and_nothing_is_kept(
    client: TestClient,
) -> None:
    too_big = client.post("/client/logs", content=b"x" * (MAX_LOGS_BYTES + 1), headers=DESKTOP)
    empty = client.post("/client/logs", content=b"", headers=DESKTOP)
    plain = client.post("/client/logs", content=b"a log line\n", headers=DESKTOP)

    assert (too_big.status_code, empty.status_code, plain.status_code) == (413, 400, 400)
    assert "at most 10 MiB" in too_big.json()["detail"]
    assert kept() == []
    assert list(paths.desktop_logs_dir().glob("*")) == []


def test_only_the_newest_uploads_are_kept(client: TestClient) -> None:
    sent = [
        client.post("/client/logs", content=gzip.compress(f"{n}".encode()), headers=DESKTOP).json()[
            "id"
        ]
        for n in range(KEPT_LOGS + 2)
    ]

    assert kept() == sorted(f"{id}.log.gz" for id in sent[2:])
