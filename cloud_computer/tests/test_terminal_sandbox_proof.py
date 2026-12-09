"""Differential tests checking `formal/terminal_sandbox/table.json` against real Python code."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from cloud_computer import cli_logins, terminal_sandbox
from cloud_computer.files import FileRefusal
from cloud_computer.workspaces import Workspaces

_TABLE = Path(__file__).resolve().parents[2] / "formal" / "terminal_sandbox" / "table.json"


def _load_table() -> dict[str, list[dict[str, Any]]]:
    return json.loads(_TABLE.read_text(encoding="utf-8"))


def test_clean_environment_matches_lean_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = _load_table()["env"]
    assert len(table) == 24
    for row in table:
        monkeypatch.setattr(os, "environ", {})
        kind = row["kind"]
        if kind == "serviceSecret":
            monkeypatch.setenv("SERVICE_SECRET_TOKEN", "super-secret")
            env = terminal_sandbox.clean_environment(tmp_path)
            assert ("SERVICE_SECRET_TOKEN" in env) is row["passed"]
            assert row["accepted"] is False
            continue
        if kind == "noProxy":
            monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
            env = terminal_sandbox.clean_environment(tmp_path)
            assert ("NO_PROXY" in env) is row["passed"]
            assert row["accepted"] is True
            continue
        if row["malformed"]:
            val = "http://[::1"
        else:
            auth = "user:pass@" if row["hasUserInfo"] else ""
            query = "?token=secret" if row["hasCredQuery"] else ""
            val = f"http://{auth}proxy.internal:8080/{query}"
        monkeypatch.setenv("HTTPS_PROXY", val)
        if row["accepted"]:
            env = terminal_sandbox.clean_environment(tmp_path)
            assert env.get("HTTPS_PROXY") == val
        else:
            with pytest.raises(FileRefusal):
                terminal_sandbox.clean_environment(tmp_path)


def test_seen_logins_matches_lean_table(tmp_path: Path) -> None:
    table = _load_table()["logins"]
    assert len(table) == 8
    for idx, row in enumerate(table):
        data = tmp_path / f"data-{idx}"
        home = tmp_path / f"home-{idx}"
        work = tmp_path / f"work-{idx}"
        dl = tmp_path / f"dl-{idx}"
        for d in (data, home, work, dl):
            d.mkdir(parents=True)
        seen: terminal_sandbox.InHome | terminal_sandbox.OldFolders = (
            terminal_sandbox.InHome(home, home)
            if row["task"] == "inHome"
            else terminal_sandbox.OldFolders(work, dl)
        )
        sandboxed = bool(row["sandboxed"])
        coding_job = bool(row["codingJob"])
        assert (terminal_sandbox._home_bound_over(seen, sandboxed=sandboxed) is not None) is row[
            "homeBoundOver"
        ]
        result = terminal_sandbox.seen_logins(
            data, seen, sandboxed=sandboxed, coding_job=coding_job
        )
        try:
            assert (result.bound is not None) is row["bindsAllUserLogins"]
            assert (result.environment.get("GIT_CONFIG_GLOBAL") == os.devnull) is row[
                "isolatesGitConfig"
            ]
            assert (result.hidden == cli_logins.HOME_FOLDERS) is row["hidesHomeFolders"]
        finally:
            for fd in result.descriptors():
                os.close(fd)


def test_sandbox_arguments_matches_lean_table(tmp_path: Path) -> None:
    table = _load_table()["sandbox"]
    assert len(table) == 4
    home = tmp_path / "home"
    work = tmp_path / "work"
    dl = tmp_path / "dl"
    for d in (home, work, dl):
        d.mkdir()
    for row in table:
        task: terminal_sandbox.InHome | terminal_sandbox.OldFolders = (
            terminal_sandbox.InHome(home, home)
            if row["task"] == "inHome"
            else terminal_sandbox.OldFolders(work, dl)
        )
        folders: list[tuple[int, str]] | tuple[()] = (
            [(42, ".codex")] if row["hasHomeFolders"] else ()
        )
        args = terminal_sandbox.sandbox_arguments(task, "true", home_folders=folders)
        bound = "--bind-fd" in args and "42" in args
        assert bound is row["bindsHomeFolders"]


def test_app_arguments_matches_lean_table(tmp_path: Path) -> None:
    table = _load_table()["app"]
    assert len(table) == 4
    base_args = terminal_sandbox.sandbox_arguments(
        terminal_sandbox.InHome(tmp_path, tmp_path), "libreoffice"
    )
    for idx, row in enumerate(table):
        ws_root = tmp_path / f"ws-{idx}"
        ws_root.mkdir()
        ws = Workspaces(ws_root)
        task_id: str | None = f"task-{idx}" if row["hasTaskId"] else None
        if task_id is not None and row["hasAuthorityFile"]:
            display_dir = ws.task_root(task_id) / "display"
            display_dir.mkdir(parents=True)
            (display_dir / "Xauthority").write_bytes(b"auth")
        if row["allowed"]:
            args, fd = terminal_sandbox.app_arguments(base_args, ws, task_id, 99)
            try:
                assert "/run/Xauthority" in args
            finally:
                os.close(fd)
        else:
            with pytest.raises(FileRefusal):
                terminal_sandbox.app_arguments(base_args, ws, task_id, 99)
