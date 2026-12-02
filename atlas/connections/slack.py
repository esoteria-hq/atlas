"""Slack's clients: Slack's own kind of work ("slack": search, people, channels, conversations,
files, posting and sharing files as the rep in their workspace, changing or removing a message,
reacting and setting their status), and none of the kinds email, calendars, files and people go
through."""

from datetime import datetime

from atlas.connections.clients import Clients, Line
from atlas.integrations import slack_files, slack_post, slack_uploads, slack_web
from atlas.integrations.slack_files import SlackFile
from atlas.integrations.slack_uploads import SharedFile, Upload
from atlas.integrations.slack_web import (
    MessagePage,
    SearchPage,
    SlackChannel,
    SlackMessage,
    SlackPerson,
)


class _Slack:
    async def search(self, line: Line, query: str, *, count: int) -> SearchPage:
        http = line.http
        return await line.call(lambda token: slack_web.search(http, token, query, count=count))

    async def person(self, line: Line, member_id: str) -> SlackPerson:
        http = line.http
        return await line.call(lambda token: slack_web.person(http, token, member_id))

    async def person_by_email(self, line: Line, email: str) -> SlackPerson:
        http = line.http
        return await line.call(lambda token: slack_web.person_by_email(http, token, email))

    async def people(self, line: Line, *, cursor: str) -> tuple[list[SlackPerson], str]:
        http = line.http
        return await line.call(lambda token: slack_web.people(http, token, cursor=cursor))

    async def channels(
        self, line: Line, *, cursor: str, archived: bool = False
    ) -> tuple[list[SlackChannel], str]:
        http = line.http
        return await line.call(
            lambda token: slack_web.channels(http, token, cursor=cursor, archived=archived)
        )

    async def channel(self, line: Line, channel_id: str) -> SlackChannel:
        http = line.http
        return await line.call(lambda token: slack_web.channel(http, token, channel_id))

    async def direct_messages(
        self, line: Line, *, cursor: str, group: bool
    ) -> tuple[list[SlackChannel], str]:
        http = line.http
        return await line.call(
            lambda token: slack_web.direct_messages(http, token, cursor=cursor, group=group)
        )

    async def members(self, line: Line, channel_id: str) -> list[str]:
        http = line.http
        return await line.call(lambda token: slack_web.members(http, token, channel_id))

    async def history(
        self,
        line: Line,
        channel_id: str,
        *,
        cursor: str,
        after: datetime | None,
        before: datetime | None,
    ) -> MessagePage:
        http = line.http
        return await line.call(
            lambda token: slack_web.history(
                http, token, channel_id, cursor=cursor, after=after, before=before
            )
        )

    async def replies(
        self,
        line: Line,
        channel_id: str,
        thread_ts: str,
        *,
        cursor: str,
        after: datetime | None,
        before: datetime | None,
    ) -> MessagePage:
        http = line.http
        return await line.call(
            lambda token: slack_web.replies(
                http, token, channel_id, thread_ts, cursor=cursor, after=after, before=before
            )
        )

    async def thread_start(
        self, line: Line, channel_id: str, thread_ts: str
    ) -> SlackMessage | None:
        http = line.http
        return await line.call(
            lambda token: slack_web.thread_start(http, token, channel_id, thread_ts)
        )

    async def open_conversation(self, line: Line, member_ids: list[str]) -> str:
        http = line.http
        return await line.call(lambda token: slack_post.open_conversation(http, token, member_ids))

    async def post(self, line: Line, channel_id: str, text: str, *, thread_ts: str | None) -> str:
        http = line.http
        return await line.call(
            lambda token: slack_post.post(http, token, channel_id, text, thread_ts=thread_ts)
        )

    async def posted_link(self, line: Line, channel_id: str, ts: str) -> str:
        http = line.http
        return await line.call(lambda token: slack_post.posted_link(http, token, channel_id, ts))

    async def update(self, line: Line, channel_id: str, ts: str, text: str) -> None:
        http = line.http
        await line.call(lambda token: slack_post.update(http, token, channel_id, ts, text))

    async def delete(self, line: Line, channel_id: str, ts: str) -> None:
        http = line.http
        await line.call(lambda token: slack_post.delete(http, token, channel_id, ts))

    async def react(
        self, line: Line, channel_id: str, ts: str, emoji: str, *, remove: bool
    ) -> None:
        http = line.http
        await line.call(
            lambda token: slack_post.react(http, token, channel_id, ts, emoji, remove=remove)
        )

    async def set_status(self, line: Line, text: str, emoji: str, *, expiration: int) -> None:
        http = line.http
        await line.call(
            lambda token: slack_post.set_status(http, token, text, emoji, expiration=expiration)
        )

    async def file(self, line: Line, file_id: str) -> SlackFile:
        http = line.http
        return await line.call(lambda token: slack_files.file_info(http, token, file_id))

    async def file_content(self, line: Line, file: SlackFile) -> bytes:
        http = line.http
        return await line.call(lambda token: slack_files.download(http, token, file))

    async def upload_address(self, line: Line, filename: str, length: int) -> Upload:
        http = line.http
        return await line.call(
            lambda token: slack_uploads.upload_address(http, token, filename, length)
        )

    async def upload(self, line: Line, upload: Upload, content: bytes) -> None:
        await slack_uploads.upload(line.http, upload, content)

    async def share_uploads(
        self,
        line: Line,
        channel_id: str,
        files: list[tuple[str, str]],
        text: str,
        *,
        thread_ts: str | None,
    ) -> list[SharedFile]:
        http = line.http
        return await line.call(
            lambda token: slack_uploads.complete(
                http, token, channel_id, files, text, thread_ts=thread_ts
            )
        )

    async def shared_ts(self, line: Line, file_id: str, channel_id: str) -> str | None:
        http = line.http
        return await line.call(
            lambda token: slack_uploads.shared_ts(http, token, file_id, channel_id)
        )


CLIENTS = Clients(products={"slack": "Slack"}, slack=_Slack())
