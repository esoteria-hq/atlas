"""A document worker stopped at its time limit leaves nothing it started running: not the office
program it converts with, nor what that program started. A stand-in worker starts a stand-in
office program, which starts one more process; each writes its pid, and none ever answers."""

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

# Started as the worker is (`-m ...`), it starts two processes below it, one under the other.
_STAND_IN = """import os, subprocess, sys, time
with open(%s, "a") as pids:
    pids.write(f"{os.getpid()}\\n")
below = 2 if sys.argv[1:2] == ["-m"] else int(sys.argv[1])
if below:
    subprocess.Popen([sys.executable, __file__, str(below - 1)])
time.sleep(3600)
"""


def _stand_in_worker(folder: Path, pids: Path) -> str:
    script = folder / "stand_in.py"
    script.write_text(f"#!{sys.executable}\n" + _STAND_IN % json.dumps(str(pids)))
    if sys.platform == "win32":
        program = folder / "stand_in.cmd"
        program.write_text(f'@"{sys.executable}" "{script}" %*\n')
        return str(program)
    script.chmod(0o755)
    return str(script)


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
    pids = tmp_path / "pids"
    monkeypatch.setattr(sys, "executable", _stand_in_worker(tmp_path, pids))
    monkeypatch.setattr(document_runtime, "LEAST_SECONDS", 0)
    # Long enough for the three to start; none ever answers.
    paths.config_file().write_text("file_reading:\n  timeout_seconds: 10\n")

    def started() -> list[int]:
        return [int(pid) for pid in pids.read_text().split()] if pids.exists() else []

    async def generate() -> bool:
        made = asyncio.create_task(
            document_runtime.generate(
                DocumentSpec(name="note.docx", title="Pilot notes", blocks=[Block(text="Friday.")])
            )
        )
        await asyncio.to_thread(until, lambda: len(started()) == 3 or made.done())
        three = len(started()) == 3
        with pytest.raises(ValueError, match="exceeded its time limit"):
            await made
        return three

    assert asyncio.run(generate()), "the stand-in worker didn't start its two processes in time"
    for pid in started():
        until(lambda pid=pid: not _running(pid))
