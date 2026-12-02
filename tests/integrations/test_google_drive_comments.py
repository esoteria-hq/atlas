"""A Drive file's comments as Atlas lists them (`google_drive.comments`), against the fake Google's
Drive, which answers as Drive's `comments.list` does: `fields` required, `startModifiedTime`
counting a reply as a change to its comment, deleted comments left out."""

import httpx
import pytest

from atlas.integrations import google_drive
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_comments import DriveComment, DriveReply
from tests.fakes.google_data import GOOGLE_DOC, DriveFile

ME = "pat@acme.com"
ASK = "Can you approve the pricing section by Thursday so legal can sign off?"


def proposal() -> DriveFile:
    return DriveFile(
        "proposal",
        "Northwind pilot proposal",
        GOOGLE_DOC,
        text="$18,000 for the 90-day pilot",
        comments=[
            DriveComment(
                "c1",
                "Dana Reyes",
                ASK,
                "2026-11-19T09:00:00.000Z",
                quoted="$18,000 for the 90-day pilot",
                mentions=[ME],
                replies=[
                    DriveReply("Sam Lee", "Looks fine to me.", "2026-11-19T11:00:00.000Z"),
                    DriveReply("Sam Lee", "", "2026-11-19T11:05:00.000Z", deleted=True),
                ],
            ),
            DriveComment(
                "c2",
                "Sam Lee",
                "Typo in Scope.",
                "2026-11-19T10:00:00.000Z",
                assignee="dana@northwind.io",
                resolved=True,
                replies=[DriveReply("Dana Reyes", "Fixed.", "2026-11-19T10:10:00.000Z", "resolve")],
            ),
            DriveComment("c3", "Sam Lee", "", "2026-11-19T10:20:00.000Z", deleted=True),
        ],
    )


@pytest.mark.anyio
async def test_a_files_comments_list_with_their_replies_and_deleted_ones_left_out() -> None:
    google = FakeGoogle()
    token = google.signed_in(ME).access_token
    google.drive(ME).add(proposal())
    async with httpx.AsyncClient(transport=google) as http:
        found = await google_drive.comments(http, token, "proposal", since=None)

    assert found == [
        google_drive.Comment(
            author="Dana Reyes",
            content=ASK,
            quoted="$18,000 for the 90-day pilot",
            created="2026-11-19T09:00:00.000Z",
            modified="2026-11-19T11:05:00.000Z",
            resolved=False,
            mentions=(ME,),
            assignee="",
            replies=(
                google_drive.Reply(
                    author="Sam Lee",
                    content="Looks fine to me.",
                    created="2026-11-19T11:00:00.000Z",
                    modified="2026-11-19T11:00:00.000Z",
                    action="",
                    mentions=(),
                ),
            ),
        ),
        google_drive.Comment(
            author="Sam Lee",
            content="Typo in Scope.",
            quoted="",
            created="2026-11-19T10:00:00.000Z",
            modified="2026-11-19T10:10:00.000Z",
            resolved=True,
            mentions=(),
            assignee="dana@northwind.io",
            replies=(
                google_drive.Reply(
                    author="Dana Reyes",
                    content="Fixed.",
                    created="2026-11-19T10:10:00.000Z",
                    modified="2026-11-19T10:10:00.000Z",
                    action="resolve",
                    mentions=(),
                ),
            ),
        ),
    ]


@pytest.mark.anyio
async def test_comments_since_a_time_are_those_written_or_replied_to_at_or_after_it() -> None:
    google = FakeGoogle()
    token = google.signed_in(ME).access_token
    google.drive(ME).add(proposal())
    async with httpx.AsyncClient(transport=google) as http:
        found = await google_drive.comments(
            http, token, "proposal", since="2026-11-19T10:10:00.000Z"
        )
        refused = await http.get(
            "https://www.googleapis.com/drive/v3/files/proposal/comments",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert [comment.content for comment in found] == [ASK, "Typo in Scope."]
    assert refused.status_code == 400, "Drive requires `fields` of every comments method"


@pytest.mark.anyio
async def test_a_files_comments_list_past_drives_first_page_of_a_hundred() -> None:
    google = FakeGoogle()
    token = google.signed_in(ME).access_token
    many = DriveFile(
        "proposal",
        "Northwind pilot proposal",
        GOOGLE_DOC,
        comments=[
            DriveComment(
                f"c{at}",
                "Sam Lee",
                f"Note {at}.",
                f"2026-11-19T{at // 60:02d}:{at % 60:02d}:00.000Z",
            )
            for at in range(250)
        ],
    )
    google.drive(ME).add(many)
    async with httpx.AsyncClient(transport=google) as http:
        found = await google_drive.comments(http, token, "proposal", since=None)

    assert [comment.content for comment in found] == [f"Note {at}." for at in range(250)]


@pytest.mark.anyio
async def test_a_files_comments_list_stops_at_ten_pages_of_a_hundred() -> None:
    google = FakeGoogle()
    token = google.signed_in(ME).access_token
    many = DriveFile(
        "proposal",
        "Northwind pilot proposal",
        GOOGLE_DOC,
        comments=[
            DriveComment(f"c{at}", "Sam Lee", f"Note {at}.", "2026-11-19T09:00:00.000Z")
            for at in range(1050)
        ],
    )
    google.drive(ME).add(many)
    async with httpx.AsyncClient(transport=google) as http:
        found = await google_drive.comments(http, token, "proposal", since=None)

    assert len(found) == 1000
    assert len([call for call in google.calls("www.googleapis.com")]) == 10
