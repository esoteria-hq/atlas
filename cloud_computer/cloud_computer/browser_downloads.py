"""Task-owned transfer progress survives action requests; only completed bytes become files."""

import asyncio
import os
import stat
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any, cast

from cdp_use import CDPClient
from cdp_use.cdp.browser.events import DownloadProgressEvent, DownloadWillBeginEvent
from pydantic import ValidationError

from cloud_computer.browser_download_files import completed_files, discard, outcome, safe_name
from cloud_computer.browser_errors import ElementGone, NotAllowed
from cloud_computer.browser_startup import ReadySession, finish_cleanup
from cloud_computer.contracts import DownloadOutcome, Downloads, DownloadStatus


def retained_status(path: Path) -> Downloads:
    """Read bounded private metadata only; never allocate Chrome or resume an export."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return Downloads()
    try:
        with os.fdopen(descriptor, "rb") as stream:
            details = os.fstat(stream.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_size > 128_000:
                raise NotAllowed("Download metadata is not a bounded regular task record.")
            return Downloads.model_validate_json(stream.read(128_000))
    except (ValidationError, ValueError):
        raise NotAllowed("Download status could not be verified; no export was repeated.") from None


class Transfers:
    """One task browser's transfers into `downloads`, which Atlas names `named` and other tasks'
    browsers may share, kept in the task's own record in `root` so each download stays the task's
    own (`docs/adr/2026-10-22-task-download-observation-survives-action-requests.md`)."""

    def __init__(
        self,
        root: Path,
        downloads: Path,
        control_epoch: Callable[[], int],
        automation_allowed: Callable[[], bool],
        *,
        named: str = "downloads",
    ) -> None:
        self.downloads = downloads
        self.named = named
        self._control_epoch = control_epoch
        self._automation_allowed = automation_allowed
        self._authority: int | None = None
        self._owners: dict[str, int] = {}
        self._path = root / "browser-downloads.json"
        stored = retained_status(self._path)
        self._rows = {
            row.id: row.model_copy(
                update={
                    "state": "unknown",
                    "file": None,
                    "detail": "Transfer interrupted by browser recovery; do not repeat blindly.",
                }
            )
            if row.state == "progressing"
            else row
            for row in stored.downloads
        }
        self._omitted = stored.omitted
        self._client: CDPClient | None = None
        self._closing = False
        self._finishing: set[asyncio.Task[None]] = set()
        self._last_saved = 0.0

    async def bind(self, session: ReadySession) -> None:
        """Subscribe across HTTP requests, preserving SDK protocol handlers and task ownership."""
        await self.drain()
        self._authority = self._control_epoch() if self._automation_allowed() else None
        if self._client is not None:
            try:
                await self._client.send.Browser.getVersion()
                return
            except (ConnectionError, OSError, RuntimeError):
                client, self._client = self._client, None
                await finish_cleanup(client.stop())
                self._interrupted("Download observation disconnected; completion is uncertain.")
        assert session.cdp_url is not None
        client = CDPClient(session.cdp_url)
        try:
            await client.start()
            client.register.Browser.downloadWillBegin(self._download_started)
            client.register.Browser.downloadProgress(self._download_progressed)
            await self._behave(client)
        except BaseException:
            await finish_cleanup(client.stop())
            raise
        self._client = client
        self._closing = False
        listening = client._message_handler_task  # pyright: ignore[reportPrivateUsage] - browser_use's CDP client exposes no other way to see its reader stop
        if listening is not None:
            listening.add_done_callback(lambda _: self._observer_lost(client))
        self._save()

    async def reassert(self) -> None:
        """Downloads land in this task's downloads again, after a browser_run_code worker's
        Playwright set Chrome's download behavior to its own (`browser_run_code`)."""
        if self._client is not None:
            await self._behave(self._client)

    async def _behave(self, client: CDPClient) -> None:
        await client.send.Browser.setDownloadBehavior(
            params={
                "behavior": "allowAndName",
                "downloadPath": str(self.downloads),
                "eventsEnabled": True,
            }
        )

    def _download_started(
        self, info: DownloadWillBeginEvent, session_id: str | None = None
    ) -> None:
        self._start({"guid": info["guid"], "suggested_filename": info["suggestedFilename"]})

    def _download_progressed(
        self, info: DownloadProgressEvent, session_id: str | None = None
    ) -> None:
        self._progress(
            {
                "guid": info["guid"],
                "state": info["state"],
                "received_bytes": info["receivedBytes"],
                "total_bytes": info["totalBytes"],
            }
        )

    def status(self) -> Downloads:
        return Downloads(downloads=list(self._rows.values()), omitted=self._omitted)

    def arriving(self, before: set[str]) -> bool:
        """Whether a transfer that isn't one of `before` is still progressing."""
        return any(
            row.state == "progressing" and identity not in before
            for identity, row in self._rows.items()
        )

    def completed_after(
        self, before: set[str], fallback: Sequence[DownloadOutcome]
    ) -> list[DownloadOutcome]:
        """Include transfers completed during final page reading, without causal attribution."""
        files = {
            row.file.path: row.file
            for row in self._rows.values()
            if row.id not in before and row.file is not None
        }
        for file in fallback:
            files.setdefault(file.path, file)
        return list(files.values())[:20]

    def begin(self, name: str) -> str:
        """Create an owned browser-context receipt before one GET; never evict active transfers."""
        identity = uuid.uuid4().hex
        self._start({"guid": identity, "suggested_filename": name})
        if identity not in self._rows:
            raise NotAllowed("Transfer capacity or ownership is unavailable; no request was sent.")
        return identity

    def update(self, identity: str, received: int, total: int) -> None:
        self._progress(
            {
                "guid": identity,
                "received_bytes": received,
                "total_bytes": total,
                "state": "inProgress",
            }
        )
        if self._rows[identity].state != "progressing":
            raise ElementGone("Transfer ownership changed; completion is unverified.")

    async def complete(self, identity: str) -> None:
        # A cancelled thread waiter must not leave an unowned late file/status mutation.
        await finish_cleanup(self._finish(identity))

    def fail(self, identity: str, detail: str, *, unknown: bool = False) -> None:
        row = self._rows[identity]
        self._rows[identity] = row.model_copy(
            update={"state": "unknown" if unknown else "failed", "file": None, "detail": detail}
        )
        self._save()

    async def drain(self) -> None:
        """Join only finalization already triggered by Chrome, never wait for network transfer."""
        if self._finishing:
            await asyncio.shield(asyncio.gather(*tuple(self._finishing)))

    async def close(self) -> None:
        """After Chrome closes, retain interrupted identity with explicit uncertainty."""
        self._closing = True

        async def cleanup() -> None:
            try:
                await self.drain()
            finally:
                client, self._client = self._client, None
                try:
                    if client is not None:
                        await client.stop()
                finally:
                    self._interrupted("The browser closed before completion was confirmed.")
                    self._save()

        await finish_cleanup(cleanup())

    def _observer_lost(self, client: CDPClient) -> None:
        if self._closing or self._client is not client:
            return
        self._client = None
        self._interrupted("Download observation disconnected; completion is uncertain.")
        self._save()
        cleaning = asyncio.create_task(client.stop())
        self._finishing.add(cleaning)
        cleaning.add_done_callback(self._finishing.discard)

    def _interrupted(self, detail: str) -> None:
        for identity, row in self._rows.items():
            if row.state == "progressing":
                self._rows[identity] = row.model_copy(
                    update={"state": "unknown", "file": None, "detail": detail}
                )

    def _start(self, info: dict[str, Any]) -> None:
        if (
            not self._automation_allowed()
            or self._authority is None
            or self._control_epoch() != self._authority
        ):
            return
        guid = str(info.get("guid", ""))
        if (
            info.get("auto_download")
            or not guid
            or any(c not in "abcdefABCDEF0123456789-" for c in guid)
        ):
            return
        if guid in self._rows:
            return
        if len(self._rows) >= 50:
            finished = next(
                (key for key, row in self._rows.items() if row.state != "progressing"), None
            )
            if finished is None:
                self._omitted += 1
                self._save()
                return
            del self._rows[finished]
            self._owners.pop(finished, None)
            self._omitted += 1
        self._owners[guid] = self._authority
        self._rows[guid] = DownloadStatus(
            id=guid,
            name=safe_name(str(info.get("suggested_filename") or "download")),
            state="progressing",
        )
        self._save()

    def _progress(self, info: dict[str, Any]) -> None:
        guid = str(info.get("guid", ""))
        state = info.get("state")
        row = self._rows.get(guid)
        if row is None or row.state != "progressing":
            # Bytes no row will finish (the user's own during Take over, one past capacity)
            # would otherwise stay in downloads, which every command of the task can read.
            if state in ("canceled", "completed"):
                discard(self.downloads, guid)
            return
        if not self._automation_allowed() or self._control_epoch() != self._owners.get(guid):
            if state in ("canceled", "completed"):
                discard(self.downloads, guid)
            self._rows[guid] = row.model_copy(
                update={
                    "state": "unknown",
                    "file": None,
                    "detail": "Task/control ownership changed; transfer completion is unverified.",
                }
            )
            self._save()
            return
        received, total = (
            max(0, int(info.get("received_bytes", 0))),
            max(0, int(info.get("total_bytes", 0))),
        )
        self._rows[guid] = row.model_copy(update={"received": received, "total": total})
        if state == "canceled":
            self._rows[guid] = self._rows[guid].model_copy(
                update={
                    "state": "failed",
                    "detail": "Chrome canceled/failed the transfer; partial bytes are incomplete.",
                }
            )
        if state == "completed":
            task = asyncio.create_task(self._finish(guid))
            self._finishing.add(task)
            task.add_done_callback(self._finishing.discard)
        if (
            state in ("canceled", "completed")
            or (row.received == 0 and received > 0)
            or time.monotonic() - self._last_saved >= 0.5
        ):
            self._save()

    async def _finish(self, guid: str) -> None:
        row = self._rows[guid]
        try:
            names = await asyncio.to_thread(
                completed_files, self.downloads, {guid: row.name}, {guid}
            )
            if not names:
                raise OSError("Completed bytes were not found")
            file = await asyncio.to_thread(
                outcome, self.downloads / names[0], self.downloads, self.named
            )
            current = self._control_epoch() == self._owners.get(guid) and self._automation_allowed()
            self._rows[guid] = row.model_copy(
                update={
                    "state": "completed" if current else "unknown",
                    "file": file if current else None,
                    "received": file.size,
                    "detail": ""
                    if current
                    else "Ownership changed before completion was verified.",
                }
            )
        except (OSError, NotAllowed):
            self._rows[guid] = row.model_copy(
                update={
                    "state": "unknown",
                    "file": None,
                    "detail": "Completion reported; retained bytes could not be verified.",
                }
            )
        self._save()

    def _save(self) -> None:
        _write_status(self._path, self.status())
        self._last_saved = time.monotonic()


def recover_downloads(root: Path) -> None:
    """Startup fences unfinished receipts as unknown without allocating a browser."""
    paths = [root / "browser-downloads.json", *root.glob("tasks/*/browser-downloads.json")]
    for path in paths:
        if path.parent.is_symlink() or not path.exists():
            continue
        try:
            stored = retained_status(path)
            if not any(row.state == "progressing" for row in stored.downloads):
                continue
            rows = [
                row.model_copy(
                    update={
                        "state": "unknown",
                        "file": None,
                        "detail": "Service restarted before completion; inspect before retrying.",
                    }
                )
                if row.state == "progressing"
                else row
                for row in stored.downloads
            ]
            _write_status(path, Downloads(downloads=rows, omitted=stored.omitted))
        except (NotAllowed, OSError):
            continue


def _write_status(path: Path, status: Downloads) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(status.model_dump_json().encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


async def click_result(
    session: ReadySession,
    event: object,
    dispatch: Callable[[ReadySession, object], Awaitable[object]],
    transfers: Transfers,
) -> list[DownloadOutcome]:
    """Dispatch once and report newly completed task observations, without causal attribution."""
    await transfers.bind(session)
    before = {row.id for row in transfers.status().downloads if row.state == "completed"}
    result = await dispatch(session, event)
    await transfers.drain()
    actual = [
        row.file
        for row in transfers.status().downloads
        if row.id not in before and row.file is not None
    ]
    if actual or not isinstance(result, dict):
        return actual
    metadata = cast(dict[str, object], result)
    if "validation_error" in metadata:
        raise NotAllowed(str(metadata["validation_error"]))
    payload = metadata.get("download")
    path = (
        cast(dict[str, object], payload).get("path")
        if isinstance(payload, dict)
        else metadata.get("path")
        if metadata.get("pdf_generated") is True
        else None
    )
    return (
        [await asyncio.to_thread(outcome, Path(path), transfers.downloads, transfers.named)]
        if isinstance(path, str)
        else []
    )
