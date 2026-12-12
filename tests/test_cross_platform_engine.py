"""Cross-platform engine regression tests: Windows, Linux, and macOS Intel/Apple Silicon."""

import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any

import pytest

from atlas import (
    cloud_computer_docker,
    config_coding_agents,
    config_profile,
    key_file,
    paths,
)
from atlas.api import engine_file_changes, engine_file_reach
from atlas.devices import local_folders
from atlas.integrations import canvas_compiler, document_office, mcp_stdio


def test_save_acp_harness_succeeds_without_os_fchmod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(os, "fchmod", raising=False)
    harness = config_coding_agents.AcpHarness(
        id="custom-win",
        name="Custom Win",
        command="custom-cli",
        args=("--acp",),
        state_dirs=(),
    )
    saved = config_coding_agents.save_acp_harness(harness)
    assert any(h.id == "custom-win" for h in saved)


def test_linux_secret_service_preserves_dbus_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    def fake_which(name: str) -> str | None:
        return "/usr/bin/secret-tool" if name == "secret-tool" else None

    monkeypatch.setattr("shutil.which", fake_which)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")

    captured: dict[str, str] = {}

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs.get("env") or {})
        return subprocess.CompletedProcess(cmd, 0, stdout="test-secret-key\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert key_file.linux_secret_service_vault_key() == "test-secret-key"
    assert captured["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/user/1000/bus"
    assert captured["XDG_RUNTIME_DIR"] == "/run/user/1000"


def test_from_home_handles_cross_drive_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_cross_mount(_path: str, _start: str) -> str:
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr(os.path, "relpath", raise_cross_mount)
    assert engine_file_reach.from_home("D:\\Docs\\Report.pdf", "C:\\Users\\Alice") == (
        "D:\\Docs\\Report.pdf"
    )


def test_root_of_matches_drive_root_and_case_folding() -> None:
    off = local_folders.OffLimits(
        roots=(),
        secrets={},
        mounted=None,
        atlas_home="/tmp/atlas",
        fold=str.lower,
        confined_to=None,
    )
    folder = local_folders.Folder("documents", "Documents", Path("/D"))
    reach = engine_file_reach.Reach(
        home="/C/Users/Alice",
        roots=[engine_file_reach.Root(folder, "/", "/")],
        on=frozenset({"documents"}),
        off_limits=off,
    )
    assert reach.root_of("/Reports/Q4.pdf") is not None


def test_startup_path_normalizes_separators() -> None:
    off = local_folders.OffLimits(
        roots=(),
        secrets={},
        mounted=None,
        atlas_home="/home/alice/.atlas",
        fold=str.lower,
        confined_to=None,
    )
    reach = engine_file_reach.Reach(
        home="/home/alice",
        roots=[],
        on=frozenset(),
        off_limits=off,
    )
    assert engine_file_changes._is_startup_path(  # pyright: ignore[reportPrivateUsage] - tests startup path normalization directly
        reach, "/home/alice/Start Menu/Programs/Startup/evil.bat"
    )


def test_pwd_keyerror_falls_back_in_arbitrary_uid_containers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX pwd only")
    import pwd

    def missing_uid(_uid: int) -> Any:
        raise KeyError("uid not found")

    monkeypatch.setattr(pwd, "getpwuid", missing_uid)
    monkeypatch.setenv("USER", "container-user")
    assert config_profile.profile_name() == "container-user"
    assert local_folders.account_home() == Path.home()


def test_windows_own_and_mcp_stdio_include_comspec() -> None:
    assert "COMSPEC" in paths.WINDOWS_OWN
    assert "COMSPEC" in mcp_stdio._SAFE_INHERITED_ENV  # pyright: ignore[reportPrivateUsage] - verifies Windows cmd shim env allowlist


def test_cloud_computer_docker_tar_marks_shell_scripts_executable(tmp_path: Path) -> None:
    script = tmp_path / "infra" / "cloud-computer" / "provision.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    script.chmod(0o644)
    (tmp_path / "cloud_computer").mkdir()
    (tmp_path / "cloud_computer" / "a.py").write_text("x = 1\n", encoding="utf-8")

    raw = cloud_computer_docker._source(tmp_path)  # pyright: ignore[reportPrivateUsage] - inspects packed tar permissions
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r") as tar:
        member = tar.getmember("infra/cloud-computer/provision.sh")
        assert member.mode == 0o755


def test_document_office_finds_mac_app_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_soffice = tmp_path / "soffice"
    fake_soffice.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "platform", "darwin")

    def no_which(_name: str) -> str | None:
        return None

    monkeypatch.setattr("shutil.which", no_which)
    monkeypatch.setattr(document_office, "_MAC_SOFFICE", fake_soffice)
    assert document_office._find_office(None) == str(fake_soffice)  # pyright: ignore[reportPrivateUsage] - tests macOS LibreOffice bundle fallback


def test_canvas_compiler_searches_paths_programs_for_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_paths: list[str | None] = []

    def fake_which(name: str, path: str | None = None) -> str | None:
        if name == "node":
            seen_paths.append(path)
        return None

    monkeypatch.setattr("shutil.which", fake_which)
    compiler = canvas_compiler._Compiler()  # pyright: ignore[reportPrivateUsage] - exercises node lookup fallback directly
    with pytest.raises(canvas_compiler.CompilerMissing):
        compiler._running()  # pyright: ignore[reportPrivateUsage] - exercises node lookup fallback directly
    assert seen_paths == [None, paths.PROGRAMS]
