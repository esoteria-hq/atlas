"""`atlas service`: unified service status, start, stop, restart, and logs across supervisors."""

import json
from pathlib import Path

import pytest

from atlas import paths, service_command
from atlas.cli import main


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
