"""Documented public youtube HTTP fixtures without engine internals."""

import httpx


def answer(request: httpx.Request, requests: list[httpx.Request], key: str) -> httpx.Response:
    requests.append(request)
    assert request.method == "GET"
    assert request.url.host == "www.googleapis.com"
    if request.url.params["key"] == "invalid-project-key":
        return httpx.Response(
            403,
            json={
                "error": {
                    "message": "invalid-project-key",
                    "errors": [{"reason": "keyInvalid"}],
                }
            },
        )
    assert request.url.params["key"] == key
    if (
        request.url.path == "/youtube/v3/commentThreads"
        and request.url.params["videoId"] == "Disabled123"
    ):
        return httpx.Response(
            403, json={"error": {"message": key, "errors": [{"reason": "commentsDisabled"}]}}
        )
    if (
        request.url.path == "/youtube/v3/commentThreads"
        and request.url.params["videoId"] == "QuotaFail12"
    ):
        return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
    if request.url.path == "/youtube/v3/commentThreads":
        return _read_v3_commentThreads(request)
    if request.url.path == "/youtube/v3/comments":
        return _read_v3_comments(request)
    if request.url.path == "/youtube/v3/playlistItems":
        return _read_v3_playlistItems(request)
    if request.url.path == "/youtube/v3/channels":
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "UC" + "a" * 22,
                        "snippet": {"title": "Acme", "publishedAt": "2020-01-01T00:00:00Z"},
                        "contentDetails": {"relatedPlaylists": {"uploads": "UU" + "a" * 22}},
                        "statistics": {"subscriberCount": "100"},
                    }
                ]
            },
        )
    if request.url.path == "/youtube/v3/videos":
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "Abcdef12345",
                        "snippet": {"title": "Launch", "publishedAt": "2026-10-01T12:00:00Z"},
                        "contentDetails": {"duration": "PT5M"},
                        "statistics": {"viewCount": "200"},
                    }
                ]
            },
        )
    assert request.url.path == "/youtube/v3/search"
    return httpx.Response(
        200,
        json={
            "items": [
                {
                    "id": {"kind": "youtube#video", "videoId": "Abcdef12345"},
                    "snippet": {
                        "title": "Acme launch",
                        "publishedAt": "2026-10-01T12:00:00Z",
                        "channelId": "UC" + "a" * 22,
                    },
                }
            ],
            "nextPageToken": "next-page",
        },
    )


def _read_v3_commentThreads(request: httpx.Request) -> httpx.Response:
    assert request.url.params["videoId"] == "Abcdef12345"
    return httpx.Response(
        200,
        json={
            "items": [
                {
                    "id": "thread-1",
                    "snippet": {
                        "videoId": "Abcdef12345",
                        "totalReplyCount": 2,
                        "topLevelComment": {
                            "id": "UgComment1",
                            "snippet": {
                                "videoId": "Abcdef12345",
                                "textDisplay": "Great launch",
                                "authorDisplayName": "Public commenter",
                                "publishedAt": "2026-10-02T12:00:00Z",
                                "updatedAt": "2026-10-02T13:00:00Z",
                            },
                        },
                    },
                }
            ]
        },
    )


def _read_v3_comments(request: httpx.Request) -> httpx.Response:
    assert request.url.params["parentId"] == "UgComment1"
    return httpx.Response(
        200,
        json={
            "items": [
                {
                    "id": "UgReply1",
                    "snippet": {
                        "parentId": "UgComment1",
                        "textDisplay": "Thanks",
                        "publishedAt": "2026-10-02T14:00:00Z",
                    },
                }
            ]
        },
    )


def _read_v3_playlistItems(request: httpx.Request) -> httpx.Response:
    assert request.url.params["playlistId"] == "UU" + "a" * 22
    return httpx.Response(
        200,
        json={
            "items": [
                {
                    "id": "playlist-entry-1",
                    "snippet": {
                        "title": "Launch",
                        "position": 0,
                        "publishedAt": "2026-10-02T12:00:00Z",
                        "resourceId": {"kind": "youtube#video", "videoId": "Abcdef12345"},
                    },
                    "contentDetails": {
                        "videoId": "Abcdef12345",
                        "videoPublishedAt": "2026-10-01T12:00:00Z",
                    },
                }
            ],
            "nextPageToken": "playlist-page-2",
        },
    )
