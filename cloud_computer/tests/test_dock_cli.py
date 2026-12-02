"""A refused dock command explains the failure on the user's display, not just stderr."""

import asyncio
import os
import sys
from pathlib import Path

from cloud_computer.browser import NotAllowed
from cloud_computer.dock import LAUNCH_SOCKET, serve_launches


def test_a_refused_dock_command_shows_the_reason_in_a_display_message(tmp_path: Path) -> None:
    notice = tmp_path / "notice.txt"
    executable = tmp_path / "xmessage"
    executable.write_text(
        f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\n"
        f"Path({str(notice)!r}).write_text(sys.stdin.read())\n"
    )
    executable.chmod(0o700)

    async def refused(app: str) -> None:
        raise NotAllowed("Take over to open apps from the dock.")

    async def exercise() -> tuple[int | None, str]:
        import tempfile

        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            socket = Path(folder) / "launch.sock"
            server = await serve_launches(socket, refused)
            try:
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-c",
                    "from cloud_computer.cli import main; main()",
                    "launch",
                    "files",
                    env={
                        **os.environ,
                        LAUNCH_SOCKET: str(socket),
                        "DISPLAY": ":79",
                        "PATH": str(tmp_path) + os.pathsep + os.environ.get("PATH", ""),
                    },
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, error = await asyncio.wait_for(process.communicate(), 10)
                return process.returncode, error.decode()
            finally:
                server.close()
                await server.wait_closed()

    code, error = asyncio.run(exercise())
    assert code != 0 and "Take over" in error
    assert notice.exists(), "The dock user saw no explanation."
    assert notice.read_text() == "refused: Take over to open apps from the dock."
