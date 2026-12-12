"""`atlas service`: unified service status, start, stop, restart, and logs across supervisors."""

import json
import subprocess
from pathlib import Path

import pytest

from atlas import paths, service_command
from atlas.cli import main


def test_service_docker_status_and_actions(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_IN_DOCKER", "1")
    monkeypatch.setattr(
        service_command,
        "probe_engine",
        lambda: (True, "Engine reachable at http://127.0.0.1:8700 (version 0.1.14)."),
    )

    main(["service", "status"])
    out = capsys.readouterr().out
    assert "Docker container" in out
    assert "Engine reachable" in out

    main(["service", "restart"])
    assert "docker restart atlas" in capsys.readouterr().out

    main(["service", "logs"])
    assert "docker logs atlas" in capsys.readouterr().out


def test_service_systemd_dispatches_systemctl_and_journalctl(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_IN_DOCKER", raising=False)
    monkeypatch.setattr(service_command, "detect_supervisor", lambda: "systemd")
    monkeypatch.setattr(
        service_command,
        "probe_engine",
        lambda: (True, "Engine reachable at http://127.0.0.1:8700 (version 0.1.14)."),
    )
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], *, check_output: bool = False) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")

    monkeypatch.setattr(service_command, "run_subprocess", fake_run)

    main(["service", "status"])
    assert "systemd" in capsys.readouterr().out
    assert calls[-1] == ["systemctl", "--user", "is-active", "atlas.service"]

    main(["service", "restart"])
    assert calls[-1] == ["systemctl", "--user", "restart", "atlas.service"]

    main(["service", "logs", "-n", "25"])
    assert calls[-1] == [
        "journalctl",
        "--user",
        "-u",
        "atlas.service",
        "-n",
        "25",
        "--no-pager",
    ]


def test_service_processes_tails_engine_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_IN_DOCKER", raising=False)
    monkeypatch.setenv("ATLAS_INSTALL_DIR", str(tmp_path))
    monkeypatch.setattr(service_command, "detect_supervisor", lambda: "processes")
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "engine.log").write_text("line1\nline2\nline3\n", encoding="utf-8")

    main(["service", "logs", "-n", "2"])
    assert capsys.readouterr().out == "line2\nline3\n"


def test_service_launchd_and_schtasks_commands(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_IN_DOCKER", raising=False)
    monkeypatch.setattr(service_command, "probe_engine", lambda: (True, "Engine reachable."))
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], *, check_output: bool = False) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(service_command, "run_subprocess", fake_run)
    monkeypatch.setattr(service_command, "detect_supervisor", lambda: "launchd")
    monkeypatch.setattr(service_command, "mac_domain", lambda: "user/501")

    main(["service", "restart"])
    assert calls[-1] == ["launchctl", "kickstart", "-k", "user/501/ai.esoteria.atlas"]

    monkeypatch.setattr(service_command, "detect_supervisor", lambda: "schtasks")
    monkeypatch.setattr("getpass.getuser", lambda: "alice")
    main(["service", "status"])
    assert "Atlas engine (alice)" in capsys.readouterr().out
    assert calls[-1] == ["schtasks.exe", "/Query", "/TN", "Atlas engine (alice)"]


def test_service_probe_prefers_client_here_over_remote_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.client_here_file().write_text(
        json.dumps({"server_url": "http://127.0.0.1:8715", "token": "local-tok"}),
        encoding="utf-8",
    )
    paths.client_file().write_text(
        json.dumps({"server_url": "http://100.64.0.9:8700", "token": "remote-tok"}),
        encoding="utf-8",
    )
    probed: list[str] = []

    class _FakeResp:
        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"version":"0.1.14"}'

    def fake_urlopen(req: object, timeout: float = 2.0) -> _FakeResp:
        probed.append(getattr(req, "full_url", ""))
        return _FakeResp()

    monkeypatch.setattr(service_command, "urlopen", fake_urlopen)
    ok, detail = service_command.probe_engine()
    assert ok
    assert probed == ["http://127.0.0.1:8715/health"]
    assert "8715" in detail
