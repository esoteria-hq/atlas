"""Files shared in a Slack message: each one a `slack.send` card names, in the file shape, pinned
by file sources (`file_sources.pin`: its name, its size when the source says, and its digest
where the source has a fixed one) while Atlas proposes the message, then fetched through file
sources only after Approve (checked against that digest), uploaded to the message's workspace and
shared there with the words as one message. Atlas holds every file's bytes at once while it
shares them, so a message shares at most 100 MB in all (Slack itself takes up to 1 GB a file),
and at most 10 files, as Slack's own app does."""

from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from atlas.connections import file_sources
from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store.approvals import JsonObject

# How many files one message shares, as Slack's own app allows.
MOST_FILES = 10
MOST_BYTES = 100 * file_sources.MB


@dataclass(frozen=True)
class Shared:
    """Files shared with the words as one message: the message's ts when Slack said which it
    is, and the first file's id and link."""

    ts: str | None
    file_id: str
    link: str


async def share(
    reach: Reach, entries: Sequence[JsonObject], channel_id: str, text: str, thread_ts: str | None
) -> Shared:
    """Fetch every file through file sources as the card pinned it, upload each to the message's
    workspace and share them there with `text` (Slack's markup) as one message, a reply at
    `thread_ts` when given. Raises ProviderError: any failure before Slack is asked to share (a
    file changed or gone since the card was made among them) says nothing was shared, and Slack
    refusing to share says why; httpx errors only when Slack didn't answer that last step, which
    may have shared."""
    # As the card pinned each, one with no connection id through the card's own workspace.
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
    """The message the file went in, as Slack says it a moment later; None when it doesn't."""
    try:
        return await slack.shared_ts(reach, file_id, channel_id)
    except (ProviderError, httpx.HTTPError):
        # It was shared: the card links to the file instead.
        return None


def _not_shared(name: str, why: str) -> ProviderError:
    return ProviderError("failed", f"{name}: {why} Nothing was shared.")
