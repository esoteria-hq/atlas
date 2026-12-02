"""The desktop's log, sent to the user's own Atlas server when the user asks (Help, Send logs to
Esoteria) and kept there privately beside the crash reports, the newest KEPT_LOGS uploads of it,
for the developer to read (docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md).
The desktop sends its log files as they are written, credentials already scrubbed, gzipped."""

import logging

from fastapi import FastAPI, Request

from atlas import config, paths
from atlas.api.contracts.desktop_logs import DesktopLogsReceipt
from atlas.api.desktop_uploads import Kept, keep_upload

logger = logging.getLogger(__name__)

# The desktop keeps at most four 5 MB log files (desktop/src/main/log-file.ts), a tenth of that
# gzipped; the crash reports' 10 MiB is room to spare.
MAX_LOGS_BYTES = 10 * 1024 * 1024
KEPT_LOGS = 10


def add_desktop_log_routes(app: FastAPI) -> None:
    @app.post("/client/logs")
    async def keep_logs(request: Request) -> DesktopLogsReceipt:
        name, size = await keep_upload(
            request,
            Kept(
                folder=paths.desktop_logs_dir(),
                suffix=".log.gz",
                max_bytes=MAX_LOGS_BYTES,
                newest=KEPT_LOGS,
                too_big="Desktop logs are at most 10 MiB, gzipped.",
                empty="The desktop logs are empty.",
                starts=b"\x1f\x8b",
                not_it="Desktop logs are sent gzipped.",
            ),
        )
        logger.info(
            "kept desktop logs for profile %s: %d bytes as %s",
            config.profile_name(),
            size,
            name,
        )
        return DesktopLogsReceipt(id=name)
