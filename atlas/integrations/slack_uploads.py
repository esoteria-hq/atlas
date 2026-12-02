"""Files shared in a Slack message as the rep, in Slack's three steps: `files.getUploadURLExternal`
for each file (its id and an address to post its bytes to), the bytes posted to that address, only
when it is https on Slack's files host (`files.slack.com`), and one `files.completeUploadExternal`
sharing them all in the conversation with the words as the message (in a thread with `thread_ts`),
so words and files arrive as one message. Until that last step nobody sees anything: Slack discards
a file uploaded but never completed. Only an approved card shares."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list, json_object
from atlas.integrations.slack import call
from atlas.integrations.slack_files import FILES_HOST


@dataclass(frozen=True)
class Upload:
    """Where one file's bytes go, and the id Slack gave it."""

    file_id: str
    address: str


@dataclass(frozen=True)
class SharedFile:
    file_id: str
    # Where the rep opens the file in Slack.
    permalink: str
    # The message it was shared in, in the conversation asked for; None when Slack's answer
    # doesn't say (it shares a moment later).
    ts: str | None


async def upload_address(http: httpx.AsyncClient, token: str, filename: str, length: int) -> Upload:
    """Where to post a file of `length` bytes called `filename`. Raises ProviderError."""
    answer = await call(
        http, token, "files.getUploadURLExternal", filename=filename, length=str(length)
    )
    return Upload(str(answer.get("file_id") or ""), str(answer.get("upload_url") or ""))


async def upload(http: httpx.AsyncClient, upload: Upload, content: bytes) -> None:
    """Post the file's bytes to the address Slack gave, which carries its own authority, so the
    rep's token never goes with them. Raises ProviderError when the address isn't https on
    Slack's files host (nothing is sent) or Slack doesn't take the bytes; httpx errors when it
    doesn't answer."""
    address = urlsplit(upload.address)
    host = (address.hostname or "").lower()
    if address.scheme != "https" or address.port or host != FILES_HOST:
        raise ProviderError("failed", "Slack gave Atlas an upload address it doesn't trust.")
    response = await http.post(
        upload.address,
        content=content,
        headers={"Content-Type": "application/octet-stream"},
        follow_redirects=False,
    )
    if response.status_code != 200:
        raise ProviderError("failed", f"Slack didn't take the file ({response.status_code}).")


async def complete(
    http: httpx.AsyncClient,
    token: str,
    channel_id: str,
    files: Sequence[tuple[str, str]],
    text: str,
    *,
    thread_ts: str | None,
) -> list[SharedFile]:
    """Share the uploaded `files` (id, title) in the conversation as one message whose words are
    `text` (Slack's markup), a reply in the thread at `thread_ts` when given. Raises
    ProviderError when Slack refuses, httpx errors when it doesn't answer (it may have
    shared)."""
    threaded = {"thread_ts": thread_ts} if thread_ts else {}
    answer = await call(
        http,
        token,
        "files.completeUploadExternal",
        files=json.dumps([{"id": file_id, "title": title} for file_id, title in files]),
        channel_id=channel_id,
        initial_comment=text,
        **threaded,
    )
    return [_shared(json_object(file), channel_id) for file in json_list(answer.get("files"))]


async def shared_ts(
    http: httpx.AsyncClient, token: str, file_id: str, channel_id: str
) -> str | None:
    """The ts of the message the file was shared in, in the conversation, as `files.info` says
    it now; None when it doesn't say. Raises ProviderError."""
    answer = await call(http, token, "files.info", file=file_id)
    return _shared(json_object(answer.get("file")), channel_id).ts


def _shared(file: dict[str, Any], channel_id: str) -> SharedFile:
    """The file, and the first message in `channel_id` its `shares` name (public or private)."""
    shares = json_object(file.get("shares"))
    found = [
        json_object(share)
        for kind in ("public", "private")
        for share in json_list(json_object(shares.get(kind)).get(channel_id))
    ]
    ts = next((str(share["ts"]) for share in found if share.get("ts")), None)
    return SharedFile(str(file.get("id") or ""), str(file.get("permalink") or ""), ts)
