"""A document worker stopped at its time limit leaves nothing it started running: not the office
program it was converting with, nor what that program started. A stand-in LibreOffice starts a
grandchild, writes its pid and never answers."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from atlas import paths
from atlas.document_models import Block, DocumentSpec
from atlas.integrations import document_runtime
from tests.waits import until

_STAND_IN = """import subprocess, sys, time
grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3600)"])
with open(%s, "w") as pids:
    pids.write(f"{grandchild.pid}")
time.sleep(3600)
"""


def _stand_in_office(folder: Path, pids: Path) -> None:
    script = folder / "office.py"
    script.write_text(f"#!{sys.executable}\n" + _STAND_IN % json.dumps(str(pids)))
    script.chmod(0o755)
    for name in ("libreoffice", "soffice"):
        if sys.platform == "win32":
            (folder / f"{name}.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n')
        else:
            (folder / name).symlink_to(script)


def _running(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return code.value == 259  # STILL_ACTIVE
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists():
        return stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_worker_stopped_at_its_time_limit_leaves_no_grandchild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pids = tmp_path / "grandchild.pid"
    _stand_in_office(tmp_path, pids)
    monkeypatch.setattr(paths, "PROGRAMS", os.pathsep.join((str(tmp_path), paths.PROGRAMS)))
    monkeypatch.setattr(document_runtime, "LEAST_SECONDS", 0)
    # Long enough for the worker to start the office program; the program never answers.
    paths.config_file().write_text("file_reading:\n  timeout_seconds: 20\n")

    async def generate() -> None:
        made = asyncio.create_task(
            document_runtime.generate(
                DocumentSpec(name="note.doc", title="Pilot notes", blocks=[Block(text="Friday.")])
            )
        )
        await asyncio.to_thread(until, pids.exists)
        with pytest.raises(ValueError, match="exceeded its time limit"):
            await made

    asyncio.run(generate())

    grandchild = int(until(pids.read_text))
    until(lambda: not _running(grandchild))
