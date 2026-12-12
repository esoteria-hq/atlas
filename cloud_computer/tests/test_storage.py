"""Capacity admission pauses new growth while keeping the files already saved, and disk
pressure sampling tracks soft/hard episodes with hysteresis and top-5 home entries."""

import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from fastapi.testclient import TestClient

from cloud_computer.storage import Storage

_GIB = 1024**3
_MIB = 1024**2


class _Usage(NamedTuple):
    total: int
    used: int
    free: int


def _stub_disk(monkeypatch: pytest.MonkeyPatch, usage: Callable[[], _Usage]) -> None:
    def _disk_usage(_path: Path | str) -> _Usage:
        return usage()

    monkeypatch.setattr(shutil, "disk_usage", _disk_usage)


def test_storage_at_its_reserve_keeps_the_existing_file(service: TestClient) -> None:
    owner = {"session_id": "quota", "task_id": "quota-task", "trigger": "chat"}
    saved = service.post("/files/write", json={**owner, "path": "work/keep.txt", "content": "keep"})
    assert saved.status_code == 200, saved.text
    policy = service.post("/storage/configure", json={"project_bytes": 4, "free_bytes": 1024**5})
    assert policy.status_code == 200, policy.text
    refused = service.post("/files/write", json={**owner, "path": "work/extra.txt", "content": "x"})
    assert refused.status_code == 400
    assert "reserve" in refused.json()["error"]
    kept = service.post("/files/read", json={"task_id": "quota-task", "path": "work/keep.txt"})
    assert kept.content == b"keep"


def test_fresh_ten_gib_disk_is_healthy_without_false_alarm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = Storage(tmp_path)
    _stub_disk(monkeypatch, lambda: _Usage(10 * _GIB, 2 * _GIB, 8 * _GIB))

    snapshot = storage.sample()

    assert snapshot.pressure == "ok"
    assert snapshot.episode_id is None
    assert snapshot.free_bytes == 8 * _GIB
    assert snapshot.total_bytes == 10 * _GIB
    assert snapshot.largest == ()


def test_disk_pressure_hysteresis_and_persisted_episodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = 8 * _GIB
    total = 10 * _GIB
    _stub_disk(monkeypatch, lambda: _Usage(total, total - free, free))
    storage = Storage(tmp_path)

    assert storage.sample().pressure == "ok"

    free = int(1.2 * _GIB)
    soft = storage.sample()
    assert soft.pressure == "soft"
    assert soft.episode_id is not None
    first_episode = soft.episode_id

    free = int(1.8 * _GIB)
    still_soft = storage.sample()
    assert still_soft.pressure == "soft"
    assert still_soft.episode_id == first_episode

    free = 400 * _MIB
    hard = storage.sample()
    assert hard.pressure == "hard"
    assert hard.episode_id == first_episode

    restarted = Storage(tmp_path)
    free = 600 * _MIB
    still_hard = restarted.sample()
    assert still_hard.pressure == "hard"
    assert still_hard.episode_id == first_episode

    free = 900 * _MIB
    back_to_soft = restarted.sample()
    assert back_to_soft.pressure == "soft"
    assert back_to_soft.episode_id == first_episode

    free = int(2.5 * _GIB)
    recovered = restarted.sample()
    assert recovered.pressure == "ok"
    assert recovered.episode_id is None

    free = int(1.0 * _GIB)
    second = restarted.sample()
    assert second.pressure == "soft"
    assert second.episode_id is not None
    assert second.episode_id != first_episode


def test_largest_home_entries_top_five_and_skips_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"z" * 10_000)
    (home / "symlink-file.bin").symlink_to(outside)
    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "huge.bin").write_bytes(b"q" * 20_000)
    (home / "symlink-dir").symlink_to(outside_dir)

    for index, size in enumerate((100, 500, 300, 700, 200, 900), start=1):
        (home / f"file-{index}.bin").write_bytes(b"x" * size)
    folder = home / "big-folder"
    folder.mkdir()
    (folder / "a.bin").write_bytes(b"a" * 600)
    (folder / "b.bin").write_bytes(b"b" * 550)
    os.symlink(outside, folder / "inner-link.bin")

    _stub_disk(monkeypatch, lambda: _Usage(10 * _GIB, 9 * _GIB, 1 * _GIB))
    snapshot = Storage(tmp_path).sample()

    assert snapshot.pressure == "soft"
    assert [(each.path, each.bytes, each.kind) for each in snapshot.largest] == [
        ("big-folder", 1150, "folder"),
        ("file-6.bin", 900, "file"),
        ("file-4.bin", 700, "file"),
        ("file-2.bin", 500, "file"),
        ("file-3.bin", 300, "file"),
    ]


def test_storage_route_reports_disk_pressure_and_largest_entries(
    service: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = data_dir / "home"
    home.mkdir(exist_ok=True)
    (home / "archive.tar").write_bytes(b"a" * 4096)
    _stub_disk(monkeypatch, lambda: _Usage(10 * _GIB, 9 * _GIB, 1 * _GIB))

    response = service.get("/storage")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pressure"] == "soft"
    assert body["episode_id"]
    assert body["free_bytes"] == 1 * _GIB
    assert body["total_bytes"] == 10 * _GIB
    assert body["largest"][0]["path"] == "archive.tar"
    assert body["largest"][0]["bytes"] == 4096
    assert body["largest"][0]["kind"] == "file"
