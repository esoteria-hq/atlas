"""The comments on a fake Drive file, and Drive's list of them as `comments.list` answers it: it
refuses a request without `fields`, which Drive requires of every comments method; it lists only
comments modified at or after `startModifiedTime`, a reply counting as a change to its comment;
it leaves deleted comments out unless `includeDeleted`; and it gives a page of at most `pageSize`
(20 unless asked, 100 at most), with a `nextPageToken` for the page after it, absent on the last.
Drive doesn't say in which order it lists them; the fake lists them oldest first, so a new comment
on a file with many is on the last page
(https://developers.google.com/workspace/drive/api/guides/manage-comments,
https://developers.google.com/workspace/drive/api/reference/rest/v3/comments/list)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

type Json = dict[str, Any]


@dataclass
class DriveReply:
    """A reply to a comment; `action` is "resolve" or "reopen" when it resolved or reopened it."""

    author: str
    content: str
    created: str
    action: str = ""
    mentions: list[str] = field(default_factory=list[str])
    deleted: bool = False


@dataclass
class DriveComment:
    """A comment on a file by `author` (Drive gives only their name), on the file's words `quoted`
    ("" for one on the whole file), @-mentioning `mentions` and assigned to `assignee`."""

    comment_id: str
    author: str
    content: str
    created: str
    quoted: str = ""
    mentions: list[str] = field(default_factory=list[str])
    assignee: str = ""
    resolved: bool = False
    deleted: bool = False
    # When its own words last changed; its creation when they never did.
    edited: str = ""
    replies: list[DriveReply] = field(default_factory=list[DriveReply])

    @property
    def modified(self) -> str:
        """Drive's modifiedTime: the last time the comment or any of its replies changed."""
        times = [self.edited or self.created, *(reply.created for reply in self.replies)]
        return max(times, key=_moment)


def comments_answer(
    comments: list[DriveComment], request: httpx.Request, *, failing: list[int]
) -> httpx.Response:
    """Drive's answer to a list of `comments`; the first of `failing`, taken off it, when it holds
    one."""
    if failing:
        status = failing.pop(0)
        body = {
            "error": {
                "code": status,
                "message": "Backend Error",
                "errors": [{"reason": "backendError"}],
            }
        }
        return httpx.Response(status, json=body)
    params = request.url.params
    if not params.get("fields"):
        body = {
            "error": {
                "code": 400,
                "message": "The 'fields' parameter is required for this method.",
                "errors": [{"reason": "required"}],
            }
        }
        return httpx.Response(400, json=body)
    since = params.get("startModifiedTime")
    listed = [
        comment
        for comment in comments
        if (not comment.deleted or params.get("includeDeleted") == "true")
        and (since is None or _moment(comment.modified) >= _moment(since))
    ]
    size = min(int(params.get("pageSize") or 20), 100)
    start = int(params.get("pageToken") or 0)
    page: Json = {"comments": [comment_json(c) for c in listed[start : start + size]]}
    if start + size < len(listed):
        page["nextPageToken"] = str(start + size)
    return httpx.Response(200, json=page)


def comment_json(comment: DriveComment) -> Json:
    return {
        "kind": "drive#comment",
        "id": comment.comment_id,
        "author": {"kind": "drive#user", "displayName": comment.author, "me": False},
        "content": "" if comment.deleted else comment.content,
        "htmlContent": "" if comment.deleted else comment.content,
        **(
            {"quotedFileContent": {"mimeType": "text/html", "value": comment.quoted}}
            if comment.quoted
            else {}
        ),
        "createdTime": comment.created,
        "modifiedTime": comment.modified,
        "resolved": comment.resolved,
        "deleted": comment.deleted,
        "mentionedEmailAddresses": comment.mentions,
        **({"assigneeEmailAddress": comment.assignee} if comment.assignee else {}),
        "replies": [
            {
                "kind": "drive#reply",
                "id": f"{comment.comment_id}-r{at}",
                "author": {"kind": "drive#user", "displayName": reply.author, "me": False},
                "content": "" if reply.deleted else reply.content,
                "createdTime": reply.created,
                "modifiedTime": reply.created,
                "deleted": reply.deleted,
                "mentionedEmailAddresses": reply.mentions,
                **({"action": reply.action} if reply.action else {}),
            }
            for at, reply in enumerate(comment.replies, 1)
        ],
    }


def _moment(time: str) -> datetime:
    return datetime.fromisoformat(time)
