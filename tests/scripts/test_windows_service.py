"""scripts/windows_service.py runs a self-hosted Atlas's program for its Windows task: with the
profile's keys and Python's UTF-8 mode in its environment, started again whenever it ends, and on
Windows gone with it however it is stopped."""

import ctypes
import json
import subprocess
import sys
from pathlib import Path

import pytest
import windows_service

from tests.waits import until

SCRIPT = Path(windows_service.__file__)


def test_a_key_files_lines_are_read_as_a_shell_sourcing_it_reads_plain_ones(tmp_path: Path) -> None:
    keys = tmp_path / "keys.env"
    keys.write_text(
        "# the Vault's\nATLAS_VAULT_KEY=abc=\n\nexport OPENAI_API_KEY=\"sk-1\"\r\nQUOTED='x y'\n"
    )

    assert windows_service.keys(keys) == {
        "ATLAS_VAULT_KEY": "abc=",
        "OPENAI_API_KEY": "sk-1",
        "QUOTED": "x y",
    }
    assert windows_service.keys(tmp_path / "none.env") == {}


class _Stop(Exception):
    pass


def test_the_program_starts_again_each_time_it_ends_with_the_keys_and_utf8_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "keys.env").write_text("ATLAS_VAULT_KEY=the-key\n")
    seen = tmp_path / "seen"
    program = (
        "import json, os; print(json.dumps({name: os.environ.get(name) for name in"
        " ('ATLAS_VAULT_KEY', 'PYTHONUTF8', 'ATLAS_HOME')} | {'cwd': os.getcwd(),"
        " 'first_on_path': os.environ['PATH'].split(os.pathsep)[0]}),"
        f" file=open({str(seen)!r}, 'a')); raise SystemExit(3)"
    )
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 2:
            raise _Stop

    monkeypatch.setattr(windows_service.time, "sleep", sleep)
    monkeypatch.setattr(windows_service, "_go_down_together", lambda: None)
    log = tmp_path / "logs" / "engine.log"

    with pytest.raises(_Stop):
        windows_service.main(
            ["--log", str(log), "--cwd", str(tmp_path), "--keys", str(tmp_path / "keys.env")]
            + ["--atlas-home", "C:/home/.atlas", "--path", str(tmp_path / "git" / "cmd")]
            + ["--", sys.executable, "-c", program]
        )

    runs = [json.loads(line) for line in seen.read_text().splitlines()]
    assert runs == 2 * [
        {
            "ATLAS_VAULT_KEY": "the-key",
            "PYTHONUTF8": "1",
            "ATLAS_HOME": "C:/home/.atlas",
            "cwd": str(tmp_path),
            "first_on_path": str(tmp_path / "git" / "cmd"),
        }
    ]
    assert all(0 < wait <= windows_service.AT_MOST_EVERY for wait in waits)
    assert log.read_text().count("it ended with exit code 3") == 2


def test_rotate_keeps_running_when_windows_holds_the_log_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "engine.log"
    log.write_bytes(b"x" * (windows_service.LOG_KEPT + 1))

    def locked(_src: Path, _dst: Path) -> None:
        raise PermissionError("file in use")

    monkeypatch.setattr(windows_service.os, "replace", locked)

    windows_service.rotate(log)
    assert log.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="a Job Object is Windows's")
def test_on_windows_what_it_runs_goes_when_it_is_stopped(tmp_path: Path) -> None:
    started = tmp_path / "started"
    program = (
        f"import os, time; open({str(started)!r}, 'w').write(str(os.getpid())); time.sleep(600)"
    )
    runner = subprocess.Popen(
        [sys.executable, str(SCRIPT), "--log", str(tmp_path / "log"), "--cwd", str(tmp_path)]
        + ["--", sys.executable, "-c", program]
    )
    pid = int(until(lambda: started.exists() and started.read_text()))

    runner.kill()
    runner.wait()

    assert until(lambda: _gone(pid))


def _gone(pid: int) -> bool:
    assert sys.platform == "win32"
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return True
    try:
        return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
