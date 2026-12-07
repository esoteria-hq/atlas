"""The desktop's crash reports, sent to the user's own Atlas server and kept there privately, the
newest KEPT_CRASHES of them, for the developer to read
(docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md)."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request

from atlas import paths
from atlas.api.contracts.desktop_crashes import DesktopCrashReceipt
from atlas.api.desktop_uploads import Kept, keep_upload

# Electron's minidumps are a few hundred KB; a bigger one isn't a minidump.
MAX_CRASH_BYTES = 10 * 1024 * 1024
KEPT_CRASHES = 50


def add_desktop_crash_routes(app: FastAPI, clock: Callable[[], datetime]) -> None:
    @app.post("/client/crashes")
    async def keep_crash(request: Request) -> DesktopCrashReceipt:
        name, _ = await keep_upload(
            request,
            Kept(
                folder=paths.desktop_crashes_dir(),
                suffix=".dmp",
                max_bytes=MAX_CRASH_BYTES,
                newest=KEPT_CRASHES,
                too_big="A crash report is at most 10 MiB.",
                empty="The crash report is empty.",
            ),
            now=clock(),
        )
        return DesktopCrashReceipt(id=name)
