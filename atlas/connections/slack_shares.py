"""Files shared in a Slack message: pinned while Atlas proposes it, fetched only after Approve."""

from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from atlas.connections import file_sources
from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import JsonObject

# Slack's own app shares at most 10 files a message.
MOST_FILES = 10
MOST_BYTES = 100 * file_sources.MB


@dataclass(frozen=True)
class Shared:
    ts: str | None
    file_id: str
    link: str


async def share(
    reach: Reach, entries: Sequence[JsonObject], channel_id: str, text: str, thread_ts: str | None
) -> Shared:
    """Raises ProviderError when nothing was shared (a file changed or gone since the card was
    made among them) or Slack refused; httpx errors only when Slack didn't answer the share,
    which may have shared."""
    files = await file_sources.fetch_all(
        entries,
        reach.using,
        reach,
        most_bytes=MOST_BYTES,
        too_big=f"The files come to over {MOST_BYTES // file_sources.MB} MB, the most Atlas"
        " shares in one Slack message. Nothing was shared.",
        nothing="Nothing was shared.",
    )
    slack = reach.slack()
    uploaded: list[tuple[str, str]] = []
    for entry, file in zip(entries, files, strict=True):
        name = str(entry["name"])
        try:
            upload = await slack.upload_address(reach, name, len(file.content))
            await slack.upload(reach, upload, file.content)
        except ProviderError as error:
            raise _not_shared(name, str(error)) from error
        except httpx.HTTPError as error:
            raise _not_shared(name, "Slack didn't answer.") from error
        uploaded.append((upload.file_id, name))
    shared = await slack.share_uploads(reach, channel_id, uploaded, text, thread_ts=thread_ts)
    file_id = shared[0].file_id if shared else uploaded[0][0]
    ts = next((file.ts for file in shared if file.ts), None)
    if ts is None:
        ts = await _shared_ts(reach, slack, file_id, channel_id)
    return Shared(ts, file_id, shared[0].permalink if shared else "")


async def _shared_ts(reach: Reach, slack: Slack, file_id: str, channel_id: str) -> str | None:
    try:
        return await slack.shared_ts(reach, file_id, channel_id)
    except (ProviderError, httpx.HTTPError):
        return None


def _not_shared(name: str, why: str) -> ProviderError:
    return ProviderError("failed", f"{name}: {why} Nothing was shared.")
