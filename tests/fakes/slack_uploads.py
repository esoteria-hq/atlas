"""The pretend Slack's three-step upload, as `fake.uploads`: `files.getUploadURLExternal` hands out
a file id and an address on Slack's files host (`uploads.host`), the engine posts the file's bytes
there (answered `OK - <bytes>`), and `files.completeUploadExternal` shares the uploaded files in a
conversation with the comment as one message, in a thread with `thread_ts`.

    fake.uploads.received        # the bytes posted, by file id
    fake.uploads.completed       # each completion that shared: channel, thread, comment, files

Each step can be made to fail or drop: `fake.fail(method, error)` and `fake.drop(method)` act on
the two Web API methods (a dropped completion has shared before the connection drops);
`uploads.status` answers the bytes with another HTTP status, and `uploads.dropping` drops the
connection after they arrived. Slack shares asynchronously, so its completion's answer may not
yet say where the files went: `uploads.shares_answered = False` leaves `shares` out of it, and
`uploads.shares_listed = False` leaves them out of `files.info` too.
"""

import itertools
import json
from dataclasses import dataclass
from typing import Any

import httpx

from tests.fakes.slack_content import SlackContent, SlackFile, SlackMember

type Json = dict[str, Any]

UPLOAD_PATH = "/upload/v1/"


@dataclass(frozen=True)
class Completion:
    """A completion that shared files: where, the message's words, and each file as (id,
    title)."""

    channel_id: str
    thread_ts: str | None
    comment: str
    files: list[tuple[str, str]]


@dataclass(frozen=True)
class _Ticket:
    filename: str
    length: int


class SlackUploads:
    def __init__(self) -> None:
        self.received: dict[str, bytes] = {}
        self.completed: list[Completion] = []
        # The host upload addresses name: Slack's files host unless a test says otherwise.
        self.host = "files.slack.com"
        self.status = 200
        self.dropping = False
        self.shares_answered = True
        self.shares_listed = True
        self._tickets: dict[str, _Ticket] = {}
        self._ids = itertools.count(1)

    def upload_url(self, params: dict[str, str]) -> Json:
        """files.getUploadURLExternal: a file id and where to post its bytes."""
        filename, length = params.get("filename", ""), int(params.get("length") or 0)
        if not filename or length <= 0:
            return {"ok": False, "error": "missing_argument"}
        file_id = f"F0UP{next(self._ids)}"
        self._tickets[file_id] = _Ticket(filename, length)
        address = f"https://{self.host}{UPLOAD_PATH}{file_id}-signed"
        return {"ok": True, "upload_url": address, "file_id": file_id}

    def upload(self, request: httpx.Request, content: bytes) -> httpx.Response:
        """The bytes posted to an upload address; the address carries its own authority."""
        file_id = request.url.path.removeprefix(UPLOAD_PATH).split("-")[0]
        if file_id not in self._tickets:
            return httpx.Response(404, text="Not found")
        if self.status != 200:
            return httpx.Response(self.status, text="Slack couldn't take the file")
        self.received[file_id] = content
        if self.dropping:
            raise httpx.RemoteProtocolError(
                "Server disconnected without sending a response.", request=request
            )
        return httpx.Response(200, text=f"OK - {len(content)}")

    def complete(
        self, content: SlackContent, me: SlackMember, params: dict[str, str], ts: str
    ) -> Json:
        """files.completeUploadExternal as `me`: every file uploaded whole, shared in the
        channel as one message at `ts` with the comment as its words."""
        asked = [(str(f["id"]), str(f.get("title") or "")) for f in json.loads(params["files"])]
        for file_id, _ in asked:
            ticket = self._tickets.get(file_id)
            if ticket is None or len(self.received.get(file_id, b"")) != ticket.length:
                return {"ok": False, "error": "file_not_found"}
        files = [(file_id, title or self._tickets[file_id].filename) for file_id, title in asked]
        channel_id, comment = params.get("channel_id", ""), params.get("initial_comment", "")
        thread_ts = params.get("thread_ts") or None
        posted = content.post(
            me,
            {"channel": channel_id, "text": comment, "thread_ts": thread_ts or ""},
            ts,
            files=tuple(files),
        )
        if not posted["ok"]:
            return posted
        self.completed.append(Completion(channel_id, thread_ts, comment, files))
        shares = content.shares_of(me, channel_id, ts, thread_ts)
        answered: list[Json] = []
        for file_id, title in files:
            ticket = self._tickets.pop(file_id)
            content.add(
                SlackFile(file_id, ticket.filename, self.received[file_id], user=me.member_id)
            )
            if self.shares_listed:
                content.shares[file_id] = shares
            listed = content.file_json(file_id) or {}
            answered.append(
                {**listed, "title": title, "shares": shares if self.shares_answered else {}}
            )
        return {"ok": True, "files": answered}
