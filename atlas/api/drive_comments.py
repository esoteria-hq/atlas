"""The comments on a Google Doc, Sheet or Slides file, read with each change Atlas observes to it:
the comments and replies written or changed since Atlas last read them (`new_comments`), or the
file's open comments the first time, and the time of the newest comment on it (`comments_read_to`,
Drive's clock), which joins the file's fingerprint so a comment that changes nothing else is still
a change. The Decision model reads them as lines of who said what on which words, and whom they
mention or assign. Reading them writes nothing; a list Drive refuses leaves the change as it was,
and one Drive failed on has the change read again
(docs/adr/2026-11-19-atlas-reads-a-documents-comments-with-its-changes.md)."""

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, TypedDict, cast

import httpx

from atlas.connections.reach import Reach
from atlas.integrations import google_drive
from atlas.integrations.errors import ProviderError
from atlas.store import observations, own_addresses

logger = logging.getLogger(__name__)

# The files people comment on in Google's editors.
_COMMENTED = (google_drive.GOOGLE_DOC, google_drive.GOOGLE_SHEET, google_drive.GOOGLE_SLIDES)
# The most comments and replies kept, newest first; the most characters of one's words, and of the
# document's words it is on or the comment a reply answers.
_MOST_REMARKS = 10
_MOST_CHARS = 500
_MOST_QUOTED = 100
_NEVER = datetime.min.replace(tzinfo=UTC)

type RemarkKind = Literal["comment", "change", "reply", "resolve", "reopen"]


class Remark(TypedDict):
    """A comment or a reply, as the Decision model reads it. `kind`: a comment written, a comment
    whose own words or state changed with no new reply ("change"), or a reply, one that resolved
    or reopened its comment included. `quoted`: the document's words its comment is on;
    `comment_by` and `comment_said`: for a reply, its comment's author and words. `mentions` and
    `assignee`: the addresses it @-mentions and the one it is assigned to, the user's as "you".
    `resolved`: whether its comment is resolved now."""

    kind: RemarkKind
    author: str
    said: str
    quoted: str
    comment_by: str
    comment_said: str
    mentions: list[str]
    assignee: str
    resolved: bool


class NewComments(TypedDict):
    """Kept on a Drive observation as `new_comments`: the comments and replies since Atlas last
    read the file's comments, oldest first, or its open ones the first time it reads them
    (`first_read`), and how many more there were than those kept."""

    first_read: bool
    remarks: list[Remark]
    more: int


@dataclass(frozen=True)
class Read:
    """What one read of a file's comments found. `read_to`: the time of the newest comment on the
    file Atlas knows of ("" when it has none; None when it can't say, as it never had Drive's
    list). `new`: what is new since the last read, None when nothing is."""

    read_to: str | None
    new: NewComments | None


UNREAD = Read(None, None)


async def read(reach: Reach, file_id: str, current: dict[str, object]) -> Read:
    """The comments new on the file `current` (`google_current.snapshot`) holds since the newest
    kept observation of it read them, or its open ones when none did. A file people don't comment
    on in Google's editors reads as UNREAD; a list Drive refuses is logged, and reads as the last
    read did, with nothing new. Raises ProviderError when Drive failed or didn't answer, so the
    change is read again rather than kept without its comments."""
    if _mime_type(current) not in _COMMENTED:
        return UNREAD
    then = observations.last_kept(
        reach.using.database, "google.drive", reach.connection.id, file_id
    )
    known = then.context.get("comments_read_to") if then else None
    since = known if isinstance(known, str) else None
    found = await _listed(reach, file_id, since)
    if found is None:
        return Read(since, None)
    newest = max([since or "", *(comment.modified for comment in found)], key=_at)
    return Read(newest, _new(reach, found, since))


async def open_now(reach: Reach, file_id: str, current: dict[str, object]) -> NewComments | None:
    """The open comments on the file `current` holds, as they are now, for a fresh read of it; None
    when it has none, people don't comment on it in Google's editors or Drive won't list them."""
    if _mime_type(current) not in _COMMENTED:
        return None
    try:
        found = await _listed(reach, file_id, None)
    except ProviderError as error:
        logger.warning("Drive didn't list the comments on %s: %s", file_id, error)
        return None
    return None if found is None else _new(reach, found, None)


def lines(context: dict[str, object]) -> list[str]:
    """Each new comment and reply on an observation's file as the Decision model reads it, then
    how many more there were; none when it brought none."""
    found = context.get("new_comments")
    if not isinstance(found, dict):
        return []
    new = cast(NewComments, found)
    said = [_line(remark) for remark in new["remarks"]]
    if new["more"]:
        said.append(f"And {new['more']} more comments and replies, not shown.")
    return said


def headed(context: dict[str, object]) -> str | None:
    """An observation's new comments under a line naming its file and saying what they are, for a
    change read without what changed in its text; None when it brought none."""
    said = lines(context)
    if not said:
        return None
    first = cast(NewComments, context["new_comments"])["first_read"]
    quoted = json.dumps(_file(context).get("name", ""), ensure_ascii=False)
    head = (
        f"Open comments on the document {quoted}:"
        if first
        else f"Comments on the document {quoted} since Atlas last read them:"
    )
    return "\n".join([head, *said])


async def _listed(
    reach: Reach, file_id: str, since: str | None
) -> list[google_drive.Comment] | None:
    """The file's comments changed since `since` ("" or None: all); None when Drive refuses to
    list them, which is logged. Raises ProviderError when Drive failed or didn't answer, which may
    pass: the change is then read again (ESO-286), where a refusal would only repeat."""
    try:
        return await reach.call(
            lambda token: google_drive.comments(reach.http, token, file_id, since=since or None)
        )
    except httpx.HTTPError as error:
        raise ProviderError("failed", f"Drive didn't answer for the comments: {error}") from error
    except ProviderError as error:
        if not _refused(error):
            raise
        logger.warning("Drive wouldn't list the comments on %s: %s", file_id, error)
        return None


def _refused(error: ProviderError) -> bool:
    """Whether Drive refused the file's comments, as it will on every try (a 4xx), rather than
    failing on its own side, being busy past Atlas's wait, or the sign-in needing attention."""
    if error.kind in ("not_allowed", "not_found"):
        return True
    return error.kind == "failed" and error.status is not None and error.status < 500


def _new(reach: Reach, found: list[google_drive.Comment], since: str | None) -> NewComments | None:
    """The comments and replies in `found` new since `since` ("": all of them), or the open ones
    for None, the newest kept."""
    after = None if since is None else _at(since)
    shown = (
        [comment for comment in found if not comment.resolved]
        if after is None
        else [comment for comment in found if _at(comment.modified) > after]
    )
    you = own_addresses.of_the_user(reach.using.database)
    remarks = sorted(
        (each for comment in shown for each in _remarks(comment, after, you)),
        key=lambda timed: _at(timed[0]),
    )
    if not remarks:
        return None
    return NewComments(
        first_read=since is None,
        remarks=[remark for _, remark in remarks[-_MOST_REMARKS:]],
        more=max(0, len(remarks) - _MOST_REMARKS),
    )


def _remarks(
    comment: google_drive.Comment, after: datetime | None, you: frozenset[str]
) -> list[tuple[str, Remark]]:
    """The comment and its replies new after `after` (all for None), each with when it was
    written; the comment as changed when nothing of it is new but it changed."""

    def remark(kind: RemarkKind, author: str, said: str, mentions: tuple[str, ...]) -> Remark:
        answers = kind not in ("comment", "change")
        return Remark(
            kind=kind,
            author=author,
            said=_capped(said, _MOST_CHARS),
            quoted=_capped(comment.quoted, _MOST_QUOTED),
            comment_by=comment.author if answers else "",
            comment_said=_capped(comment.content, _MOST_QUOTED) if answers else "",
            mentions=[_named(address, you) for address in mentions],
            assignee=_named(comment.assignee, you) if comment.assignee and not answers else "",
            resolved=comment.resolved,
        )

    timed: list[tuple[str, Remark]] = []
    if after is None or _at(comment.created) > after:
        timed.append(
            (comment.created, remark("comment", comment.author, comment.content, comment.mentions))
        )
    timed += [
        (
            reply.modified,
            remark(
                cast(RemarkKind, reply.action or "reply"),
                reply.author,
                reply.content,
                reply.mentions,
            ),
        )
        for reply in comment.replies
        if after is None or _at(reply.modified) > after
        if reply.action in ("", "resolve", "reopen")
    ]
    if not timed:
        timed.append(
            (comment.modified, remark("change", comment.author, comment.content, comment.mentions))
        )
    return timed


def _line(remark: Remark) -> str:
    def quoted(words: str) -> str:
        return json.dumps(words, ensure_ascii=False)

    on = f" on {quoted(remark['quoted'])}" if remark["quoted"] else ""
    theirs = f"{remark['comment_by']}'s comment {quoted(remark['comment_said'])}"
    head = {
        "comment": f"{remark['author']} commented{on}",
        "change": f"{remark['author']}'s comment{on} changed",
        "reply": f"{remark['author']} replied to {theirs}",
        "resolve": f"{remark['author']} resolved {theirs}",
        "reopen": f"{remark['author']} reopened {theirs}",
    }[remark["kind"]]
    notes = [
        *([f"mentions {', '.join(remark['mentions'])}"] if remark["mentions"] else []),
        *([f"assigned to {remark['assignee']}"] if remark["assignee"] else []),
        *(["resolved"] if remark["resolved"] and remark["kind"] in ("comment", "change") else []),
    ]
    said = f": {quoted(remark['said'])}" if remark["said"] else ""
    return head + said + (f" ({'; '.join(notes)})" if notes else "")


def _named(address: str, you: frozenset[str]) -> str:
    return "you" if address.strip().lower() in you else address


def _capped(words: str, most: int) -> str:
    said = " ".join(words.split())
    return said if len(said) <= most else said[: most - 1] + "…"


def _at(time: str) -> datetime:
    """Drive's RFC 3339 time; the earliest of all for "" or one it can't read."""
    try:
        moment = datetime.fromisoformat(time)
    except ValueError:
        return _NEVER
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _mime_type(current: dict[str, object]) -> object:
    return _file(current).get("mime_type")


def _file(context: dict[str, object]) -> dict[str, object]:
    """The file's details a read of it kept (`google_current.snapshot`); none when it kept none."""
    resource = context.get("current_resource")
    file = cast(dict[str, object], resource).get("file") if isinstance(resource, dict) else None
    return cast(dict[str, object], file) if isinstance(file, dict) else {}
