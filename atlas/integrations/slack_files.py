"""Files posted in Slack, as the user: what `files.info` says of one, and its bytes, downloaded with
the user's token from Slack's own files host only (`https://files.slack.com/`), whatever address
an answer names; a file id or link a Slack result gave, read."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.json_shapes import json_object
from atlas.integrations.slack import call

FILES_HOST = "files.slack.com"
# A file's id (F…). Drive's ids hold lowercase letters and OneDrive's a slash, so neither is ever
# mistaken for one.
_FILE_ID = re.compile(r"F[A-Z0-9]{2,}")
# The workspace and file in Slack's private address for a file: /files-pri/T…-F…/name.
_PRIVATE = re.compile(r"T[A-Z0-9]{2,}-(F[A-Z0-9]{2,})")


@dataclass(frozen=True)
class SlackFile:
    file_id: str
    name: str
    mime_type: str
    size: int
    # Where Atlas downloads it from; empty when Slack gives nowhere.
    download_url: str
    # Where the user opens it in Slack.
    link: str
    # Slack holds only a link to a file kept elsewhere (Google Drive, Dropbox, …).
    external: bool


@dataclass(frozen=True)
class FileLink:
    """The file a Slack link points at, and the workspace's address (acme.slack.com) when the
    link names one."""

    file_id: str
    address: str


def slack_file(text: str) -> FileLink | None:
    """The Slack file `text` names: a file id (F…), its page in a workspace
    (`https://acme.slack.com/files/U…/F…/name`) or its address on Slack's files host; None for
    anything else."""
    text = text.strip()
    if _FILE_ID.fullmatch(text):
        return FileLink(text, "")
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(".slack.com"):
        return None
    for segment in parts.path.split("/"):
        private = _PRIVATE.fullmatch(segment)
        if private or _FILE_ID.fullmatch(segment):
            file_id = private.group(1) if private else segment
            return FileLink(file_id, "" if host == FILES_HOST else host)
    return None


async def file_info(http: httpx.AsyncClient, token: str, file_id: str) -> SlackFile:
    """What Slack says of the file. Raises ProviderError (`not_found` for a file that isn't in
    the workspace, or the user can't see)."""
    answer = await call(http, token, "files.info", file=file_id)
    found = json_object(answer.get("file"))
    size = found.get("size")
    return SlackFile(
        file_id=str(found.get("id") or file_id),
        name=str(found.get("name") or found.get("title") or file_id),
        mime_type=str(found.get("mimetype") or "application/octet-stream"),
        size=size if isinstance(size, int) else 0,
        download_url=str(found.get("url_private_download") or found.get("url_private") or ""),
        link=str(found.get("permalink") or ""),
        external=bool(found.get("is_external")),
    )


async def download(http: httpx.AsyncClient, token: str, file: SlackFile) -> bytes:
    """The file's bytes, from Slack's files host with the user's token. Raises ProviderError:
    `not_allowed` when Slack names another host (the request is never made), `rate_limited`,
    `not_found`, and `failed` when Slack sends anything but the file (a sign-in page for a token
    it won't take, which it answers by redirecting or with a web page)."""
    address = urlsplit(file.download_url)
    if address.scheme != "https" or address.hostname != FILES_HOST:
        raise ProviderError(
            "not_allowed",
            f"Slack gave an address outside {FILES_HOST} for {file.name}, so Atlas didn't"
            " download it.",
        )
    # Never followed: a redirect could take the user's token off Slack's files host.
    response = await http.get(
        file.download_url,
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=False,
    )
    if response.status_code == 429:
        raise ProviderError(
            "rate_limited",
            "Slack says Atlas is asking too often.",
            retry_after=retry_after(response),
        )
    if response.status_code == 404:
        raise ProviderError("not_found", f"Slack has no file {file.name} to download.")
    page = response.headers.get("content-type", "").startswith("text/html")
    if response.status_code != 200 or (page and file.mime_type != "text/html"):
        raise ProviderError("failed", f"Slack didn't hand over {file.name}.")
    return response.content
